"""Offline ARP parsing/privacy tests: no network or system changes."""
import contextlib
import importlib.util
import io
import ipaddress
import json
from pathlib import Path
import struct
import subprocess
import unittest
from unittest.mock import patch

spec = importlib.util.spec_from_file_location(
    "lan_audit", Path(__file__).resolve().parents[1] / "lan_address_audit.py")
mod = importlib.util.module_from_spec(spec)
spec.loader.exec_module(mod)
LOCAL = bytes.fromhex("020000000001")
OTHER = bytes.fromhex("020000000002")
ADDRESS = ipaddress.IPv4Address("192.0.2.20")


def arp(sender=OTHER, address=ADDRESS, operation=2):
    return (LOCAL + sender + b"\x08\x06"
            + struct.pack("!HHBBH", 1, 0x0800, 6, 4, operation)
            + sender + address.packed + LOCAL + b"\0" * 4)


class AuditTests(unittest.TestCase):
    def test_probe_does_not_claim_an_unused_ip(self):
        frame = mod.probe_frame(LOCAL, ADDRESS)
        self.assertEqual(frame[28:32], b"\0" * 4)
        self.assertEqual(frame[38:42], ADDRESS.packed)
        self.assertEqual(frame[20:22], b"\0\1")

    def test_foreign_reply_and_announcement_are_claims(self):
        for operation in (1, 2):
            self.assertEqual(mod.claim_mac(arp(operation=operation), ADDRESS, LOCAL), OTHER)

    def test_own_claim_unrelated_and_invalid_frames_ignored(self):
        for frame in (arp(sender=LOCAL), arp(address=ipaddress.IPv4Address("192.0.2.21")),
                      arp(operation=3), arp(sender=b"\xff" * 6), arp(sender=b"\0" * 6),
                      b"", arp()[:39], b"private content"):
            self.assertIsNone(mod.claim_mac(frame, ADDRESS, LOCAL))

    def test_vlan_and_qinq(self):
        frame = arp()
        vlan = frame[:12] + b"\x81\x00\0\x07" + frame[12:]
        qinq = vlan[:12] + b"\x88\xa8\0\x08" + vlan[12:]
        for tagged in (vlan, qinq):
            self.assertEqual(mod.claim_mac(tagged, ADDRESS, LOCAL), OTHER)

    def test_unrelated_ethertype_and_arp_formats_ignored(self):
        frame = arp()
        for bad in (frame[:12] + b"\x08\x00" + frame[14:],
                    frame[:18] + b"\x05\x04" + frame[20:],
                    frame[:12] + b"\x81\x00\0"):
            self.assertIsNone(mod.claim_mac(bad, ADDRESS, LOCAL))

    def test_foreign_claim_to_own_address_is_conflict(self):
        self.assertEqual(mod.summarize({OTHER}, True)["status"], "conflicting_claims")
        self.assertEqual(mod.summarize({OTHER}, False)["status"], "no_conflict_observed")
        self.assertEqual(mod.summarize({OTHER, LOCAL}, False)["status"], "conflicting_claims")
        self.assertEqual(mod.summarize(set(), True)["status"], "no_conflict_observed")

    def test_output_contains_no_ip_or_mac(self):
        with patch.object(mod, "interface_info", return_value=(LOCAL, [ipaddress.IPv4Interface("192.0.2.20/24")])), \
                patch.object(mod, "probe", return_value={OTHER}), contextlib.redirect_stdout(io.StringIO()) as output:
            self.assertEqual(mod.main(["--interface", "vmbr0"]), 1)
        text = output.getvalue()
        self.assertNotIn(str(ADDRESS), text)
        self.assertNotIn(OTHER.hex(), text)
        self.assertNotIn("02:00:00", text)
        self.assertEqual(json.loads(text)["address_label"], "A1")

    def test_off_link_or_broadcast_target_refused_before_probe(self):
        for target in ("198.51.100.7", "192.0.2.255", "192.0.2.0", "224.0.0.1", "0.0.0.0"):
            with patch.object(mod, "interface_info", return_value=(LOCAL, [ipaddress.IPv4Interface("192.0.2.20/24")])), \
                    patch.object(mod, "probe") as probe, contextlib.redirect_stdout(io.StringIO()):
                self.assertEqual(mod.main(["--interface", "vmbr0", "--target", target]), 2)
                probe.assert_not_called()

    def test_raw_command_errors_not_exposed(self):
        with patch.object(mod.subprocess, "run", return_value=subprocess.CompletedProcess([], 1, "secret", "password")):
            with self.assertRaises(mod.Refuse) as error:
                mod.interface_info("vmbr0")
        self.assertNotIn("secret", str(error.exception))
        self.assertNotIn("password", str(error.exception))

    def test_invalid_interface_never_runs_a_command(self):
        with patch.object(mod.subprocess, "run") as run:
            with self.assertRaises(mod.Refuse):
                mod.interface_info("bad;command")
            run.assert_not_called()


if __name__ == "__main__":
    unittest.main()
