"""Identify live Linux extension hosts and report their app-server account/read results."""
from contextlib import contextmanager
from datetime import datetime
import json
import os
from pathlib import Path
import re
import tempfile
import threading


def process(pid):
    proc = Path("/proc") / str(pid)
    # Linux permits whitespace and parentheses in comm. The suffix starts at stat field 3.
    fields = (proc / "stat").read_text().rsplit(")", 1)[1].split()
    return proc, int(fields[1]), int(fields[19])


class IdentityRecord:
    def __init__(self, path):
        self.path = path
        self.lock = threading.Lock()
        self.pending = set()

    def record(self, email):
        value = json.dumps(email if isinstance(email, str) and email else None).encode()
        with tempfile.NamedTemporaryFile(dir=self.path.parent, delete=False) as stream:
            draft = Path(stream.name)
            try:
                stream.write(value)
                stream.close()
                os.replace(draft, self.path)
            finally:
                draft.unlink(missing_ok=True)

    def from_editor(self, line):
        if not any(tag in line for tag in (b'"account/read"', b'"account/logout"', b'"account/login/start"')):
            return
        try:
            msg = json.loads(line)
        except ValueError:
            return
        if not isinstance(msg, dict):
            return
        with self.lock:
            if msg.get("method") == "account/read" and isinstance(msg.get("id"), (str, int)):
                self.pending.add(msg["id"])
            elif msg.get("method") in ("account/logout", "account/login/start"):
                self.pending.clear()
                self.record(None)

    def from_native(self, line):
        if len(line) > 65536 or not self.pending:
            return
        try:
            msg = json.loads(line)
        except ValueError:
            return
        if not isinstance(msg, dict) or "method" in msg:
            return
        with self.lock:
            if msg.get("id") not in self.pending:
                return
            self.pending.discard(msg["id"])
            account = (msg.get("result") or {}).get("account") or {}
            self.record(account.get("email") if account.get("type") == "chatgpt" else None)


@contextmanager
def track(root, pid):
    folder = root / "active"
    folder.mkdir(mode=0o700, exist_ok=True)
    _, _, started = process(pid)
    path = folder / f"{pid}-{started}.json"
    try:
        yield IdentityRecord(path)
    finally:
        path.unlink(missing_ok=True)


def workspace_ids(server, hosts):
    if not hosts:
        return {}
    ticks = os.sysconf("SC_CLK_TCK")
    boot = int(re.search(r"^btime (\d+)$", Path("/proc/stat").read_text(), re.M)[1])
    found = {}
    sessions = sorted((server / "data/logs").glob("*/exthost*/remoteexthost.log"), reverse=True)
    for path in sessions:
        try:
            with path.open("rb") as stream:
                lines = stream.read(8192).decode(errors="replace").splitlines()
            for index, line in enumerate(lines):
                m = re.search(r"^(\d{4}-\d\d-\d\d \d\d:\d\d:\d\d\.\d{3}) .*Extension host with pid (\d+) started", line)
                if not m:
                    continue
                pid = int(m[2])
                if pid not in hosts or pid in found:
                    continue
                # A stale log may reference a PID which the OS assigned again later.
                if abs(datetime.fromisoformat(m[1]).timestamp() - (boot + hosts[pid]/ticks)) > 20:
                    continue
                for entry in lines[index + 1:index + 9]:
                    if "Extension host with pid " in entry:
                        break
                    match = re.search(r"workspaceStorage/([0-9a-f]{32})(?:[./]|$)", entry, re.I)
                    if match:
                        found[pid] = match[1].lower()
                        break
        except (OSError, ValueError):
            continue
        if len(found) == len(hosts):
            break
    return found


def running(root):
    rows = []
    hosts = {}
    for proc in Path("/proc").glob("[0-9]*"):
        try:
            pid = int(proc.name)
            exe = os.readlink(proc / "exe")
            if (not re.search(r"/openai\.chatgpt-[^/]+/bin/linux-[^/]+/codex(?: \(deleted\))?$", exe)
                    or proc.stat().st_uid != os.getuid()
                    or b"app-server" not in (proc / "cmdline").read_bytes().split(b"\0")):
                continue
            _, parent, started = process(pid)
            mark = root / "active" / f"{pid}-{started}.json"
            email = None
            observed = mark.is_file()
            if observed:
                email = json.loads(mark.read_bytes())
                # Only the main app-server has this record; disposable auth helpers do not.
                _, parent, _ = process(parent)
            ext, _, ext_started = process(parent)
            if b"--type=extensionHost" not in (ext / "cmdline").read_bytes().split(b"\0"):
                continue
            hosts[parent] = ext_started
            rows.append({"pid": pid, "email": email, "extensionHostPid": parent, "workspaceStorageId": None})
        except (OSError, IndexError, TypeError, ValueError):
            continue
    ids = workspace_ids(Path(os.environ.get("VSCODE_AGENT_FOLDER") or Path.home() / ".vscode-server"), hosts)
    for row in rows:
        row["workspaceStorageId"] = ids.get(row["extensionHostPid"])
    return rows
