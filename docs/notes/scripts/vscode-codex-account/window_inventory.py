"""Identify live VS Code Codex windows from the Windows process tree and VS Code's own workspace records."""
from collections import defaultdict
import ctypes
from ctypes import wintypes
from datetime import datetime
import json
import os
from pathlib import Path, PurePosixPath
import re
import subprocess
from urllib.parse import unquote, urlsplit


HOST_START = re.compile(rb"(\d{4}-\d\d-\d\d \d\d:\d\d:\d\d\.\d{3}) \[info\] Extension host with pid (\d+) started")
STORAGE = re.compile(rb"(?im)^.*\[info\] (?:Skipping acquiring lock for|Lock acquired for) [^\r\n]*?[\\/]workspaceStorage[\\/]([a-f0-9]{32})(?:\.|\s|$)")
LAUNCHER = re.compile(r"extension-launcher(?:-[a-f0-9]{64})?\.exe", re.I)
SLOT = re.compile(r"[a-z][a-z0-9_-]{0,31}")


def split_command(command):
    if not command:
        return []
    shell = ctypes.WinDLL("shell32", use_last_error=True)
    shell.CommandLineToArgvW.argtypes = [wintypes.LPCWSTR, ctypes.POINTER(ctypes.c_int)]
    shell.CommandLineToArgvW.restype = ctypes.POINTER(wintypes.LPWSTR)
    kernel = ctypes.WinDLL("kernel32", use_last_error=True)
    kernel.LocalFree.argtypes = [ctypes.c_void_p]
    kernel.LocalFree.restype = ctypes.c_void_p
    count = ctypes.c_int()
    result = shell.CommandLineToArgvW(command, ctypes.byref(count))
    if not result:
        raise ctypes.WinError(ctypes.get_last_error())
    try:
        return result[:count.value]
    finally:
        kernel.LocalFree(result)


def processes():
    # One snapshot avoids per-process WMI startup. Only the fields needed for ancestry are returned.
    command = """
$ErrorActionPreference = 'Stop'
[Console]::OutputEncoding = [Text.UTF8Encoding]::new($false)
$filter = "Name='Code.exe' OR Name='codex.exe' OR Name LIKE 'python%.exe' OR Name LIKE 'extension-launcher%.exe' OR Name='vscodex-app-server.exe'"
Get-CimInstance Win32_Process -Filter $filter | Where-Object {$_.CommandLine -and $_.CreationDate} |
  Select-Object ProcessId,ParentProcessId,Name,CommandLine,@{n='Started';e={([DateTimeOffset]$_.CreationDate).ToUnixTimeMilliseconds()}} |
  ConvertTo-Json -Compress
"""
    shell = Path(os.environ["SystemRoot"]) / "System32/WindowsPowerShell/v1.0/powershell.exe"
    output = subprocess.run([str(shell), "-NoProfile", "-NonInteractive", "-Command", command],
                            capture_output=True, timeout=12, check=True).stdout
    rows = json.loads(output or b"[]")
    if isinstance(rows, dict):
        rows = [rows]
    return {r["ProcessId"]: {"parent": r["ParentProcessId"], "name": r["Name"].lower(),
                             "started": r["Started"] / 1000, "args": split_command(r["CommandLine"])}
            for r in rows}


def host_log(path):
    """Find the latest host start, even when a lengthy log spans multiple reloads."""
    with path.open("rb") as stream:
        end = stream.seek(0, 2)
        suffix = b""
        while end:
            start = max(0, end - 65536)
            stream.seek(start)
            data = stream.read(end - start) + suffix
            matches = list(HOST_START.finditer(data))
            if matches:
                match = matches[-1]
                anchor = STORAGE.search(data, match.end(), match.end() + 8192)
                return (int(match[2]), datetime.fromisoformat(match[1].decode()).timestamp(),
                        anchor[1].decode().lower() if anchor else None)
            suffix = data[:8192]  # Include a start line and its workspace lock across a chunk boundary.
            end = start
    return None


def option(args, name):
    for i, arg in enumerate(args):
        if arg.startswith(name + "="):
            return arg[len(name) + 1:]
        if arg == name and i + 1 < len(args):
            return args[i + 1]
    return None


def parent(snapshot, proc):
    candidate = snapshot.get(proc["parent"])
    return candidate if candidate and candidate["started"] <= proc["started"] else None


def local_backends(snapshot, store):
    """Extension-host PID -> slot(s). A standalone native backend has no managed slot."""
    result = defaultdict(list)
    for native in snapshot.values():
        args = native["args"]
        if native["name"] != "codex.exe" or "app-server" not in args:
            continue
        binary = Path(args[0])
        bin_dir = binary.parent
        if (bin_dir.name.lower() not in ("windows-x86_64", "windows-aarch64") or
                bin_dir.parent.name.lower() != "bin" or
                not bin_dir.parent.parent.name.lower().startswith("openai.chatgpt-")):
            continue
        broker = parent(snapshot, native)
        if not broker:
            continue
        if broker["name"] == "code.exe":
            result[native["parent"]].append(None)
            continue
        argv = broker["args"]
        if len(argv) < 6 or argv[1] != "-I" or Path(argv[2]) != store / "backend.py" or Path(argv[3]) != binary:
            continue
        launcher = parent(snapshot, broker)
        if not launcher or not (launcher["name"] == "vscodex-app-server.exe" or LAUNCHER.fullmatch(launcher["name"])):
            continue
        # A temporary login/maintenance app-server can also be a descendant of the extension.
        # The long-lived broker spawns its primary native process directly, with these arguments.
        if argv[5:] != args[1:] and argv[5:] + ["-c", 'cli_auth_credentials_store="ephemeral"'] != args[1:]:
            continue
        if parent(snapshot, launcher) and SLOT.fullmatch(argv[4]):
            result[launcher["parent"]].append(argv[4])
    return result


def workspace_file(path):
    # A saved .code-workspace can be JSONC; quoted strings (including file URIs) are left intact.
    raw = path.read_text(encoding="utf-8-sig")
    string = r'"(?:\\.|[^"\\])*"'
    raw = re.sub(string + r'|//[^\r\n]*|/\*[\s\S]*?\*/', lambda m: m[0] if m[0][0] == '"' else " ", raw)
    return json.loads(re.sub(string + r'|,(?=\s*[}\]])', lambda m: m[0] if m[0][0] == '"' else "", raw))


def describe_workspace(record, window):
    """Read a folder URI or a VS Code multi-root descriptor, retaining the Remote authority."""
    uri = urlsplit(record.get("folder") or record.get("workspace") or "")
    authority = unquote(uri.netloc) if uri.scheme == "vscode-remote" else ""
    decoded = unquote(uri.path)
    label = PurePosixPath(decoded).name
    if record.get("workspace"):
        label = PurePosixPath(decoded).stem
        # Read only a local descriptor. A UNC share or remote URI is not needed for discovery.
        if uri.scheme == "file" and not uri.netloc:
            name = decoded[1:] if re.match(r"^/[A-Za-z]:/", decoded) else decoded
            try:
                descriptor = workspace_file(Path(name))
                folders = descriptor.get("folders", [])
                authority = descriptor.get("remoteAuthority") or authority
                if len(folders) == 1:
                    item = folders[0]
                    folder = urlsplit(item.get("uri", ""))
                    if not authority and folder.scheme == "vscode-remote":
                        authority = unquote(folder.netloc)
                    label = item.get("name") or PurePosixPath(unquote(folder.path) or item.get("path", "")).name or label
            except (OSError, ValueError, TypeError, AttributeError):
                pass
    kind, host = "local", None
    if authority:
        provider, _, address = authority.partition("+")
        kind = {"ssh-remote": "ssh", "wsl": "wsl"}.get(provider.lower(), "other")
        # Remote-SSH also accepts an encoded JSON {hostName: ...} authority.
        if kind == "ssh" and re.fullmatch(r"(?:[\da-fA-F]{2})+", address):
            try:
                name = json.loads(bytes.fromhex(address)).get("hostName")
                if isinstance(name, str):
                    address = name
            except (ValueError, AttributeError):
                pass
        host = address.rsplit("@", 1)[-1] if kind == "ssh" else address
    return safe_text(label) or f"Window {window}", kind, safe_text(host) if host else None


def safe_text(text):
    return "".join(char if char.isprintable() else "?" for char in text)


def inventory(snapshot, default_data, store):
    by_main = defaultdict(set)
    for pid, host in snapshot.items():
        main = parent(snapshot, host)
        if (main and host["name"] == main["name"] == "code.exe" and
                "--type=utility" in host["args"] and
                "--utility-sub-type=node.mojom.NodeService" in host["args"]):
            by_main[host["parent"]].add(pid)
    slots = local_backends(snapshot, store)
    rows = []
    for main_pid, hosts in by_main.items():
        main = snapshot[main_pid]
        data = Path(option(main["args"], "--user-data-dir") or default_data)
        expected = datetime.fromtimestamp(main["started"])
        log_root = data / "logs"
        if not log_root.is_dir():
            continue
        # Other CLI commands also create logs; scan only sessions started around this live Code main.
        for session in log_root.iterdir():
            if not re.fullmatch(r"\d{8}T\d{6}", session.name):
                continue
            launch = datetime.strptime(session.name, "%Y%m%dT%H%M%S")
            if abs((launch - expected).total_seconds()) > 120:
                continue
            for path in session.glob("window*/exthost/exthost.log"):
                try:
                    anchor = host_log(path)
                    if not anchor:
                        continue
                    pid, started, storage = anchor
                    if pid not in hosts or not 0 <= started - snapshot[pid]["started"] <= 120:
                        continue
                    number = int(path.parent.parent.name[len("window"):])
                    record = {}
                    if storage:
                        meta = data / "User/workspaceStorage" / storage / "workspace.json"
                        if meta.is_file():
                            record = json.loads(meta.read_bytes())
                    label, kind, host = describe_workspace(record, number)
                except (OSError, ValueError, TypeError, AttributeError):
                    continue
                matches = slots.get(pid, [])
                if kind == "local" and not matches:
                    continue
                if kind != "local" and matches:
                    # Some users run the extension on the UI host even in a remote workspace.
                    # The process, not the workspace URI, tells us which account store it used.
                    label += f" [{kind}: {host}]" if host else f" [{kind}]"
                    kind, host = "local", None
                # An unprobed remote candidate is identified as a window, not a confirmed login.
                rows.append(dict(label=label, kind=kind, host=host, workspaceStorageId=storage,
                                 slot=matches[0] if len(matches) == 1 else None,
                                 windowId=number, extensionHostPid=pid))
    return sorted(rows, key=lambda row: (row["windowId"], row["extensionHostPid"]))


def open_windows():
    return inventory(processes(), Path(os.environ["APPDATA"]) / "Code",
                     Path(os.environ["LOCALAPPDATA"]) / "vscode-codex-account")
