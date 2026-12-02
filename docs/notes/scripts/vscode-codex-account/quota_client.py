"""Read the signed-in account's ordinary Codex weekly allowance over native stdio."""
from collections import deque
from contextlib import contextmanager
from functools import partial
import json
import os
from pathlib import Path
import queue
import subprocess
import tempfile
import threading
import time

import backend


def weekly_window(data):
    if not isinstance(data, dict):
        raise ValueError("Invalid Codex rate-limit response.")
    buckets = data.get("rateLimitsByLimitId")
    if buckets is None:
        bucket = data.get("rateLimits")
    else:
        bucket = buckets.get("codex") if isinstance(buckets, dict) else None
    if not isinstance(bucket, dict) or bucket.get("limitId") not in (None, "codex"):
        raise ValueError("No ordinary Codex allowance in the server response.")
    windows = [v for v in (bucket.get("primary"), bucket.get("secondary"))
               if isinstance(v, dict) and v.get("windowDurationMins") == 7 * 24 * 60]
    if len(windows) != 1:
        raise ValueError("Expected one seven-day window in the ordinary Codex allowance.")
    used = windows[0].get("usedPercent")
    resets = windows[0].get("resetsAt")
    if type(used) is not int or not 0 <= used <= 100:
        raise ValueError("Server did not report a valid weekly usage percentage.")
    if resets is not None and (type(resets) is not int or resets < 0):
        raise ValueError("Server did not report a valid weekly reset time.")
    return {"usedPercent": used, "resetsAt": resets}


def verify_identity(result, email):
    identity = result.get("account") if isinstance(result, dict) else None
    if (not isinstance(identity, dict) or identity.get("type") != "chatgpt"
            or not isinstance(identity.get("email"), str) or identity["email"].casefold() != email.casefold()):
        raise ValueError("The active native account did not match the requested ChatGPT login.")


class Client:
    """A sequential RPC caller; notifications can precede the reply to turn/start."""
    def __init__(self, proc, cwd, tokens):
        self.proc = proc
        self.cwd = str(cwd)
        self.tokens = tokens
        self.previous = None
        self.workspace = None
        self.next_id = 0
        self.pending_events = deque()
        self.incoming = queue.Queue()
        self.reader = threading.Thread(target=self._read, daemon=True)
        self.reader.start()

    def _read(self):
        try:
            for line in self.proc.stdout:
                msg = json.loads(line)
                if not isinstance(msg, dict):
                    break
                self.incoming.put(msg)
        except (OSError, ValueError):
            pass
        finally:
            self.incoming.put(None)

    def _receive(self, deadline):
        while True:
            try:
                msg = self.incoming.get(timeout=max(0, deadline - time.monotonic()))
            except queue.Empty:
                raise TimeoutError("Timed out waiting for Codex.") from None
            if msg is None:
                self.incoming.put(None)
                raise RuntimeError("Native Codex connection closed.")
            if "method" not in msg or "id" not in msg:
                return msg
            if msg["method"] == "account/chatgptAuthTokens/refresh":
                try:
                    fresh = self.tokens(self.previous)
                    account_id = (msg.get("params") or {}).get("previousAccountId")
                    if fresh["chatgptAccountId"] != self.workspace or (account_id and account_id != self.workspace):
                        raise ValueError("Account changed.")
                except (ValueError, OSError, subprocess.SubprocessError):
                    backend.send(self.proc.stdin, {"id": msg["id"], "error": {"code": -32000,
                                 "message": "Cached account could not be renewed."}})
                    raise ValueError("Cached account could not be renewed.") from None
                self.previous = fresh["accessToken"]
                backend.send(self.proc.stdin, {"id": msg["id"], "result": fresh})
                continue
            backend.send(self.proc.stdin, {"id": msg["id"], "error": {"code": -32601,
                         "message": "Interactive requests are not supported by the quota watcher."}})
            return msg

    def request(self, method, params, timeout=30):
        self.next_id += 1
        rid = self.next_id
        backend.send(self.proc.stdin, {"id": rid, "method": method, "params": params})
        deadline = time.monotonic() + timeout
        while True:
            msg = self._receive(deadline)
            if "method" in msg:
                self.pending_events.append(msg)
            elif msg.get("id") == rid:
                if "error" in msg or "result" not in msg:
                    raise RuntimeError(f"Native Codex rejected {method}.")
                return msg["result"]

    def notification(self, timeout=30):
        if self.pending_events:
            return self.pending_events.popleft()
        deadline = time.monotonic() + timeout
        while True:
            msg = self._receive(deadline)
            if "method" in msg:
                return msg

    def weekly(self):
        data = self.request("account/rateLimits/read", {})
        if isinstance(data, dict) and data.get("accountId") not in (None, self.workspace):
            raise ValueError("Quota response belongs to a different ChatGPT workspace.")
        return weekly_window(data)

    def login(self, email):
        self.request("initialize", {"clientInfo": {"name": "vscodex", "version": "1"},
                                    "capabilities": {"experimentalApi": True}})
        backend.send(self.proc.stdin, {"method": "initialized"})
        initial = self.tokens(None)
        self.previous = initial["accessToken"]
        self.workspace = initial["chatgptAccountId"]
        self.request("account/login/start", dict(type="chatgptAuthTokens", **initial))
        verify_identity(self.request("account/read", {"refreshToken": False}), email)


@contextmanager
def session(email):
    if os.name != "nt":
        raise ValueError("Use the registered Windows VS Code Codex accounts for this watcher.")
    import account

    slot, expected = account.resolve_account(email)
    if expected.casefold() != email.casefold():
        raise ValueError("Use the full registered account email.")
    settings = account.read_settings()[3]
    launcher = account.installed_launcher(settings)
    exe = subprocess.check_output([str(launcher), "--vscodex-bundled-path"], encoding="utf-8",
                                  stderr=subprocess.DEVNULL, timeout=10, creationflags=subprocess.CREATE_NO_WINDOW).strip()
    env = os.environ.copy()
    for key in ("CODEX_SQLITE_HOME", "CODEX_API_KEY", "OPENAI_API_KEY", "OPENAI_BASE_URL"):
        env.pop(key, None)
    proxy = settings.get("http.proxy")
    if isinstance(proxy, str) and proxy.strip():
        env.update(HTTP_PROXY=proxy.strip(), HTTPS_PROXY=proxy.strip(), ALL_PROXY=proxy.strip())

    renew = partial(backend.local_request, env=env, stderr=subprocess.DEVNULL, timeout=25,
                    creationflags=subprocess.CREATE_NO_WINDOW)

    def tokens(previous):
        with account.account_lock(slot):
            return backend.login_tokens(exe, slot, previous, expected_email=email, renew=renew)

    # Keep the probe's native history, config and empty workspace out of both the
    # editor's real workspace and the credential store. Only the auth helper opens the slot.
    with tempfile.TemporaryDirectory(prefix="quota-", dir=account.ROOT) as tmp:
        home, cwd = Path(tmp) / "home", Path(tmp) / "work"
        home.mkdir()
        cwd.mkdir()
        with backend.server(exe, ["-c", 'cli_auth_credentials_store="ephemeral"', "app-server"],
                            home, cwd=cwd, env=env, stderr=subprocess.DEVNULL,
                            creationflags=subprocess.CREATE_NO_WINDOW) as proc:
            client = Client(proc, cwd, tokens)
            client.login(email)
            yield client
