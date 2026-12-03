"""Linux offline tests: fake PCI tree only; never access host PCI or real qm."""
import copy
import contextlib
import io
import importlib.util
import json
from pathlib import Path
import re
import shutil
import subprocess
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location("gpu_runtime_pm", ROOT / "gpu_runtime_pm.py")
pm = importlib.util.module_from_spec(spec)
spec.loader.exec_module(pm)


class RuntimePMTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(prefix="fake-pci-pm-")
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        self.devices = self.root / "pci"
        self.devices.mkdir()
        self.policy = pm.load_policy(ROOT / "gpu-runtime-pm.example.json")
        self.paths = {}
        for n in self.policy["nodes"]:
            parent = self.paths[n["parent"]] if n["parent"] else self.root / "tree"
            self.add_node(n["bdf"], parent, n)
        self.writes = []

    def add_node(self, bdf, parent, identity):
        path = parent / bdf
        path.mkdir(parents=True)
        (path / "power").mkdir()
        (path / "power/control").write_text("auto\n")
        for key in ("vendor", "device", "class"):
            (path / key).write_text(identity[key] + "\n")
        (self.devices / bdf).symlink_to(path, target_is_directory=True)
        self.paths[bdf] = path

    def write(self, path, value):
        self.writes.append((path.parent.parent.name, value))
        path.write_text(value + "\n")

    def reconcile(self, action):
        return pm.reconcile(self.policy, action, self.devices, self.write)

    def test_plan_is_read_only_and_check_fails_on_auto(self):
        self.assertEqual(len(self.reconcile("plan")["devices"]), 8)
        with self.assertRaises(pm.Refuse):
            self.reconcile("check")
        self.assertEqual(self.writes, [])

    def test_apply_parent_first_and_idempotent(self):
        self.reconcile("apply")
        self.assertEqual(len(self.writes), 8)
        self.assertEqual(self.writes[0][0], self.policy["root"])
        self.assertEqual(self.reconcile("apply")["changed"], [])
        self.assertEqual(len(self.writes), 8)
        self.reconcile("check")

    def test_restore_allows_pm_child_first(self):
        self.reconcile("apply")
        self.writes.clear()
        self.reconcile("restore")
        self.assertEqual(self.writes[-1], (self.policy["root"], "auto"))

    def test_rebind_reapplies_only_drifted_function(self):
        self.reconcile("apply")
        self.writes.clear()
        bdf = "0000:3d:00.1"
        (self.paths[bdf] / "power/control").write_text("auto\n")
        self.reconcile("apply")
        self.assertEqual(self.writes, [(bdf, "on")])

    def test_identity_change_refuses_before_any_write(self):
        (self.paths["0000:3e:00.1"] / "device").write_text("0xffff\n")
        with self.assertRaises(pm.Refuse):
            self.reconcile("apply")
        self.assertEqual(self.writes, [])

    def test_missing_function_refuses_before_any_write(self):
        (self.devices / "0000:3d:00.1").unlink()
        with self.assertRaises(OSError):
            self.reconcile("apply")
        self.assertEqual(self.writes, [])

    def test_changed_parent_refuses_before_write(self):
        self.policy["nodes"][-1]["parent"] = "0000:3c:08.0"
        with self.assertRaises(pm.Refuse):
            self.reconcile("apply")
        self.assertEqual(self.writes, [])

    def test_foreign_endpoint_refuses_even_when_existing_controls_are_on(self):
        self.reconcile("apply")
        self.writes.clear()
        self.add_node("0000:3f:00.0", self.paths["0000:3b:00.0"],
                      {"vendor": "0x8086", "device": "0x1234", "class": "0x020000"})
        with self.assertRaises(pm.Refuse):
            self.reconcile("apply")
        self.assertEqual(self.writes, [])

    def test_empty_extra_bridge_is_not_modified(self):
        bdf = "0000:3c:18.0"
        self.add_node(bdf, self.paths["0000:3b:00.0"],
                      {"vendor": "0x10b5", "device": "0x8747", "class": "0x060400"})
        self.reconcile("apply")
        self.assertNotIn(bdf, [b for b, _ in self.writes])

    def test_bounded_writer_on_a_regular_fixture_file(self):
        p = self.root / "writer-fixture"
        p.write_text("auto\n")
        pm.bounded_write(p, "on")
        self.assertEqual(p.read_text(), "on\n")

    def test_invalid_policies(self):
        samples = [[], {}, {**self.policy, "root": "../../devices"}]
        for field, value in (("bdf", "../../bad"), ("parent", "0000:ff:00.0"),
                             ("class", "0x010802"), ("device", "0xfffff")):
            p = copy.deepcopy(self.policy)
            p["nodes"][-1][field] = value
            samples.append(p)
        for policy in samples:
            with self.subTest(policy=policy):
                p = self.root / "policy.json"
                p.write_text(json.dumps(policy))
                with self.assertRaises((pm.Refuse, ValueError)):
                    pm.load_policy(p)

    def test_udev_filter_matches_only_policy_nodes(self):
        rule = (ROOT / "90-pve-gpu-runtime-pm.rules").read_text()
        match = re.search(r'KERNEL=="([^"]+)"', rule)
        self.assertEqual(set(match[1].split("|")), {n["bdf"] for n in self.policy["nodes"]})
        self.assertIn('ACTION=="add|bind"', rule)
        self.assertNotIn('ATTR{power/control}', rule)

    def test_other_vm_is_noop_without_reading_real_pci(self):
        with contextlib.redirect_stdout(io.StringIO()) as output:
            rc = pm.main(['apply', '--policy', str(ROOT / 'gpu-runtime-pm.example.json'), '--vmid', '102'])
        self.assertEqual(rc, 0)
        self.assertEqual(json.loads(output.getvalue())['status'], 'not_applicable')

    def test_write_failure_never_automatically_restores_auto(self):
        def fail(path, value):
            if self.writes:
                raise pm.Refuse('test failure')
            self.write(path, value)
        with self.assertRaises(pm.Refuse):
            pm.reconcile(self.policy, 'apply', self.devices, fail)
        self.assertEqual(self.writes, [(self.policy['root'], 'on')])


@unittest.skipUnless(shutil.which("bash"), "Bash required")
class ShellIntegrationTests(unittest.TestCase):
    def test_optional_missing_policy_is_noop_and_missing_helper_is_fatal(self):
        for script in ("qm_gpus.sh", "start_vm101.sh"):
            source = (ROOT / script).read_text()
            func = re.search(r'(?ms)^ensure_gpu_runtime_pm\(\) \{\n.*?^\}', source)[0]
            with tempfile.TemporaryDirectory() as tmp:
                p = Path(tmp) / "policy"
                body = ("set -Eeuo pipefail\n" + func + "\n"
                        + 'die() { echo "$*" >&2; exit 1; }\n'
                        + f'GPU_PM_POLICY="{p}"\nGPU_PM_TOOL=/nonexistent-helper\n'
                        + "ensure_gpu_runtime_pm apply\n")
                self.assertEqual(subprocess.run(["bash", "-s"], input=body, text=True,
                                               capture_output=True).returncode, 0)
                p.touch()
                self.assertNotEqual(subprocess.run(["bash", "-s"], input=body, text=True,
                                                  capture_output=True).returncode, 0)

    def test_readonly_modes_and_prestart_guards_are_present(self):
        start = (ROOT / "start_vm101.sh").read_text()
        gpu = (ROOT / "qm_gpus.sh").read_text()
        self.assertIn('ensure_gpu_runtime_pm plan\n\t\trun_dry_run', start)
        self.assertIn('prepare_selected_gpus_for_vfio\n\tensure_gpu_runtime_pm apply', gpu)
        prod = re.search(r'(?ms)^production_start\(\) \{\n.*?^\}', start)[0]
        self.assertLess(prod.index('ensure_gpu_runtime_pm apply'), prod.index('qm start'))


if __name__ == "__main__":
    unittest.main()
