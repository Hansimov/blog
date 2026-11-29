"""Select a host-local login for the Linux VS Code extension. Keep native history in place."""
from contextlib import contextmanager
import fcntl
import hashlib
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import tempfile

sys.path.insert(0, str(Path(__file__).resolve().parent))
import backend
import linux_windows


ROOT = Path.home() / ".local/share/vscode-codex-account"
SELECTED = ROOT / "selected"


def email_value(value):
    if not isinstance(value, str) or not re.fullmatch(r"[^\s@\x00-\x1f]+@[^\s@\x00-\x1f]+", value) or len(value) > 254:
        raise ValueError("Specify a full account email address.")
    return value.casefold()


def selected():
    try:
        return email_value(SELECTED.read_text(encoding="utf-8").rstrip("\n"))
    except FileNotFoundError:
        return None


def slot_for(email):
    return ROOT / "accounts" / hashlib.sha256(email.encode("utf-8")).hexdigest()


def identity(home):
    try:
        tokens = json.loads((home / "auth.json").read_bytes())["tokens"]
        if tokens.get("access_token"):
            return email_value(backend.claims(tokens["id_token"])["email"])
    except (OSError, AttributeError, ValueError, IndexError, KeyError, TypeError):
        return None
    return None


def matches(home, email):
    return identity(home) == email


def credential_home(shared, email):
    for home in (slot_for(email), shared):
        if matches(home, email):
            return home
    return None


@contextmanager
def account_lock(email):
    name = slot_for(email)
    name.mkdir(mode=0o700, parents=True, exist_ok=True)
    with (name / "login.lock").open("a+b") as lock:
        fcntl.flock(lock.fileno(), fcntl.LOCK_EX)
        yield


def stdio_server(args):
    args = iter(args)
    for arg in args:
        if arg in ("-c", "--config"):
            next(args, None)
        elif not arg.startswith("-"):
            if arg != "app-server":
                return False
            for option in args:
                if option in ("-c", "--config"):
                    next(args, None)
                elif option == "--listen":
                    if next(args, None) != "stdio://":
                        return False
                elif option.startswith("--listen=") and option != "--listen=stdio://":
                    return False
                elif option in ("-h", "--help", "--print-startup-config", "help", "daemon", "proxy",
                                "generate-ts", "generate-json-schema"):
                    return False
            return True
    return False


def start(exe, args):
    if not stdio_server(args) or os.environ.get("CODEX_INTERNAL_ORIGINATOR_OVERRIDE") != "codex_vscode":
        os.execv(exe, [exe, *args])
    email = selected()
    shared = Path(os.environ.get("CODEX_HOME") or Path.home() / ".codex").resolve()
    def track(pid):
        return linux_windows.track(ROOT, pid)
    if email is None:
        return backend.serve(exe, args, shared, None, track_identity=track)
    slot = credential_home(shared, email)
    if slot is None:
        raise ValueError("Selected account has no remote login. Run vscodex remote login on Windows.")

    def tokens(previous):
        with account_lock(email):
            return backend.login_tokens(exe, slot, previous, expected_email=email)

    return backend.serve(exe, args, shared, slot, token_source=tokens, verify_email=email, track_identity=track)


def select(email):
    if email is None:
        SELECTED.unlink(missing_ok=True)
        return
    with tempfile.NamedTemporaryFile(dir=ROOT, delete=False) as out:
        draft = Path(out.name)
        try:
            out.write((email + "\n").encode("utf-8"))
            out.close()
            os.replace(draft, SELECTED)
        finally:
            draft.unlink(missing_ok=True)


def login(exe, shared, email, again):
    with account_lock(email):
        if not again and credential_home(shared, email):
            return
        with tempfile.TemporaryDirectory(dir=ROOT, prefix="enroll-") as tmp:
            command = [exe, "-c", 'cli_auth_credentials_store="file"', "login", "--device-auth"]
            rc = subprocess.run(command, env=dict(os.environ, CODEX_HOME=tmp), stdin=subprocess.DEVNULL,
                                stdout=sys.stderr, stderr=sys.stderr).returncode
            if rc or not matches(Path(tmp), email):
                raise ValueError("Device authorization did not confirm the requested remote account.")
            auth = Path(tmp) / "auth.json"
            auth.chmod(0o600)
            os.replace(auth, slot_for(email) / "auth.json")


def manage(exe, shared):
    # The Windows client sends exactly one bounded request over SSH stdin.
    raw = sys.stdin.buffer.readline(4097)
    if len(raw) > 4096:
        raise ValueError("Invalid account management request.")
    req = json.loads(raw)
    if not isinstance(req, dict):
        raise ValueError("Expected a JSON request.")
    op = req.get("op")
    if op == "status":
        email = selected()
        accounts = {identity(shared)}
        for folder in (ROOT / "accounts").glob("*"):
            if folder.is_dir():
                accounts.add(identity(folder))
        return {"selected": email, "cached": email is None or credential_home(shared, email) is not None,
                "accounts": sorted(a for a in accounts if a is not None), "running": linux_windows.running(ROOT)}
    if op == "select" and "email" in req and req["email"] is None:
        select(None)
        return {"selected": None, "cached": True}
    email = email_value(req.get("email"))
    if op == "login":
        login(exe, shared, email, req.get("again") is True)
        return {"cached": True}
    cached = credential_home(shared, email) is not None
    if op == "check":
        return {"cached": cached}
    if op != "select":
        raise ValueError("Unknown remote account management operation.")
    if not cached and req.get("allowMissing") is not True:
        raise ValueError("Selected account has no remote login. Run vscodex remote login on Windows.")
    select(email)
    return {"selected": email, "cached": cached}


def management_runtime(resolve_bundle):
    """Find the installed native binary and recover only the extension's auth-home/proxy settings."""
    server = Path(os.environ.get("VSCODE_AGENT_FOLDER") or Path.home() / ".vscode-server")
    registry = server / "extensions/extensions.json"
    entries = json.loads(registry.read_bytes())
    record = next((item for item in entries if item.get("identifier", {}).get("id") == "openai.chatgpt"), None)
    if record is None:
        raise ValueError("Install Codex on this Remote SSH host first.")
    folder = (server / "extensions" / record["relativeLocation"]).resolve()
    if folder.parent != (server / "extensions").resolve():
        raise ValueError("Unexpected Codex extension location.")
    binaries = list(folder.glob("bin/linux-*/codex"))
    if len(binaries) != 1:
        raise ValueError("Could not locate the registered Linux Codex binary.")
    exe = resolve_bundle(str(binaries[0].parent))
    names = {"CODEX_HOME", *(k + "_PROXY" for k in ("HTTP", "HTTPS", "ALL", "NO", "WS", "WSS"))}
    for proc in Path("/proc").glob("[0-9]*"):
        try:
            if (os.readlink(proc / "exe") != exe or proc.stat().st_uid != os.getuid()
                    or b"app-server" not in (proc / "cmdline").read_bytes().split(b"\0")):
                continue
            pairs = (entry.split(b"=", 1) for entry in (proc / "environ").read_bytes().split(b"\0") if b"=" in entry)
            os.environ.update({os.fsdecode(k): os.fsdecode(v) for k, v in pairs if os.fsdecode(k).upper() in names})
            break
        except (FileNotFoundError, ProcessLookupError, PermissionError):
            continue
    home = Path(os.environ.get("CODEX_HOME") or Path.home() / ".codex").resolve()
    # A non-interactive SSH command may start before the first extension host.
    # Device login uses a scratch home, so retain explicit proxy lines from the native home.
    dotenv = home / ".env"
    if dotenv.is_file():
        for line in dotenv.read_text(encoding="utf-8").splitlines():
            name, _, value = line.partition("=")
            key = name.strip().upper()
            if key in names - {"CODEX_HOME"} and value.strip():
                os.environ.setdefault(key, value.strip().strip("\"'"))
    return exe, home
