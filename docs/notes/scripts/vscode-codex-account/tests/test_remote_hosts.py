from argparse import Namespace
from contextlib import redirect_stdout
import io
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import threading
import unittest
from unittest.mock import patch


if os.name == "nt":
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
    import account
    import remote_hosts


def plain(text, _color):
    return text


@unittest.skipUnless(os.name == "nt", "Windows account manager")
class BoundHostsTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        root = Path(tmp.name)
        for key, value in (("ROOT", root), ("ACCOUNTS", root / "accounts"), ("SELECTED", root / "selected")):
            change = patch.object(account, key, value)
            change.start()
            self.addCleanup(change.stop)
        self.log = io.StringIO()
        redirect = redirect_stdout(self.log)
        redirect.__enter__()
        self.addCleanup(redirect.__exit__, None, None, None)
        for name in ("alpha", "beta"):
            slot = account.ACCOUNTS / name
            slot.mkdir(parents=True)
            (slot / "email").write_text(name + "@example.test")
        change = patch.object(account, "check_login")
        change.start()
        self.addCleanup(change.stop)
        self.remote_selection = {}
        self.calls = []
        change = patch.object(remote_hosts, "rpc", side_effect=self.respond)
        self.mock_rpc = change.start()
        self.addCleanup(change.stop)

    def respond(self, host, request):
        self.calls.append((host, request))
        if request["op"] == "status":
            return {"selected": self.remote_selection.get(host)}
        if request["op"] == "login":
            return {"cached": True}
        self.remote_selection[host] = request["email"]
        return {"selected": request["email"], "cached": request["email"] != "beta@example.test"}

    def manage(self, action, host="workbox", **kwargs):
        remote_hosts.manage(Namespace(remote_action=action, host=host, **kwargs), plain)

    def test_add_sync_login_original_and_remove(self):
        account.select("alpha", plain)
        self.assertFalse(self.mock_rpc.called)
        self.manage("add")
        self.assertEqual(self.remote_selection["workbox"], "alpha@example.test")
        account.select("bet", plain)
        self.assertEqual(self.calls[-1], ("workbox", {"op": "select", "email": "beta@example.test",
                                                      "allowMissing": True}))
        self.assertIn("vscodex remote login workbox beta@example.test", self.log.getvalue())
        self.manage("login", account="bet", again=False)
        self.assertEqual(self.calls[-1][1], {"op": "login", "email": "beta@example.test", "again": False})
        account.select("original", plain)
        self.assertIsNone(self.remote_selection["workbox"])
        self.manage("remove")
        self.mock_rpc.reset_mock()
        account.select("alpha", plain)
        self.assertFalse(self.mock_rpc.called)
        self.assertEqual(remote_hosts.hosts(), [])

    def test_offline_host_keeps_local_choice_and_other_binding_can_succeed(self):
        self.manage("add", "box1")
        self.manage("add", "box2")
        def partially_offline(host, request):
            if host == "box1":
                raise ValueError("fixture unavailable")
            return self.respond(host, request)
        self.mock_rpc.side_effect = partially_offline
        with self.assertRaisesRegex(ValueError, "Windows selection is saved"):
            account.select("alpha", plain)
        self.assertEqual(account.selected_slot(), "alpha")
        self.assertEqual(self.remote_selection["box2"], "alpha@example.test")
        with self.assertRaisesRegex(ValueError, "fixture unavailable"):
            self.manage("remove", "box1")
        self.assertIn("box1", remote_hosts.hosts())
        self.mock_rpc.side_effect = self.respond
        account.select("alpha", plain)
        self.assertEqual(self.remote_selection["box1"], "alpha@example.test")

    def test_slow_first_rpc_cannot_supersede_newer_use(self):
        self.manage("add")
        started, resume = threading.Event(), threading.Event()
        def delayed(host, request):
            if request.get("email") == "alpha@example.test":
                started.set()
                if not resume.wait(timeout=4):
                    raise ValueError("test timeout")
            return self.respond(host, request)
        self.mock_rpc.side_effect = delayed
        errors = []
        def select(name):
            try:
                account.select(name, plain)
            except Exception as error:
                errors.append(error)
        first = threading.Thread(target=select, args=("alpha",))
        second = threading.Thread(target=select, args=("beta",))
        first.start()
        try:
            self.assertTrue(started.wait(timeout=4))
            second.start()
        finally:
            resume.set()
        first.join(timeout=6)
        second.join(timeout=6)
        self.assertFalse(first.is_alive() or second.is_alive())
        self.assertFalse(errors)
        self.assertEqual(self.remote_selection["workbox"], "beta@example.test")


@unittest.skipUnless(os.name == "nt", "Windows OpenSSH client")
class SSHRequestTest(unittest.TestCase):
    def test_fixed_command_and_only_json_on_stdin(self):
        message = {"op": "select", "email": "dev@example.test", "allowMissing": True}
        with patch("subprocess.run", return_value=subprocess.CompletedProcess([], 0, b'{"cached":true}', b"")) as run:
            for name in ("-Fbad", "x@y", "one;two", "x\ncommand", "A/B"):
                with self.assertRaises(ValueError):
                    remote_hosts.rpc(name, message)
            run.assert_not_called()
            self.assertEqual(remote_hosts.rpc("Work-Box", message), {"cached": True})
        command = run.call_args.args[0]
        self.assertIn("StrictHostKeyChecking=yes", command)
        self.assertIn("BatchMode=yes", command)
        self.assertEqual(command[-3:], ["--", "work-box", remote_hosts.MANAGER])
        self.assertNotIn(message["email"], str(command))
        self.assertEqual(json.loads(run.call_args.kwargs["input"]), message)
