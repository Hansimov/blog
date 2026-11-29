"""Propagate the selected identity to explicitly bound Linux Remote-SSH hosts."""
import json
import re
import subprocess

import account
from history import lock_file


REGISTRY = "remote-hosts.json"
MANAGER = "~/.local/share/vscode-codex-account/vscodex-manage"


def host_name(name):
    if not isinstance(name, str) or not re.fullmatch(r"[a-zA-Z0-9][a-zA-Z0-9._-]{0,252}", name):
        raise ValueError("Use a host alias from your local OpenSSH config.")
    return name.lower()


def hosts():
    path = account.ROOT / REGISTRY
    if not path.exists():
        return []
    entries = json.loads(path.read_bytes())
    if not isinstance(entries, list):
        raise ValueError("Invalid vscodex Remote-SSH host registry.")
    return [host_name(name) for name in entries]


def save_hosts(names):
    path = account.ROOT / REGISTRY
    if names:
        account.atomic_write(path, json.dumps(sorted(set(names))).encode("ascii"))
    else:
        path.unlink(missing_ok=True)


def selected_email():
    slot = account.selected_slot()
    return account.binding(account.ACCOUNTS / slot) if slot else None


def rpc(host, request):
    ssh = ["ssh.exe", "-T", "-a", "-x", "-o", "BatchMode=yes", "-o", "StrictHostKeyChecking=yes",
           "-o", "ConnectTimeout=7", "-o", "ConnectionAttempts=1", "-o", "ClearAllForwardings=yes",
           "--", host_name(host), MANAGER]
    login = request["op"] == "login"
    try:
        result = subprocess.run(ssh, input=json.dumps(request).encode("ascii") + b"\n",
                                stdout=subprocess.PIPE, stderr=None if login else subprocess.PIPE,
                                timeout=900 if login else 25)
    except subprocess.TimeoutExpired:
        raise ValueError(f"{host}: SSH request timed out. Retry after checking the connection.") from None
    except OSError:
        raise ValueError(f"{host}: could not start the local OpenSSH client.") from None
    if result.returncode == 255:
        raise ValueError(f"{host}: SSH did not complete. Check connectivity, the known host key and BatchMode login.")
    if result.returncode == 127:
        raise ValueError(f"{host}: install or update the Linux launcher with install-linux.sh install.")
    if result.returncode:
        raise ValueError(f"{host}: remote {request['op']} failed (exit {result.returncode}).")
    try:
        reply = json.loads(result.stdout)
        if not isinstance(reply, dict):
            raise ValueError()
    except (ValueError, UnicodeError):
        raise ValueError(f"{host}: invalid response from the remote account manager.") from None
    return reply


def apply_selection(host, email, paint):
    reply = rpc(host, {"op": "select", "email": email, "allowMissing": True})
    selected = reply.get("selected", "")
    if isinstance(selected, str):
        selected = selected.casefold()
    if selected != (email.casefold() if email else None) or not isinstance(reply.get("cached"), bool):
        raise ValueError(f"{host}: the remote account manager did not confirm the requested selection.")
    label = email or "original"
    print(f"  {host} (next SSH window load):", paint(label, account.BLUE))
    if not reply["cached"]:
        print(paint(f"    Device login needed: vscodex remote login {host} {email}", account.RED))
    return reply["cached"]


def sync_selected(paint):
    # Read the selection inside the lock: an older use waiting on SSH must never
    # overwrite a newer selection. Repeating use reconciles a failed connection.
    with lock_file(account.ROOT / "remote-hosts.lock"):
        email = selected_email()
        errors = []
        for host in hosts():
            try:
                apply_selection(host, email, paint)
            except ValueError as exc:
                errors.append(str(exc))
        if errors:
            raise ValueError("The Windows selection is saved. SSH selection unconfirmed: "
                             + " / ".join(errors) + " Rerun use to retry.")


def add_parser(commands):
    remote = commands.add_parser("remote", help="manage Linux Remote-SSH hosts that follow account selection")
    sub = remote.add_subparsers(dest="remote_action", required=True)
    for action, help_text in (("add", "bind the host and select the current Windows account"),
                              ("remove", "restore the host's original login and stop following"),
                              ("status", "query the next-load selection on bound hosts"),
                              ("login", "authorize an independent device login on a bound host")):
        cmd = sub.add_parser(action, help=help_text)
        if action == "status":
            cmd.add_argument("host", nargs="?", help="bound SSH host alias; defaults to all")
        else:
            cmd.add_argument("host", help="SSH host alias from your OpenSSH config")
        if action == "login":
            cmd.add_argument("account", help="an account registered on Windows, or its unique fragment")
            cmd.add_argument("--again", action="store_true", help="replace the remote account's cached login")


def manage(args, paint):
    action = args.remote_action
    host = host_name(args.host) if args.host is not None else None
    with lock_file(account.ROOT / "remote-hosts.lock"):
        names = hosts()
        if action == "add":
            if host not in names:
                if "selected" not in rpc(host, {"op": "status"}):
                    raise ValueError(f"{host}: install the current Linux account manager.")
                # Publish the binding before reading the selection, including on
                # first registration when a concurrent use may have skipped SSH.
                save_hosts([*names, host])
            apply_selection(host, selected_email(), paint)
            return
        if host is not None and host not in names:
            raise ValueError(f"{host} is not bound. Run vscodex remote add {host} first.")
        if action == "remove":
            apply_selection(host, None, paint)
            save_hosts([h for h in names if h != host])
            print(f"Removed Remote-SSH binding for {host}.")
            return

    # A user can spend minutes completing device login. It does not change
    # selection, so allow other windows to select or unbind while it is running.
    if action == "login":
        _, email = account.resolve_account(args.account)
        reply = rpc(host, {"op": "login", "email": email, "again": args.again})
        if reply.get("cached") is not True:
            raise ValueError(f"{host}: remote login was not confirmed.")
        print(paint(f"{host}: device login cached.", account.GREEN),
              "Reload the SSH window to apply its selected account.")
        return
    if not names:
        print("No bound Remote-SSH hosts.")
        return
    failures = []
    for name in ([host] if host else names):
        try:
            reply = rpc(name, {"op": "status"})
            selected = reply.get("selected", "")
            if selected is not None and (not isinstance(selected, str) or
                                         not re.fullmatch(r"[^\s@<>\x00-\x1f\x7f]+@[\w-]+(?:\.[\w-]+)+", selected)):
                raise ValueError(f"{name}: invalid remote status.")
            label = selected or "original"
            state = reply.get("cached")
            suffix = paint("[cached]", account.SKY_BLUE) if state is True else ""
            if state is False:
                suffix = paint("[device login needed]", account.RED)
            print(f"  {name} (next SSH window load):", paint(label, account.BLUE), suffix)
            for worker in reply.get("running", []):
                pid = worker.get("pid")
                if not isinstance(pid, int) or pid <= 0:
                    continue
                email = worker.get("email")
                print(f"    running Linux backend PID {pid}:",
                      paint(email, account.BLUE) if isinstance(email, str) and email.isprintable()
                      else "account unconfirmed")
        except ValueError as exc:
            failures.append(str(exc))
    if failures:
        raise ValueError(" / ".join(failures))
