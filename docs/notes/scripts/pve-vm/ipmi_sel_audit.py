#!/usr/bin/env python3
"""Read-only SEL capacity and clock audit using local IPMI (no credentials).

Never clears SEL, sets a clock, changes NTP, injects events or resets the BMC.
The raw SEL clock basis must be verified against the BMC's timezone-aware API:
some firmware encodes local wall time rather than UTC in the raw time field.
"""
import argparse
import datetime
import json
import re
import subprocess
import tempfile
import time


class Unavailable(RuntimeError):
    pass


def capture(args):
    with tempfile.TemporaryFile() as out, tempfile.TemporaryFile() as err:
        child = subprocess.Popen(args, stdout=out, stderr=err)
        try:
            code = child.wait(timeout=12)
        except subprocess.TimeoutExpired:
            child.kill()
            raise Unavailable("Read-only command timed out: " + args[0]) from None
        if code:
            raise Unavailable("Read-only command failed: " + args[0])
        out.seek(0)
        return out.read().decode(errors="replace")


def capacity(text):
    entries = re.search(r"(?m)^Entries\s*:\s*(\d+)\s*$", text)
    percent = re.search(r"(?m)^Percent Used\s*:\s*(\d+(?:\.\d+)?)%\s*$", text)
    overflow = re.search(r"(?m)^Overflow\s*:\s*(true|false)\s*$", text, re.I)
    if not (entries and percent and overflow):
        raise Unavailable("Incomplete SEL capacity response; do not assume healthy")
    used = float(percent[1])
    if not 0 <= used <= 100:
        raise Unavailable("Invalid SEL utilization")
    return {"entries": int(entries[1]), "percent_used": used,
            "overflow": overflow[1].lower() == "true"}


def sel_epoch(text):
    if not re.fullmatch(r"\s*(?:[0-9a-fA-F]{2}\s+){3}[0-9a-fA-F]{2}\s*", text):
        raise Unavailable("Invalid Get SEL Time response")
    value = int.from_bytes(bytes.fromhex(text), "little")
    if value < 0x20000000 or value == 0xffffffff:
        raise Unavailable("SEL clock is unset or relative to boot")
    return value


def evaluate(info, raw_time, host_epoch, offset_minutes, ntp_ok,
             warn_percent=80, max_skew=30):
    result = capacity(info)
    raw = sel_epoch(raw_time)
    normalized = raw - offset_minutes * 60
    skew = normalized - host_epoch
    issues = []
    if result["overflow"]:
        issues.append("sel_overflow")
    if result["percent_used"] >= warn_percent:
        issues.append("sel_near_capacity")
    if not ntp_ok:
        issues.append("host_time_not_synchronized")
    if abs(skew) > max_skew:
        issues.append("clock_skew_or_wrong_sel_clock_basis")
    return {"ok": not issues, "issues": issues, "capacity": result,
            "clock": {"raw_sel_epoch": raw, "raw_local_offset_minutes": offset_minutes,
                      "normalized_sel_utc": datetime.datetime.fromtimestamp(
                          normalized, datetime.timezone.utc).isoformat(),
                      "skew_seconds": round(skew, 3), "host_ntp_synchronized": ntp_ok}}


def collect(offset_minutes, warn_percent=80, max_skew=30, runner=capture, clock=time.time):
    info = runner(["ipmitool", "-I", "open", "sel", "info"])
    before = clock()
    # IPMI Storage NetFn 0x0a, Get SEL Time command 0x48. No data/write opcode.
    raw = runner(["ipmitool", "-I", "open", "raw", "0x0a", "0x48"])
    after = clock()
    ntp = runner(["timedatectl", "show", "-p", "NTPSynchronized", "--value"]).strip()
    if ntp not in ("yes", "no"):
        raise Unavailable("Cannot determine host time synchronization")
    return evaluate(info, raw, (before + after) / 2, offset_minutes,
                    ntp == "yes", warn_percent, max_skew)


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--sel-local-offset-minutes", type=int, required=True,
                   help="Verified raw-clock offset: 0 for UTC; e.g. 480 for local UTC+8 encoding")
    p.add_argument("--warn-percent", type=int, default=80)
    p.add_argument("--max-skew-seconds", type=int, default=30)
    args = p.parse_args(argv)
    if not (-720 <= args.sel_local_offset_minutes <= 840
            and 1 <= args.warn_percent <= 100 and 1 <= args.max_skew_seconds <= 3600):
        p.error("Invalid threshold or verified clock offset")
    try:
        report = collect(args.sel_local_offset_minutes, args.warn_percent, args.max_skew_seconds)
        print(json.dumps(report))
        return 0 if report["ok"] else 1
    except (Unavailable, OSError, ValueError) as exc:
        print(json.dumps({"ok": False, "issues": ["inspection_unavailable"], "message": str(exc)}))
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
