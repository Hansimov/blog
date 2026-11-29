import base64
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import time
import unittest


SOURCE = Path(__file__).resolve().parents[1]
FIRST = "first@example.invalid"
SECOND = "second@example.invalid"


def token(email):
    claims = json.dumps({"email": email, "exp": int(time.time() + 3600)}).encode()
    return "fixture." + base64.urlsafe_b64encode(claims).decode() + ".signature"


def auth(email):
    jwt = token(email)
    return json.dumps({"tokens": {"id_token": jwt, "access_token": jwt, "account_id": "workspace"}})


@unittest.skipUnless(sys.platform.startswith("linux"), "Linux remote native account handoff")
class LinuxAccountTest(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.home = Path(temp.name)
        self.shared = self.home / ".codex"
        self.shared.mkdir()
        self.bin = self.home / ".local/bin"
        self.root = self.home / ".local/share/vscode-codex-account"
        self.env = {"PATH": str(self.bin) + ":" + os.defpath, "HOME": temp.name,
                    "CODEX_INTERNAL_ORIGINATOR_OVERRIDE": "codex_vscode"}
        subprocess.run(["bash", SOURCE / "install-linux.sh", "install"], env=self.env,
                       capture_output=True, check=True)
        self.original = self.shared / "auth.json"
        self.original.write_text(auth(FIRST))
        self.snapshot = self.original.read_bytes()
        extensions = self.home / ".vscode-server/extensions"
        import platform
        suffix, arch = {"aarch64": ("arm64", "aarch64"), "x86_64": ("x64", "x86_64")}[platform.machine()]
        bundle = extensions / ("openai.chatgpt-1.0.0-linux-" + suffix)
        self.native = bundle / "bin" / ("linux-" + arch) / "codex"
        self.native.parent.mkdir(parents=True)
        (bundle / "package.json").write_text(json.dumps({"publisher": "OpenAI", "name": "chatgpt", "version": "1.0.0"}))
        (extensions / "extensions.json").write_text(json.dumps([
            {"relativeLocation": bundle.name, "identifier": {"id": "openai.chatgpt"}}]))
        self.env["PATH"] += ":" + str(self.native.parent)
        self.native.write_text(
            "#!/usr/bin/env python3\n"
            "import base64,json,os,pathlib,sys\n"
            "h=pathlib.Path(os.environ['CODEX_HOME'])\n"
            "if 'login' in sys.argv:\n"
            " (h/'auth.json').write_text(os.environ['LOGIN_AUTH']);sys.exit(0)\n"
            "read=lambda t:json.loads(base64.urlsafe_b64decode(t.split('.')[1]+'==='))['email']\n"
            "email=read(json.loads((h/'auth.json').read_bytes())['tokens']['id_token'])\n"
            "for line in sys.stdin:\n"
            " r=json.loads(line);m=r['method'];res={}\n"
            " if m=='account/login/start': email=read(r['params']['accessToken'])\n"
            " if m=='account/read':res={'account':{'type':'chatgpt','email':os.getenv('REPLY_EMAIL',email)}}\n"
            " if m=='test/home':res={'home':str(h),'ephemeral':any('ephemeral' in a for a in sys.argv)}\n"
            " print(json.dumps({'id':r['id'],'result':res}),flush=True)\n")
        self.native.chmod(0o700)

    def request(self, op, *, ok=True, env=None, **values):
        result = subprocess.run([self.root / "vscodex-manage"], env=env or self.env,
                                input=json.dumps(dict(op=op, **values)).encode() + b"\n",
                                capture_output=True, timeout=10)
        if not ok:
            self.assertNotEqual(result.returncode, 0)
            self.assertEqual(result.stdout, b"")
            return
        self.assertEqual(result.returncode, 0, result.stderr)
        return json.loads(result.stdout)

    def server(self, env=None):
        proc = subprocess.Popen([self.bin / "vscodex-app-server", "app-server"], env=env or self.env,
                                stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
        def finish():
            if proc.poll() is None:
                proc.kill()
            proc.wait()
            for pipe in (proc.stdin, proc.stdout, proc.stderr):
                pipe.close()
        self.addCleanup(finish)
        return proc

    @staticmethod
    def rpc(proc, method):
        params = {"clientInfo": {"name": "test"}} if method == "initialize" else {}
        proc.stdin.write(json.dumps({"id": 1, "method": method, "params": params}).encode() + b"\n")
        proc.stdin.flush()
        line = proc.stdout.readline()
        return json.loads(line)["result"] if line else None

    def test_switches_affect_next_window_keep_shared_home_and_bind_each_login(self):
        self.assertEqual(self.request("status")["accounts"], [FIRST])
        self.request("select", email=FIRST)
        proc = self.server()
        self.rpc(proc, "initialize")
        self.assertEqual(self.rpc(proc, "account/read")["account"]["email"], FIRST)
        self.request("login", email=SECOND, env=dict(self.env, LOGIN_AUTH=auth(SECOND)))
        self.assertEqual(self.request("check", email=SECOND), {"cached": True})
        self.request("select", email=SECOND)
        newer = self.server()
        self.rpc(newer, "initialize")
        self.assertEqual(self.rpc(newer, "account/read")["account"]["email"], SECOND)
        self.assertEqual(self.rpc(proc, "account/read")["account"]["email"], FIRST)
        self.assertEqual(self.rpc(newer, "test/home"), {"home": str(self.shared), "ephemeral": True})
        self.assertEqual(self.original.read_bytes(), self.snapshot)
        self.request("select", email=None)
        plain = self.server()
        self.rpc(plain, "initialize")
        self.assertEqual(self.rpc(plain, "test/home"), {"home": str(self.shared), "ephemeral": False})
        self.assertEqual(self.rpc(plain, "account/read")["account"]["email"], FIRST)

    def test_pending_or_wrong_identity_is_never_released_to_editor(self):
        self.request("select", email=FIRST)
        self.request("select", email=SECOND, ok=False)
        self.assertEqual(self.request("status")["selected"], FIRST)
        self.request("select", email=SECOND, allowMissing=True)
        proc = self.server()
        self.assertIsNone(self.rpc(proc, "initialize"))
        self.assertNotEqual(proc.wait(timeout=5), 0)
        self.request("login", email=SECOND, env=dict(self.env, LOGIN_AUTH=auth(FIRST)), ok=False)
        self.assertFalse(self.request("check", email=SECOND)["cached"])
        self.request("login", email=SECOND, env=dict(self.env, LOGIN_AUTH=auth(SECOND)))
        other = self.server(dict(self.env, REPLY_EMAIL=FIRST))
        self.assertIsNone(self.rpc(other, "initialize"))
        self.assertNotEqual(other.wait(timeout=5), 0)
        self.assertEqual(self.original.read_bytes(), self.snapshot)

    def test_live_record_requires_a_matching_native_reply_after_account_changes(self):
        sys.path.insert(0, str(SOURCE))
        self.addCleanup(sys.path.remove, str(SOURCE))
        import linux_windows

        with linux_windows.track(self.root, os.getpid()) as tracker:
            tracker.record(FIRST)
            self.assertEqual(json.loads(tracker.path.read_bytes()), FIRST)
            tracker.from_editor(b'{"method":"account/login/start","id":11}')
            self.assertIsNone(json.loads(tracker.path.read_bytes()))
            tracker.from_editor(b'{"method":"account/read","id":12}')
            reply = {"id": 13, "result": {"account": {"email": SECOND, "type": "chatgpt"}}}
            tracker.from_native(json.dumps(reply).encode())
            self.assertIsNone(json.loads(tracker.path.read_bytes()))
            reply["id"] = 12
            tracker.from_native(json.dumps(reply).encode())
            self.assertEqual(json.loads(tracker.path.read_bytes()), SECOND)
        self.assertFalse(tracker.path.exists())


if __name__ == "__main__":
    unittest.main()
