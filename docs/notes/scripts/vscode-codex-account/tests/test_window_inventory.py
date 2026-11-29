from datetime import datetime
import json
from pathlib import Path
import sys
import tempfile
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import window_inventory as windows


class WindowInventoryTests(unittest.TestCase):
    def test_active_generation_workspace_and_native_ancestry(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            profile, store = root / "Code", root / "private store"
            main_start = datetime(2025, 1, 2, 12).timestamp()
            snapshot = {}

            def proc(pid, parent, start, name, args):
                snapshot[pid] = dict(parent=parent, started=main_start + start, name=name, args=args)

            proc(1, 0, 0, "code.exe", ["Code.exe", "--user-data-dir", str(profile)])
            utility = ["Code.exe", "--type=utility", "--utility-sub-type=node.mojom.NodeService"]
            binary = root / "openai.chatgpt-1.2.3-win32-x64/bin/windows-x86_64/codex.exe"
            for window, host_id, folder in (
                (1, 10, "file:///c%3A/work/client"),
                (2, 20, "vscode-remote://ssh-remote+example%40devbox/home/example/api"),
                (3, 30, "file:///c%3A/work/unrelated"),
                (4, 40, "vscode-remote://ssh-remote+old/obsolete"),
                (5, 50, "file:///c%3A/work/server"),
                (6, 60, "vscode-remote://wsl+Ubuntu/home/team/ui-host"),
            ):
                proc(host_id, 1, 10, "code.exe", utility)
                # The stale remote window's PID was reused hours after that log entry.
                if window == 4:
                    snapshot[host_id]["started"] += 3600
                storage = f"{window:032x}"
                meta = profile / "User/workspaceStorage" / storage / "workspace.json"
                meta.parent.mkdir(parents=True)
                meta.write_text(json.dumps({"folder": folder}), encoding="utf-8")
                log = profile / "logs/20250102T120002" / f"window{window}/exthost/exthost.log"
                log.parent.mkdir(parents=True)
                log.write_text(f"2025-01-02 12:00:11.000 [info] Extension host with pid {host_id} started\n"
                               f"2025-01-02 12:00:11.010 [info] Skipping acquiring lock for {meta.parent}.\n"
                               + "[info] activity\n" * 6000, encoding="utf-8")

            for host_id, slot in ((10, "alpha"), (50, "beta"), (60, "original")):
                proc(host_id + 1, host_id, 12, "vscodex-app-server.exe", ["vscodex-app-server.exe"])
                proc(host_id + 2, host_id + 1, 13, "python.exe",
                     ["python", "-I", str(store / "backend.py"), str(binary), slot, "app-server"])
                proc(host_id + 3, host_id + 2, 14, "codex.exe",
                     [str(binary), "app-server", "-c", 'cli_auth_credentials_store="ephemeral"'])
            # A helper spawned for refresh belongs to the same broker but is not another window.
            proc(14, 12, 20, "codex.exe", [str(binary), "-c", 'cli_auth_credentials_store="file"', "app-server"])
            rows = windows.inventory(snapshot, root / "unused", store)
            self.assertEqual([(r["windowId"], r["kind"], r["host"], r["label"], r["slot"]) for r in rows],
                             [(1, "local", None, "client", "alpha"), (2, "ssh", "devbox", "api", None),
                              (5, "local", None, "server", "beta"),
                              (6, "local", None, "ui-host [wsl: Ubuntu]", "original")])
            self.assertEqual(rows[1]["workspaceStorageId"], f"{2:032x}")

    def test_workspace_descriptors_wsl_and_empty_windows(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "Untitled.code-workspace"
            path.write_text('{"folders":[{"uri":"vscode-remote://ssh-remote+devbox/home/team/src"}],'
                            '/* VS Code permits comments */ "remoteAuthority":"ssh-remote+devbox",}',
                            encoding="utf-8")
            self.assertEqual(windows.describe_workspace({"workspace": path.as_uri()}, 3), ("src", "ssh", "devbox"))
            self.assertEqual(windows.describe_workspace({"folder": "vscode-remote://wsl+Ubuntu/home/dev/app"}, 4),
                             ("app", "wsl", "Ubuntu"))
            self.assertEqual(windows.describe_workspace({}, 5), ("Window 5", "local", None))

    def test_unmanaged_native_has_unknown_login(self):
        binary = "/extensions/openai.chatgpt-1.0.0-win32-x64/bin/windows-x86_64/codex.exe"
        snapshot = {1: dict(parent=0, name="code.exe", started=1, args=["Code.exe"]),
                    2: dict(parent=1, name="codex.exe", started=2, args=[binary, "app-server"])}
        self.assertEqual(dict(windows.local_backends(snapshot, Path("/private"))), {1: [None]})


if __name__ == "__main__":
    unittest.main()
