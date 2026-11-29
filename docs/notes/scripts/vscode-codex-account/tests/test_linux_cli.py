from contextlib import redirect_stderr, redirect_stdout
import io
from pathlib import Path
import subprocess
import sys
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import linux_cli


class LinuxAccountCLITest(unittest.TestCase):
    def setUp(self):
        self.accounts = ["operator.alpha@example.test", "beta@example.test"]
        self.current = self.accounts[0]
        self.calls = []
        def manage(req):
            self.calls.append(req)
            if req["op"] == "status":
                return {"selected": self.current, "cached": True, "accounts": self.accounts,
                        "running": [{"email": self.accounts[1], "pid": 17}]}
            if req["op"] == "login":
                self.accounts.append(req["email"])
                return {"cached": True}
            self.current = req["email"]
            return {"selected": self.current, "cached": True}
        change = patch.object(linux_cli, "rpc", side_effect=manage)
        change.start()
        self.addCleanup(change.stop)

    def invoke(self, *args, code=0):
        std, err = io.StringIO(), io.StringIO()
        with redirect_stdout(std), redirect_stderr(err):
            self.assertEqual(linux_cli.main(list(args)), code)
        return std.getvalue() + err.getvalue()

    def test_use_substring_and_original_status_distinguishes_running(self):
        self.invoke("use", "ALP")
        self.assertEqual(self.calls[-1], {"op": "select", "email": self.accounts[0]})
        output = self.invoke("status")
        self.assertIn(f"load: {self.accounts[0]}", output)
        self.assertIn(f"{self.accounts[1]} [cached] [in use]", output)
        self.assertIn(f"Backend PID 17: {self.accounts[1]}", output)
        self.assertNotIn(f"{self.accounts[0]} [cached] [in use]", output)
        self.invoke("use", "original")
        self.assertIsNone(self.current)

    def test_missing_and_ambiguous_do_not_change_selection(self):
        text = self.invoke("use", "unknown@example.test", code=1)
        self.assertIn("vscodex login unknown@example.test", text)
        self.invoke("use", "example.test", code=1)
        self.assertEqual(self.calls, [{"op": "status"}, {"op": "status"}])

    def test_login_full_email_and_known_fragment(self):
        self.invoke("login", "Team@Example.Test")
        self.assertEqual(self.calls[-1], {"op": "login", "email": "team@example.test", "again": False})
        self.invoke("login", "Tea...", "--again")
        self.assertEqual(self.calls[-1], {"op": "login", "email": "team@example.test", "again": True})


class LocalLinuxManagerTest(unittest.TestCase):
    def test_login_uses_same_host_manager_and_visible_device_prompt(self):
        result = subprocess.CompletedProcess([], 0, b'{"cached":true}', None)
        with patch("subprocess.run", return_value=result) as run:
            self.assertTrue(linux_cli.rpc({"op": "login", "email": "someone@example.test"})["cached"])
        self.assertEqual(run.call_args.args[0], [str(linux_cli.MANAGER)])
        self.assertNotIn("stderr", run.call_args.kwargs)
