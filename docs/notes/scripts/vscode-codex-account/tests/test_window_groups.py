import os
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))


@unittest.skipUnless(os.name == "nt", "Windows account status")
class WindowGroupsTest(unittest.TestCase):
    def test_remote_uses_running_identity_and_ignores_a_different_client(self):
        from account import group_windows

        windows = [
            dict(kind="local", label="app", windowId=1, slot="slot-a"),
            dict(kind="ssh", label="app", windowId=2, host="buildbox", workspaceStorageId="storage-a"),
            dict(kind="ssh", label="other", windowId=3, host="buildbox", workspaceStorageId="storage-b"),
        ]
        remote = {"buildbox": {"selected": "next@example.com", "running": [
            {"email": "running@example.com", "workspaceStorageId": "storage-a"},
            {"email": "other-client@example.com", "workspaceStorageId": "storage-c"},
        ]}}
        groups = group_windows(windows, {"slot-a": "local@example.com"}, remote)
        self.assertEqual(set(groups), {"local@example.com", "running@example.com", None})
        self.assertIn("[Windows]", groups["local@example.com"][0])
        self.assertIn("[SSH: buildbox]", groups["running@example.com"][0])
        self.assertIn("other", groups[None][0])

    def test_disagreeing_remote_identities_or_missing_evidence_stay_unconfirmed(self):
        from account import group_windows

        windows = [dict(kind="ssh", label="app", windowId=1, host="node", workspaceStorageId="s")]
        for emails in (("a@example.com", "b@example.com"), ("a@example.com", None), ()):
            workers = [dict(email=email, workspaceStorageId="s") for email in emails]
            self.assertEqual(set(group_windows(windows, {}, {"node": {"running": workers}})), {None})
