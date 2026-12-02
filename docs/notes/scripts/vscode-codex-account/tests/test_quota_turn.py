import sys
import unittest
from pathlib import Path
from uuid import UUID


sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from quota_turn import send_once


class FakeClient:
    cwd = "empty-workspace"

    def __init__(self, used=0):
        self.used = used
        self.events = []
        self.notices = []
        self.start_error = None

    def request(self, method, params):
        self.events.append((method, params))
        if method == "thread/start":
            return {"thread": {"id": "thread", "ephemeral": True}, "modelProvider": "openai",
                    "approvalPolicy": "never", "sandbox": {"type": "readOnly", "networkAccess": False}}
        if method == "turn/start":
            if self.start_error:
                raise self.start_error
            return {"turn": {"id": "turn"}}
        raise AssertionError(method)

    def weekly(self):
        self.events.append(("weekly", None))
        return {"usedPercent": self.used, "resetsAt": None}

    def notification(self, timeout):
        assert timeout > 0
        if not self.notices:
            raise TimeoutError("no further events")
        return self.notices.pop(0)

    def claim(self, thread, message, quota):
        self.events.append(("claim", (thread, message, quota)))

    def accept(self, turn):
        self.events.append(("accepted", turn))


def reply(thread="thread", turn="turn"):
    return {"method": "item/completed", "params": {"threadId": thread, "turnId": turn,
            "item": {"type": "agentMessage", "text": "OK"}}}


def completed(status="completed", items=None):
    return {"method": "turn/completed", "params": {"threadId": "thread",
            "turn": {"id": "turn", "status": status, "items": items or []}}}


class QuotaTurnTest(unittest.TestCase):
    def test_one_message_after_a_durable_claim_and_matching_success(self):
        client = FakeClient()
        client.notices = [reply("other"), reply(turn="other"), reply(), completed()]
        result = send_once(client, client.claim, client.accept)
        self.assertTrue(result["replyReceived"])
        self.assertEqual(result["turnId"], "turn")
        self.assertEqual([name for name, _ in client.events],
                         ["thread/start", "weekly", "claim", "turn/start", "accepted"])
        thread_params = client.events[0][1]
        self.assertTrue(thread_params["ephemeral"])
        self.assertEqual(thread_params["cwd"], client.cwd)
        self.assertEqual(thread_params["sandbox"], "read-only")
        self.assertEqual(thread_params["approvalPolicy"], "never")
        thread_id, message_id, quota = client.events[2][1]
        self.assertEqual(quota["usedPercent"], 0)
        self.assertEqual(UUID(message_id).version, 4)
        sent = client.events[3][1]
        self.assertEqual((sent["threadId"], sent["clientUserMessageId"]), (thread_id, message_id))
        self.assertEqual(len(sent["input"]), 1)

    def test_completion_can_carry_the_reply(self):
        client = FakeClient()
        client.notices = [completed(items=[{"type": "agentMessage", "text": "OK"}])]
        self.assertTrue(send_once(client, client.claim, client.accept)["replyReceived"])

    def test_quota_changed_or_cannot_persist_claim_does_not_send(self):
        client = FakeClient(used=1)
        self.assertIsNone(send_once(client, client.claim, client.accept))
        self.assertEqual([name for name, _ in client.events], ["thread/start", "weekly"])
        client.used = 0
        def unavailable(*args):
            raise OSError("journal unavailable")
        with self.assertRaises(OSError):
            send_once(client, unavailable, client.accept)
        self.assertNotIn("turn/start", [name for name, _ in client.events])

    def test_failed_and_unknown_outcomes_are_never_retried(self):
        for notices, start_error, error in [
                ([reply(turn="other"), completed()], None, RuntimeError),
                ([reply(), completed("failed")], None, RuntimeError),
                ([], None, TimeoutError),
                ([], TimeoutError("lost before acknowledgement"), TimeoutError)]:
            with self.subTest(notices=notices, start_error=start_error):
                client = FakeClient()
                client.notices = notices
                client.start_error = start_error
                with self.assertRaises(error):
                    send_once(client, client.claim, client.accept)
                names = [name for name, _ in client.events]
                self.assertEqual(names.count("turn/start"), 1)
                self.assertEqual(names.count("claim"), 1)
                self.assertEqual(names.count("accepted"), int(start_error is None))
