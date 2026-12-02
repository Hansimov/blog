from contextlib import ExitStack, nullcontext
import io
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from types import SimpleNamespace
from unittest.mock import Mock, patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from quota_client import Client, session, verify_identity, weekly_window


class QuotaProtocolTest(unittest.TestCase):
    @unittest.skipUnless(os.name == "nt", "Windows process creation flags")
    def test_quota_lookup_server_and_auth_refresh_start_without_console_windows(self):
        email = "reader@example.org"
        with ExitStack() as stack:
            root = Path(stack.enter_context(tempfile.TemporaryDirectory()))
            account = Mock(ROOT=root)
            account.resolve_account.return_value = (root / "slot", email)
            account.read_settings.return_value = (None, None, None, {})
            account.account_lock.return_value = nullcontext()
            stack.enter_context(patch.dict(sys.modules, account=account))
            lookup = stack.enter_context(patch("subprocess.check_output", return_value="codex.exe"))
            start = stack.enter_context(patch("subprocess.Popen"))
            client = stack.enter_context(patch("quota_client.Client"))
            tokens = stack.enter_context(patch("backend.login_tokens"))
            stack.enter_context(patch("backend.response", return_value={"result": {}}))

            with session(email):
                get_tokens = client.call_args.args[2]
                get_tokens(None)
                renew = tokens.call_args.kwargs["renew"]
                renew("codex.exe", root / "slot", "getAuthStatus", {})

            self.assertEqual(lookup.call_args.kwargs["creationflags"], subprocess.CREATE_NO_WINDOW)
            self.assertEqual(len(start.call_args_list), 2)
            for child in start.call_args_list:
                self.assertEqual(child.kwargs["creationflags"], subprocess.CREATE_NO_WINDOW)

    def test_uses_ordinary_week_not_short_window_or_other_model(self):
        week = {"windowDurationMins": 10080, "usedPercent": 31, "resetsAt": 12345}
        short = {"windowDurationMins": 300, "usedPercent": 0}
        for primary, secondary in ((week, None), (short, week)):
            bucket = {"limitId": "codex", "primary": primary, "secondary": secondary}
            for data in ({"rateLimits": bucket}, {"rateLimits": {"primary": short},
                         "rateLimitsByLimitId": {"codex": bucket, "other": {"primary": short}}}):
                with self.subTest(primary=primary, data=data):
                    self.assertEqual(weekly_window(data), {"usedPercent": 31, "resetsAt": 12345})
        week = dict(week, usedPercent=0, resetsAt=None)
        self.assertEqual(weekly_window({"rateLimits": {"primary": week}}),
                         {"usedPercent": 0, "resetsAt": None})

    def test_absent_ambiguous_or_unrecognized_allowance_fails_closed(self):
        week = {"windowDurationMins": 10080, "usedPercent": 0, "resetsAt": None}
        for data in (None, {}, {"rateLimits": {"primary": dict(week, windowDurationMins=300)}},
                     {"rateLimitsByLimitId": {"special": {"primary": week}}, "rateLimits": {"primary": week}},
                     {"rateLimitsByLimitId": {"codex": {"limitId": "special", "primary": week}}},
                     {"rateLimits": {"primary": week, "secondary": week}},
                     {"rateLimits": {"primary": dict(week, usedPercent=True)}},
                     {"rateLimits": {"primary": dict(week, usedPercent=-1)}},
                     {"rateLimits": {"primary": dict(week, resetsAt="123")}}):
            with self.subTest(data=data), self.assertRaises(ValueError):
                weekly_window(data)

    def test_requires_exact_chatgpt_identity(self):
        verify_identity({"account": {"type": "chatgpt", "email": "User@example.org"}}, "user@example.org")
        for result in (None, {}, {"account": "user@example.org"},
                       {"account": {"type": "apikey", "email": "user@example.org"}},
                       {"account": {"type": "chatgpt", "email": "other@example.org"}}):
            with self.subTest(result=result), self.assertRaises(ValueError):
                verify_identity(result, "user@example.org")

    def test_preserves_early_notification_refuses_tools_and_checks_quota_workspace(self):
        early = {"method": "turn/completed", "params": {"turn": {"id": "example-turn"}}}
        tool = {"id": "server/tool", "method": "item/tool/call", "params": {}}
        messages = [early, tool, {"id": 1, "result": {"turn": {"id": "example-turn"}}},
                    {"id": 2, "result": {"accountId": "different-workspace", "rateLimits": {
                        "primary": {"usedPercent": 0, "windowDurationMins": 10080}}}}]
        proc = SimpleNamespace(stdin=io.BytesIO(), stdout=io.BytesIO(
            b"".join(json.dumps(row).encode() + b"\n" for row in messages)))
        client = Client(proc, "unused", None)
        client.workspace = "expected-workspace"
        self.assertEqual(client.request("turn/start", {})["turn"]["id"], "example-turn")
        self.assertEqual(client.notification(), early)
        self.assertEqual(client.notification(), tool)
        sent = [json.loads(line) for line in proc.stdin.getvalue().splitlines()]
        self.assertEqual(sent[1]["id"], "server/tool")
        self.assertIn("error", sent[1])
        with self.assertRaisesRegex(ValueError, "different ChatGPT workspace"):
            client.weekly()


if __name__ == "__main__":
    unittest.main()
