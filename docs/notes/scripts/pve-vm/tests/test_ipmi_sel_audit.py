"""Offline parser/clock tests; never invoke IPMI or mutate a clock/SEL."""
import importlib.util
from pathlib import Path
import unittest

ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location('ipmi_sel_audit', ROOT / 'ipmi_sel_audit.py')
audit = importlib.util.module_from_spec(spec)
spec.loader.exec_module(audit)
EMPTY = 'Entries : 0\nPercent Used : 0%\nOverflow : false\n'
FULL = 'Entries : 512\nPercent Used : 100%\nOverflow : true\n'
NOW = 1796300000


def encoded(value):
    return value.to_bytes(4, 'little').hex(' ')


class SelTests(unittest.TestCase):
    def test_full_sel_is_not_healthy(self):
        r = audit.evaluate(FULL, encoded(NOW), NOW, 0, True)
        self.assertFalse(r['ok'])
        self.assertIn('sel_overflow', r['issues'])
        self.assertIn('sel_near_capacity', r['issues'])

    def test_verified_local_encoding_is_normalized_once(self):
        r = audit.evaluate(EMPTY, encoded(NOW + 28800), NOW, 480, True)
        self.assertTrue(r['ok'])
        self.assertEqual(r['clock']['skew_seconds'], 0)

    def test_wrong_basis_is_reported_not_automatically_fixed(self):
        r = audit.evaluate(EMPTY, encoded(NOW + 28800), NOW, 0, True)
        self.assertEqual(r['issues'], ['clock_skew_or_wrong_sel_clock_basis'])

    def test_utc_and_negative_offsets(self):
        for offset in (0, -420, 330):
            self.assertTrue(audit.evaluate(EMPTY, encoded(NOW + offset * 60), NOW, offset, True)['ok'])

    def test_unsynchronized_host_is_not_a_clock_reference(self):
        r = audit.evaluate(EMPTY, encoded(NOW), NOW, 0, False)
        self.assertIn('host_time_not_synchronized', r['issues'])

    def test_malformed_responses_are_not_healthy(self):
        for data in ('', 'Entries : 0', EMPTY.replace('0%', '101%')):
            with self.assertRaises(audit.Unavailable):
                audit.capacity(data)
        for data in ('00', 'zz zz zz zz', '00 00 00 00', 'ff ff ff ff'):
            with self.assertRaises(audit.Unavailable):
                audit.sel_epoch(data)

    def test_collection_uses_only_read_commands(self):
        calls = []
        def runner(args):
            calls.append(args)
            return [EMPTY, encoded(NOW + 28800), 'yes\n'][len(calls) - 1]
        result = audit.collect(480, runner=runner, clock=lambda: NOW)
        self.assertTrue(result['ok'])
        self.assertEqual(calls, [
            ['ipmitool', '-I', 'open', 'sel', 'info'],
            ['ipmitool', '-I', 'open', 'raw', '0x0a', '0x48'],
            ['timedatectl', 'show', '-p', 'NTPSynchronized', '--value']])

    def test_threshold_and_clock_read_latency(self):
        info = EMPTY.replace('0%', '80%')
        r = audit.evaluate(info, encoded(NOW - 2), NOW, 0, True)
        self.assertEqual(r['issues'], ['sel_near_capacity'])


if __name__ == '__main__':
    unittest.main()
