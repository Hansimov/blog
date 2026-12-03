#!/usr/bin/env python3
"""Adaptive 100% fan targets inside a Linux NVIDIA guest; no power/clock/reset APIs.

Discover current guest PCI devices, then isolate NVML calls in one bounded worker
per GPU. A missing/unresponsive card never prevents the other cards being handled.
Reported fan percentages are informational, not proof of physical rotation.
"""
import argparse
import ctypes as C
import fcntl
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import tempfile
import time

BDF = re.compile(r"[0-9a-f]{4}:[0-9a-f]{2}:[0-9a-f]{2}\.[0-7]")


def policy(path):
    value = json.loads(Path(path).read_text())
    if value != {"selection": "all-present", "fixed_percent": 100}:
        raise ValueError("Requires explicit all-present, fixed_percent=100 policy")


def discover(root=Path("/proc/driver/nvidia/gpus")):
    if not root.is_dir():
        return []
    devices = sorted(p.name for p in root.iterdir() if BDF.fullmatch(p.name))
    if len(devices) > 16:
        raise ValueError("Refusing more than 16 GPU devices")
    return devices


class Nvml:
    def __init__(self):
        self.lib = C.CDLL("libnvidia-ml.so.1")

    def call(self, name, args, values):
        fn = getattr(self.lib, name)
        fn.argtypes = args
        fn.restype = C.c_uint
        code = fn(*values)
        if code:
            raise RuntimeError(f"{name} returned NVML error {code}")

    def init(self):
        self.call("nvmlInit_v2", [], [])

    def shutdown(self):
        self.call("nvmlShutdown", [], [])

    def device(self, bdf):
        handle = C.c_void_p()
        self.call("nvmlDeviceGetHandleByPciBusId_v2", [C.c_char_p, C.POINTER(C.c_void_p)],
                  [bdf.encode("ascii"), C.byref(handle)])
        count = C.c_uint()
        self.call("nvmlDeviceGetNumFans", [C.c_void_p, C.POINTER(C.c_uint)],
                  [handle, C.byref(count)])
        if count.value > 8:
            raise RuntimeError("Unexpected fan count")
        return handle, count.value

    def set_fan(self, handle, fan):
        self.call("nvmlDeviceSetFanSpeed_v2", [C.c_void_p, C.c_uint, C.c_uint],
                  [handle, fan, 100])

    def read_fan(self, name, handle, fan):
        value = C.c_uint()
        self.call(name, [C.c_void_p, C.c_uint, C.POINTER(C.c_uint)],
                  [handle, fan, C.byref(value)])
        return value.value


def device_action(bdf, check=False, factory=Nvml):
    report = {"bdf": bdf, "status": "error", "fans": [], "errors": []}
    nv = factory()
    initialized = False
    try:
        nv.init()
        initialized = True
        handle, count = nv.device(bdf)
        if not count:
            report["status"] = "no_controllable_fans"
            return report
        for fan in range(count):
            row = {"fan_index": fan}
            if not check:
                try:
                    nv.set_fan(handle, fan)
                    row["write_ok"] = True
                except (RuntimeError, AttributeError) as exc:
                    row["write_ok"] = False
                    report["errors"].append(str(exc))
            for key, name in (("target_percent", "nvmlDeviceGetTargetFanSpeed"),
                              ("reported_percent", "nvmlDeviceGetFanSpeed_v2")):
                try:
                    row[key] = nv.read_fan(name, handle, fan)
                except (RuntimeError, AttributeError):
                    row[key] = None
            # A modified fan can report zero while physically spinning. Judge
            # the requested target, not the tachometer/display percentage.
            if check and row["target_percent"] != 100:
                report["errors"].append("100% target is not verified")
            elif not check and row["target_percent"] not in (100, None):
                report["errors"].append("Target readback differs from 100%")
            report["fans"].append(row)
        report["status"] = "checked" if check else "applied"
    except (RuntimeError, OSError, AttributeError) as exc:
        report["errors"].append(str(exc))
    finally:
        if initialized:
            try:
                nv.shutdown()
            except (RuntimeError, AttributeError) as exc:
                report["errors"].append(str(exc))
        if report["errors"]:
            report["status"] = "error"
    return report


def worker(bdf, config, check):
    args = [sys.executable, str(Path(__file__).resolve()), "--config", str(config), "--worker", bdf]
    if check:
        args.append("--check")
    with tempfile.TemporaryFile() as out, tempfile.TemporaryFile() as err:
        child = subprocess.Popen(args, stdout=out, stderr=err)
        try:
            code = child.wait(timeout=6)
        except subprocess.TimeoutExpired:
            child.kill()
            return {"bdf": bdf, "status": "timeout", "fans": [], "errors": ["NVML worker timed out"]}
        out.seek(0)
        try:
            result = json.loads(out.read().decode())
            if not code and result.get("bdf") == bdf and result.get("status") in (
                    "error", "applied", "checked", "no_controllable_fans"):
                return result
        except (ValueError, AttributeError):
            pass
    return {"bdf": bdf, "status": "error", "fans": [], "errors": ["NVML worker failed"]}


def sweep(devices, previous, run, now):
    results, cooldown = [], {}
    for bdf in devices:
        until = previous.get(bdf, 0)
        if isinstance(until, (float, int)) and now < until <= now + 300:
            results.append({"bdf": bdf, "status": "cooldown", "retry_after": until})
            cooldown[bdf] = until
            continue
        result = run(bdf)
        results.append(result)
        if result["status"] == "timeout":
            cooldown[bdf] = now + 300
    ok = bool(results) and all(r["status"] in ("applied", "checked") for r in results)
    return {"ok": ok, "devices": results, "cooldown": cooldown,
            "readback_informational": True, "target_percent": 100}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--config", required=True)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--check", action="store_true", help="Query only; never set fans or write state")
    mode.add_argument("--dry-run", action="store_true", help="List PCI targets only; no NVML calls")
    parser.add_argument("--worker", help=argparse.SUPPRESS)
    args = parser.parse_args()
    fd = None
    try:
        policy(args.config)
        if not args.check and not args.dry_run:
            info = Path(args.config).stat()
            if os.geteuid() or info.st_uid or info.st_mode & 0o022:
                raise ValueError("Fan writes require root and a root-owned private policy")
        if args.worker:
            if args.dry_run or not BDF.fullmatch(args.worker):
                raise ValueError("Invalid PCI address")
            print(json.dumps(device_action(args.worker, args.check)))
            return 0
        devices = discover()
        if args.dry_run:
            print(json.dumps({"action": "preview", "devices": devices, "target_percent": 100}))
            return 0
        if not args.check:
            fd = os.open("/run/lock/gpu-fan-policy.lock", os.O_CREAT | os.O_RDWR | os.O_NOFOLLOW, 0o600)
            fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        state = Path("/run/gpu-fan-policy.json")
        previous = {}
        if state.exists():
            try:
                previous = json.loads(state.read_text()).get("cooldown", {})
                if not isinstance(previous, dict):
                    previous = {}
            except (ValueError, OSError):
                pass
        report = sweep(devices, previous, lambda b: worker(b, args.config, args.check), time.time())
        if not args.check:
            tmp = state.with_name(state.name + "." + str(os.getpid()))
            with open(tmp, "x", encoding="utf-8") as f:
                os.chmod(tmp, 0o600)
                json.dump(report, f)
                f.flush()
                os.fsync(f.fileno())
            os.replace(tmp, state)
        print(json.dumps(report))
        return 0 if report["ok"] else 1
    except (ValueError, OSError, RuntimeError) as exc:
        print(json.dumps({"ok": False, "error": str(exc)}))
        return 1
    finally:
        if fd is not None:
            os.close(fd)


if __name__ == "__main__":
    raise SystemExit(main())
