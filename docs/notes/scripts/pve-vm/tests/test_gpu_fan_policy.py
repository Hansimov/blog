"""Offline fan-policy tests: mocked NVML, no real GPUs or services."""
import importlib.util
import json
from pathlib import Path
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location('gpu_fan_policy', ROOT / 'gpu_fan_policy.py')
fan = importlib.util.module_from_spec(spec)
spec.loader.exec_module(fan)


class FakeNvml:
    def __init__(self, count=2, target=100, reported=0, fail=None):
        self.count, self.target, self.reported, self.fail = count, target, reported, fail
        self.writes = []
        self.closed = False

    def init(self):
        pass

    def shutdown(self):
        self.closed = True

    def device(self, bdf):
        if self.fail == 'device':
            raise RuntimeError('Not Found')
        return bdf, self.count

    def set_fan(self, handle, index):
        self.writes.append(index)
        if self.fail == index:
            raise RuntimeError('fan error')

    def read_fan(self, name, handle, index):
        return self.target if name == 'nvmlDeviceGetTargetFanSpeed' else self.reported


class FanTests(unittest.TestCase):
    def test_zero_reported_speed_does_not_override_verified_target(self):
        nv = FakeNvml(reported=0)
        r = fan.device_action('0000:01:00.0', factory=lambda: nv)
        self.assertEqual(r['status'], 'applied')
        self.assertEqual(nv.writes, [0, 1])
        self.assertTrue(nv.closed)

    def test_check_never_sets_fans(self):
        nv = FakeNvml(target=30)
        r = fan.device_action('0000:01:00.0', check=True, factory=lambda: nv)
        self.assertEqual(r['status'], 'error')
        self.assertEqual(nv.writes, [])

    def test_one_fan_failure_does_not_skip_other_fan(self):
        nv = FakeNvml(fail=0)
        r = fan.device_action('0000:01:00.0', factory=lambda: nv)
        self.assertEqual(r['status'], 'error')
        self.assertEqual(nv.writes, [0, 1])

    def test_missing_device_is_reported_and_shutdown_called(self):
        nv = FakeNvml(fail='device')
        r = fan.device_action('0000:01:00.0', factory=lambda: nv)
        self.assertEqual(r['status'], 'error')
        self.assertTrue(nv.closed)

    def test_uncontrollable_device_is_not_claimed_success(self):
        nv = FakeNvml(count=0)
        r = fan.device_action('0000:01:00.0', factory=lambda: nv)
        self.assertEqual(r['status'], 'no_controllable_fans')
        self.assertEqual(nv.writes, [])

    def test_single_gpu_failure_does_not_block_healthy_gpus(self):
        calls = []
        def run(bdf):
            calls.append(bdf)
            return {'bdf': bdf, 'status': 'error' if bdf == 'bad' else 'applied'}
        r = fan.sweep(['first', 'bad', 'last'], {}, run, 10)
        self.assertEqual(calls, ['first', 'bad', 'last'])
        self.assertFalse(r['ok'])

    def test_timeout_backoff_does_not_block_new_card_or_keep_removed_card(self):
        r = fan.sweep(['present', 'new'], {'removed': 300, 'present': 300},
                      lambda b: {'bdf': b, 'status': 'applied'}, 10)
        self.assertEqual(r['devices'][0]['status'], 'cooldown')
        self.assertEqual(r['devices'][1]['status'], 'applied')
        self.assertNotIn('removed', r['cooldown'])
        r = fan.sweep(['present'], {}, lambda b: {'bdf': b, 'status': 'timeout'}, 10)
        self.assertEqual(r['cooldown']['present'], 310)

    def test_empty_inventory_is_not_success(self):
        self.assertFalse(fan.sweep([], {}, lambda b: None, 10)['ok'])

    def test_discovery_changes_without_uuid_configuration(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            first = root / '0000:01:00.0'
            first.mkdir()
            (root / 'not-a-gpu').mkdir()
            self.assertEqual(fan.discover(root), ['0000:01:00.0'])
            first.rmdir()
            (root / '0000:05:00.0').mkdir()
            self.assertEqual(fan.discover(root), ['0000:05:00.0'])

    def test_requires_explicit_all_present_full_speed_policy(self):
        with tempfile.TemporaryDirectory() as tmp:
            p = Path(tmp) / 'config.json'
            for data in ({'gpu_uuids': ['old'], 'fixed_percent': 100},
                         {'selection': 'all-present', 'fixed_percent': 50}, {}):
                p.write_text(json.dumps(data))
                with self.assertRaises(ValueError):
                    fan.policy(p)
            p.write_text('{"selection":"all-present","fixed_percent":100}')
            fan.policy(p)

    def test_unit_does_not_create_a_restart_storm_or_latch_oneshot(self):
        config = (ROOT / 'vgen-gpu-fans-adaptive.conf').read_text()
        self.assertIn('Restart=no', config)
        self.assertIn('RemainAfterExit=no', config)
        self.assertIn('OnUnitInactiveSec=60s', (ROOT / 'vgen-gpu-fans.timer').read_text())


if __name__ == '__main__':
    unittest.main()
