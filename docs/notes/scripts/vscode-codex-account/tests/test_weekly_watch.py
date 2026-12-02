from contextlib import contextmanager
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import Mock, patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

if sys.platform == "win32":
    import watch_weekly_quota as watch


@unittest.skipUnless(sys.platform == "win32", "Windows quota watcher")
class JournalTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.path = Path(tmp.name) / "state.json"
        self.a, self.b = "one@example.com", "two@example.com"
        with patch.object(watch.account, "resolve_account", side_effect=lambda email: (Path("."), email)), \
             patch.object(watch.account, "check_login"):
            self.journal = watch.Journal(self.path, "test", [self.a, self.b])

    def reopen(self):
        return watch.Journal(self.path, "test", [])

    def session(self, readings):
        client = Mock()
        client.weekly.side_effect = [
            {"usedPercent": used, "resetsAt": reset} for used, reset in readings
        ]

        @contextmanager
        def open_session(email):
            yield client
        return open_session

    def test_full_account_only_then_reopen_does_not_repeat(self):
        reset = watch.stamp() + watch.WEEK
        send = Mock()
        watch.poll(self.journal, self.b, self.session([(80, reset)]), send)
        send.assert_not_called()

        def submit(client, claim, accept):
            claim("thread", "message", {"usedPercent": 0, "resetsAt": None})
            self.assertEqual(self.reopen().read(self.a)["phase"], "sending")
            accept("turn")
            self.assertEqual(self.reopen().read(self.a)["phase"], "accepted")
            return {"turnId": "turn", "replyReceived": True}

        watch.poll(self.journal, self.a, self.session([(0, None), (0, reset)]), submit)
        state = self.reopen()
        self.assertTrue(state.read(self.a)["resetAligned"])
        self.assertEqual(watch.result_code(state.data["accounts"].values()), watch.PENDING)
        watch.poll(state, self.a, self.session([]), send)
        send.assert_not_called()

    def test_lost_acknowledgement_survives_restart_and_other_account_still_runs(self):
        def disconnect(client, claim, accept):
            claim("thread", "message", {"usedPercent": 0, "resetsAt": None})
            raise TimeoutError()

        watch.poll(self.journal, self.a, self.session([(0, None)]), disconnect)
        state = self.reopen()
        self.assertEqual(state.read(self.a)["phase"], "sending")
        never = Mock()
        watch.poll(state, self.a, self.session([]), never)
        never.assert_not_called()
        self.assertEqual(watch.result_code(state.data["accounts"].values()), watch.PENDING)
        state.update(self.b, phase="sent", completedAt=100, afterSend={"at": 105}, resetAligned=True)
        self.assertEqual(watch.result_code(state.data["accounts"].values()), watch.REVIEW)

    def test_readback_retry_after_confirmed_turn_never_resubmits(self):
        self.journal.update(self.a, phase="sent", sentAt=90, completedAt=100)
        send = Mock()
        watch.poll(self.journal, self.a, self.session([]), send)
        self.assertEqual(self.reopen().read(self.a)["phase"], "sent")
        with patch.object(watch, "stamp", return_value=701):
            watch.poll(self.journal, self.a, self.session([(0, 123)]), send)
        self.assertFalse(self.journal.read(self.a)["resetAligned"])
        self.assertTrue(watch.has_readback(self.journal.read(self.a)))
        send.assert_not_called()

    def test_event_lock_account_set_and_names(self):
        with watch.exclusive(self.path.parent) as first, watch.exclusive(self.path.parent) as second:
            self.assertTrue(first)
            self.assertFalse(second)
        with self.assertRaises(ValueError):
            watch.Journal(self.path, "test", [self.b])
        for bad in ("../nested", "CON", "nul.txt", "two words"):
            with self.subTest(bad=bad), self.assertRaises(watch.argparse.ArgumentTypeError):
                watch.event_name(bad)
