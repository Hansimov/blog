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
        reset = 100 + watch.WEEK
        send = Mock()
        watch.poll(self.journal, self.b, self.session([(80, reset)]), send)
        send.assert_not_called()

        def submit(client, claim, accept):
            claim("thread", "message", {"usedPercent": 0, "resetsAt": None})
            self.assertEqual(self.reopen().read(self.a)["phase"], "sending")
            accept("turn")
            self.assertEqual(self.reopen().read(self.a)["phase"], "accepted")
            return {"turnId": "turn", "replyReceived": True}

        with patch.object(watch, "stamp", return_value=100):
            watch.poll(self.journal, self.a, self.session([(0, None), (0, reset)]), submit)
        state = self.reopen()
        self.assertEqual(state.read(self.a)["resetProof"]["status"], "awaiting-repeat")
        with patch.object(watch, "stamp", return_value=state.read(self.a)["afterSend"]["at"] + 30):
            watch.poll(state, self.a, self.session([(0, reset + 1)]), send)
        self.assertTrue(watch.has_readback(self.reopen().read(self.a)))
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
        state.update(self.b, phase="sent", completedAt=100, resetProof={"status": "confirmed"})
        self.assertEqual(watch.result_code(state.data["accounts"].values()), watch.REVIEW)

    def test_readback_retry_after_confirmed_turn_never_resubmits(self):
        self.journal.update(self.a, phase="sent", sentAt=90, completedAt=100,
                            beforeSend={"usedPercent": 0, "resetsAt": None}, resetAligned=True)
        send = Mock()
        watch.poll(self.journal, self.a, self.session([]), send)
        self.assertEqual(self.reopen().read(self.a)["phase"], "sent")
        with patch.object(watch, "stamp", return_value=701):
            watch.poll(self.journal, self.a, self.session([(0, 123)]), send)
        entry = self.reopen().read(self.a)
        self.assertEqual(entry["resetProof"]["status"], "outside-submission")
        self.assertEqual(watch.result_code([entry]), watch.PENDING)
        send.assert_not_called()

    def test_old_cycle_confirms_timing_when_full_reading_already_has_new_reset(self):
        end = 100 + watch.WEEK
        def sample(at, reset):
            return {"at": at, "usedPercent": 0, "resetsAt": reset}

        entry = {"phase": "sent", "sentAt": 100, "completedAt": 120,
                 "beforeSend": sample(100, end), "first": {"at": 50, "usedPercent": 12, "resetsAt": 500}}
        for at, reset, expected in [(123, end, "awaiting-repeat"), (140, end + 1, "awaiting-repeat"),
                                    (153, end - 1, "confirmed")]:
            entry["resetProof"] = watch.reset_proof(entry, sample(at, reset))
            self.assertEqual(entry["resetProof"]["status"], expected)
            self.assertEqual(entry["resetProof"]["baseline"], "first")
        self.assertEqual(watch.result_code([entry]), 0)
        del entry["first"]
        self.assertEqual(watch.reset_proof(entry, sample(190, end))["status"], "no-cycle-change")

    def test_drifting_or_delayed_start_stays_pending(self):
        end = 100 + watch.WEEK
        entry = {"phase": "sent", "sentAt": 100, "completedAt": 140,
                 "beforeSend": {"usedPercent": 0, "resetsAt": None}}
        for at, reset, expected in [(140, end - 2, "awaiting-repeat"), (171, end + 3, "awaiting-repeat"),
                                    (201, end + 20, "during-turn"), (240, None, "missing-reset"),
                                    (900, end + 60, "outside-submission")]:
            entry["resetProof"] = watch.reset_proof(entry, {"at": at, "usedPercent": 0, "resetsAt": reset})
            self.assertEqual(entry["resetProof"]["status"], expected)
            self.assertEqual(watch.result_code([entry]), watch.PENDING)

    def test_event_lock_account_set_and_names(self):
        with watch.exclusive(self.path.parent) as first, watch.exclusive(self.path.parent) as second:
            self.assertTrue(first)
            self.assertFalse(second)
        with self.assertRaises(ValueError):
            watch.Journal(self.path, "test", [self.b])
        for bad in ("../nested", "CON", "nul.txt", "two words"):
            with self.subTest(bad=bad), self.assertRaises(watch.argparse.ArgumentTypeError):
                watch.event_name(bad)
