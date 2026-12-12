import copy
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

SCRIPT = Path(__file__).resolve().parents[1] / "v2ray_vscode_marketplace.py"
sys.path.insert(0, str(SCRIPT.parent))
import v2ray_vscode_marketplace as market


def baseline():
    relay = "via-local-v2ray-http-11111"
    return {
        "inbounds": [{"port": 11118, "protocol": "socks"}, {"port": 11119, "protocol": "http"}],
        "outbounds": [
            {"protocol": "vmess", "proxySettings": {"tag": relay}},
            {"tag": relay, "protocol": "http", "settings": {"servers": [{"address": "127.0.0.1", "port": 11111}]}},
        ],
        "routing": {"rules": [{"type": "field", "network": "tcp", "outboundTag": relay}]},
    }


class MarketplaceTests(unittest.TestCase):
    def test_reversible_and_idempotent_with_both_inbound_scopes(self):
        for tag in (None, "http-in"):
            with self.subTest(tag=tag):
                original = baseline()
                if tag:
                    original["inbounds"][-1]["tag"] = tag
                snapshot = copy.deepcopy(original)
                updated, enabled, scope = market.transform(original, "enable")
                self.assertEqual(original, snapshot)
                self.assertFalse(enabled)
                self.assertEqual(updated["outbounds"][:-1], original["outbounds"])
                self.assertEqual(updated["routing"]["rules"][1:], original["routing"]["rules"])
                route = updated["routing"]["rules"][0]
                self.assertEqual(route["domain"], [
                    "full:marketplace.visualstudio.com", "full:openai.gallery.vsassets.io",
                    "full:openai.gallerycdn.vsassets.io",
                ])
                self.assertEqual(route.get("inboundTag"), [tag] if tag else None)
                self.assertIn("tagged" if tag else "all inbounds", scope)
                self.assertIs(market.transform(updated, "enable")[0], updated)
                self.assertTrue(market.transform(updated, "status")[1])
                self.assertEqual(market.transform(updated, "disable")[0], original)
                self.assertIs(market.transform(original, "disable")[0], original)

    def test_conflicting_or_shared_outbound_rejected(self):
        updated, _, _ = market.transform(baseline(), "enable")
        for mutation in ("edited relay", "foreign reference", "balancer", "default outbound"):
            with self.subTest(mutation=mutation):
                config = copy.deepcopy(updated)
                if mutation == "edited relay":
                    config["outbounds"][-1]["settings"]["servers"][0]["port"] = 11119
                elif mutation == "foreign reference":
                    config["outbounds"][0]["proxySettings"]["tag"] = market.TAG
                elif mutation == "balancer":
                    config["routing"]["balancers"] = [{"selector": ["vscode-"]}]
                else:
                    config["outbounds"].insert(0, config["outbounds"].pop())
                with self.assertRaises(ValueError):
                    market.transform(config, "disable")

    def test_lost_priority_allows_removal(self):
        config, _, _ = market.transform(baseline(), "enable")
        config["routing"]["rules"].insert(0, {"type": "field", "network": "udp", "outboundTag": "other"})
        with self.assertRaises(ValueError):
            market.transform(config, "enable")
        removed, _, _ = market.transform(config, "disable")
        self.assertEqual(removed["routing"]["rules"], config["routing"]["rules"][0:1] + config["routing"]["rules"][2:])

    def test_cli_preserves_input_private_output_and_noop_bytes(self):
        with tempfile.TemporaryDirectory() as tmp:
            source, output, second = [Path(tmp) / name for name in ("source", "out", "second")]
            raw = json.dumps(baseline()).encode()
            source.write_bytes(raw)

            def enable(src, dst):
                return subprocess.run([sys.executable, str(SCRIPT), "enable", "--config", str(src), "--output", str(dst)],
                                      capture_output=True).returncode

            self.assertEqual(enable(source, output), 0)
            self.assertEqual(source.read_bytes(), raw)
            self.assertNotEqual(enable(output, source), 0)
            self.assertEqual(source.read_bytes(), raw)
            self.assertEqual(enable(output, second), 0)
            self.assertEqual(output.read_bytes(), second.read_bytes())
            if os.name == "posix":
                self.assertEqual(output.stat().st_mode & 0o777, 0o600)


if __name__ == "__main__":
    unittest.main()
