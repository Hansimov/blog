#!/usr/bin/env python3
"""Opt-in, topology-checked runtime-PM policy for a dedicated GPU PCIe branch.

Only power/control is written. Never resets, unbinds, rescans, starts/stops a
VM, clears AER, changes ROM BARs, or edits the GPU quarantine. plan/check are
read-only. A policy must be reviewed again after hardware/topology changes.
"""

import argparse
import contextlib
import fcntl
import json
import os
from pathlib import Path
import re
import stat
import subprocess
import sys
import tempfile
import time

BDF = re.compile(r"[0-9a-f]{4}:[0-9a-f]{2}:[0-9a-f]{2}\.[0-7]")
DEFAULT_POLICY = "/etc/pve-gpu-runtime-pm.json"


class Refuse(RuntimeError):
    pass


def load_policy(path):
    policy = json.loads(Path(path).read_text(encoding="utf-8"))
    if (not isinstance(policy, dict) or policy.get("version") != 1 or not isinstance(policy.get("vmid"), int)
            or policy["vmid"] < 1 or not BDF.fullmatch(policy.get("root", ""))):
        raise Refuse("Invalid policy header")
    nodes = policy.get("nodes", [])
    if not isinstance(nodes, list) or not 2 <= len(nodes) <= 32:
        raise Refuse("Policy must contain 2..32 explicit PCI functions")
    seen = set()
    for node in nodes:
        if not isinstance(node, dict):
            raise Refuse("Invalid policy node")
        bdf = node.get("bdf", "")
        if not BDF.fullmatch(bdf) or bdf in seen:
            raise Refuse("Invalid or duplicate policy BDF")
        seen.add(bdf)
        for key, length in (("vendor", 4), ("device", 4), ("class", 6)):
            if not re.fullmatch(r"0x[0-9a-f]{%d}" % length, node.get(key, "")):
                raise Refuse("Invalid PCI identity")
        bridge = node["class"] == "0x060400"
        gpu_function = (node["vendor"] == "0x10de"
                        and node["class"] in ("0x030000", "0x030200", "0x040300"))
        if not (bridge or gpu_function):
            raise Refuse("Only PCI bridges and NVIDIA display/audio functions are allowed")
        parent = node.get("parent")
        if bdf == policy["root"]:
            if parent is not None or not bridge:
                raise Refuse("Scope root must be a PCI bridge with null parent")
        elif not isinstance(parent, str) or not BDF.fullmatch(parent):
            raise Refuse("Every descendant needs an explicit PCI parent")
    by_bdf = {n["bdf"]: n for n in nodes}
    if policy["root"] not in by_bdf:
        raise Refuse("Scope root is missing")
    for node in nodes:
        visited = set()
        while node["bdf"] != policy["root"]:
            if node["bdf"] in visited or node["parent"] not in by_bdf:
                raise Refuse("Disconnected or cyclic policy topology")
            visited.add(node["bdf"])
            node = by_bdf[node["parent"]]
    return policy


def inspect(policy, devices=Path("/sys/bus/pci/devices")):
    """Validate the entire scope before returning any writable paths."""
    devices = Path(devices)
    root = (devices / policy["root"]).resolve(strict=True)
    expected = {n["bdf"] for n in policy["nodes"]}
    rows = []
    for node in policy["nodes"]:
        path = (devices / node["bdf"]).resolve(strict=True)
        if path.name != node["bdf"] or (path != root and root not in path.parents):
            raise Refuse("Device moved outside the approved branch: " + node["bdf"])
        if path != root and path.parent.name != node["parent"]:
            raise Refuse("PCI parent changed: " + node["bdf"])
        for key in ("vendor", "device", "class"):
            if (path / key).read_text().strip() != node[key]:
                raise Refuse("PCI identity changed: " + node["bdf"])
        control = (path / "power/control").read_text().strip()
        if control not in ("on", "auto"):
            raise Refuse("Unexpected power/control value: " + node["bdf"])
        rows.append((path, {"bdf": node["bdf"], "control": control}))
    for entry in devices.iterdir():
        path = entry.resolve(strict=True)
        if (path == root or root in path.parents) and entry.name not in expected:
            # Empty additional bridge ports are harmless; new endpoints are not.
            if (path / "class").read_text().strip() != "0x060400":
                raise Refuse("Unapproved endpoint in the GPU branch: " + entry.name)
    return sorted(rows, key=lambda row: (len(row[0].parts), row[0].name))


def bounded_write(path, value):
    # A broken PCI device may block a sysfs write. Do not hang while draining
    # pipes or wait forever for a killed D-state worker.
    with tempfile.TemporaryFile() as errors:
        child = subprocess.Popen(
            [sys.executable, "-c",
             "from pathlib import Path;import sys;Path(sys.argv[1]).write_text(sys.argv[2]+'\\n')",
             str(path), value], stdout=subprocess.DEVNULL, stderr=errors,
        )
        try:
            code = child.wait(timeout=5)
        except subprocess.TimeoutExpired:
            child.kill()
            raise Refuse("Timed out writing GPU runtime-PM policy") from None
        if code:
            raise Refuse("Kernel rejected GPU runtime-PM policy")


def reconcile(policy, action, devices=Path("/sys/bus/pci/devices"), writer=bounded_write):
    rows = inspect(policy, devices)
    desired = "auto" if action == "restore" else "on"
    changed = []
    if action in ("apply", "restore"):
        ordered = reversed(rows) if action == "restore" else rows
        for path, row in ordered:
            if row["control"] != desired:
                writer(path / "power/control", desired)
                changed.append(row["bdf"])
        # Recheck identities, topology and controls after writing, including
        # concurrent VFIO binds. A failure never automatically re-enables PM.
        rows = inspect(policy, devices)
    if action != "plan" and any(row["control"] != desired for _, row in rows):
        raise Refuse("Runtime-PM policy is not satisfied; refusing to proceed")
    return {"action": action, "changed": changed, "devices": [r for _, r in rows]}


@contextlib.contextmanager
def locked():
    fd = os.open("/run/lock/pve-gpu-runtime-pm.lock",
                 os.O_CREAT | os.O_RDWR | os.O_NOFOLLOW, 0o600)
    try:
        deadline = time.monotonic() + 10
        while True:
            try:
                fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
                break
            except BlockingIOError:
                if time.monotonic() >= deadline:
                    raise Refuse("Another runtime-PM policy operation is active")
                time.sleep(0.1)
        yield
    finally:
        os.close(fd)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=("plan", "check", "apply", "restore"))
    parser.add_argument("--policy", default=DEFAULT_POLICY)
    parser.add_argument("--vmid", type=int,
                        help="Optional startup caller scope; other VM IDs are a no-op")
    args = parser.parse_args(argv)
    try:
        policy = load_policy(args.policy)
        if args.vmid is not None and args.vmid != policy["vmid"]:
            if args.vmid < 1 or args.action == "restore":
                raise Refuse("Requested VM does not match the policy")
            print(json.dumps({"action": args.action, "status": "not_applicable", "vmid": args.vmid}))
            return 0
        if args.action in ("plan", "check"):
            result = reconcile(policy, args.action)
        else:
            metadata = Path(args.policy).stat()
            if os.geteuid() or metadata.st_uid or metadata.st_mode & 0o022:
                raise Refuse("Writes require root and a root-owned, non-writable-by-others policy")
            if not stat.S_ISREG(metadata.st_mode):
                raise Refuse("Policy must be a regular file")
            if args.action == "restore":
                # Explicit rollback allows runtime PM, it does not restore GPU
                # health or undo a reset. Never run it on the production VM.
                status = subprocess.check_output(
                    ["qm", "status", str(policy["vmid"])], text=True, timeout=15).strip()
                if status != "status: stopped":
                    raise Refuse("Stop the policy VM before allowing runtime PM")
                for unit in ("pve-gpu-runtime-pm.service", "pve-gpu-runtime-pm.timer"):
                    state = subprocess.run(["systemctl", "is-enabled", unit],
                                           capture_output=True, timeout=5)
                    if state.returncode == 0:
                        raise Refuse("Disable the runtime-PM service/timer before rollback")
                if Path("/etc/udev/rules.d/90-pve-gpu-runtime-pm.rules").exists():
                    raise Refuse("Remove the managed udev rule before rollback")
            with locked():
                result = reconcile(policy, args.action)
        print(json.dumps(result))
        return 0
    except (Refuse, OSError, ValueError, KeyError, TypeError, subprocess.SubprocessError) as exc:
        # No credential-bearing subprocess output is emitted.
        print(json.dumps({"status": "refused", "message": str(exc)}), file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
