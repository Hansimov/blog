"""Manage independent device logins for this Linux user's VS Code extension."""
import argparse
import json
import os
from pathlib import Path
import re
import subprocess
import sys


MANAGER = Path(__file__).resolve().with_name("vscodex-manage")


def rpc(request):
    # Device login displays its URL and code directly on stderr.
    proc = subprocess.run([str(MANAGER)], input=json.dumps(request).encode("ascii") + b"\n",
                          stdout=subprocess.PIPE, timeout=900 if request["op"] == "login" else 25)
    if proc.returncode:
        raise ValueError(f"Linux account manager could not complete {request['op']}.")
    result = json.loads(proc.stdout)
    if not isinstance(result, dict):
        raise ValueError("Invalid response from the Linux account manager.")
    return result


def color(text, code, stream=None):
    stream = stream or sys.stdout
    return f"\x1b[{code}m{text}\x1b[39m" if stream.isatty() and "NO_COLOR" not in os.environ else text


def resolve(value, accounts, *, enroll=False):
    query = value.strip().casefold()
    if re.fullmatch(r"[^\s@<>\x00-\x1f\x7f]+@[\w-]+(?:\.[\w-]+)+", query):
        if enroll or query in accounts:
            return query
        raise ValueError(f"No cached login for this account. Run: vscodex login {query}")
    fragment = query.removesuffix("...").removesuffix("…")
    if not fragment:
        raise ValueError("Enter a full email or a unique part of a known email.")
    matches = sorted(name for name in accounts if fragment in name)
    if len(matches) > 1:
        raise ValueError("Several emails match: " + ", ".join(matches) + ". Enter a longer fragment.")
    if not matches:
        raise ValueError("No matching account. For a new login enter its full email address.")
    return matches[0]


def display_status(state, accounts):
    workers = state.get("running", [])
    selected = state["selected"]
    print("Selected for next Linux VS Code window load:", color(selected or "original", "94"))
    names = set(accounts) | {worker["email"] for worker in workers if worker.get("email")}
    if selected:
        names.add(selected)
    for email in sorted(names):
        flags = [color("[cached]", "38;2;135;206;235") if email in accounts else color("[login needed]", "91")]
        if any(worker.get("email") == email for worker in workers):
            flags.append(color("[in use]", "92"))
        print(" ", color(email, "94"), *flags)
    for worker in workers:
        email = worker.get("email")
        workspace = worker.get("workspaceStorageId")
        label = f" (workspace {workspace})" if isinstance(workspace, str) and re.fullmatch(r"[a-f0-9]{32}", workspace) else ""
        print(f"  Backend PID {worker['pid']}{label}:", color(email, "94") if email else "account unconfirmed")


def main(argv=None):
    parser = argparse.ArgumentParser(prog="vscodex", description=__doc__)
    commands = parser.add_subparsers(dest="action", required=True)
    login = commands.add_parser("login", help="authorize an independent device login on this host")
    login.add_argument("account", help="full email or unique fragment of a known account")
    login.add_argument("--again", action="store_true", help="replace a previously authorized login")
    use = commands.add_parser("use", help="select an account for new VS Code backends on this host")
    use.add_argument("account", help="full email, unique fragment, or original")
    commands.add_parser("status", help="show this host's next selection, cached logins and running backends")
    args = parser.parse_args(argv)
    try:
        state = rpc({"op": "status"})
        accounts = {email.casefold() for email in state["accounts"]}
        if args.action == "status":
            display_status(state, accounts)
            return 0
        if args.action == "login":
            known = accounts | ({state["selected"]} if state.get("selected") else set())
            email = resolve(args.account, known, enroll=True)
            if rpc({"op": "login", "email": email, "again": args.again}).get("cached") is not True:
                raise ValueError("Device login was not confirmed.")
            print(color(f"Linux device login cached for {email}.", "92"))
        else:
            email = None if args.account.strip().casefold() == "original" else resolve(args.account, accounts)
            result = rpc({"op": "select", "email": email})
            if result.get("selected", "") != email or result.get("cached") is not True:
                raise ValueError("Linux account manager did not confirm the selection.")
            print("Selected for next Linux VS Code window load:", color(email or "original", "94"))
            print("In the target window run", color("Developer: Reload Window", "38;2;135;206;235") + ".")
    except (KeyError, ValueError, OSError, subprocess.SubprocessError) as exc:
        print(color(f"vscodex: {exc}", "91", sys.stderr), file=sys.stderr)
        return 1
    except KeyboardInterrupt:
        return 130
    return 0


if __name__ == "__main__":
    sys.exit(main())
