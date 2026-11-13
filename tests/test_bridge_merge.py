"""Offline unit tests for the single-plugin bridge merge / legacy uninstall.

No 3ds Max, no Qt, no 60630, no network, no paid tasks.  ``legacy_bridge``
is loaded in isolation via importlib so the tests never import the plugin
package itself.  Removal is always injected as a fake callable.
"""
import importlib.util
import sys
import tempfile
import types
import unittest
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
HELPER_PATH = ROOT / "src" / "tripo_max_ai" / "legacy_bridge.py"
FREE_PORT = 65530


def load_helper():
    spec = importlib.util.spec_from_file_location("_test_legacy_bridge", str(HELPER_PATH))
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def make_fixture(base):
    scripts = base / "scripts"
    startup = scripts / "startup"
    macros = base / "usermacros"
    data = scripts / "TripoMaxAI_data"
    for folder in (scripts, startup, macros, data):
        folder.mkdir(parents=True, exist_ok=True)
    package = scripts / "Tripo3d_3dsMax_Bridge"
    package.mkdir()
    (package / "__init__.py").write_text("# legacy\n", encoding="utf-8")
    (package / "core").mkdir()
    (package / "core" / "server.py").write_text("PORT = 60630\n", encoding="utf-8")
    (startup / "tripo_bridge_loader.py").write_text(
        "import Tripo3d_3dsMax_Bridge as b; b.register()\n", encoding="utf-8")
    (macros / "Tripo Bridge-OpenBridge.mcr").write_text(
        'macroScript OpenBridge category:"Tripo Bridge"\n', encoding="utf-8")
    return scripts, startup, macros, data, package


class BridgeMergeTests(unittest.TestCase):
    def setUp(self):
        self.helper = load_helper()
        self._tmp = tempfile.TemporaryDirectory(prefix="tripo_bridge_merge_")
        self.base = Path(self._tmp.name)

    def tearDown(self):
        self._tmp.cleanup()
        sys.modules.pop(self.helper.LEGACY_PACKAGE, None)

    def test_inspect_reports_active_legacy_installation(self):
        scripts, startup, macros, _, _ = make_fixture(self.base)
        state = self.helper.inspect(scripts, startup, macros)
        self.assertTrue(state["packagePresent"])
        self.assertTrue(state["loaderActive"])
        self.assertTrue(state["macroActive"])
        self.assertFalse(state["legacyModuleLoaded"])

    def test_deactivate_backs_up_then_stubs_and_is_idempotent(self):
        scripts, startup, macros, data, package = make_fixture(self.base)
        first = self.helper.deactivate(scripts, startup, macros, data,
                                       unregister_runtime=lambda: True,
                                       remove_menu=lambda: True,
                                       port=FREE_PORT)
        self.assertTrue(first["ok"])
        self.assertEqual(first["changed"], ["loader", "macro"])
        self.assertEqual(len(first["backups"]), 2)
        self.assertTrue(first["runtimeUnregistered"])
        self.assertTrue(first["menuRemoved"])
        loader = startup / self.helper.LEGACY_LOADER
        macro = macros / self.helper.LEGACY_MACRO
        self.assertTrue(self.helper.is_stub(loader.read_text(encoding="utf-8")))
        self.assertTrue(self.helper.is_stub(macro.read_text(encoding="utf-8")))
        backups = [p for p in (data / self.helper.LEGACY_BACKUP_DIR).rglob("*") if p.is_file()]
        self.assertTrue(any("register()" in p.read_text(encoding="utf-8") for p in backups))
        self.assertTrue(package.is_dir(), "deactivate must never delete files")

        second = self.helper.deactivate(scripts, startup, macros, data,
                                        unregister_runtime=lambda: True,
                                        remove_menu=lambda: True,
                                        port=FREE_PORT)
        self.assertEqual(second["changed"], [])
        self.assertIn("loader_already_stubbed", second["skipped"])
        self.assertIn("macro_already_stubbed", second["skipped"])

    def test_plan_uninstall_is_read_only(self):
        scripts, startup, macros, data, package = make_fixture(self.base)
        plan = self.helper.plan_uninstall(scripts, startup, macros, data)
        self.assertEqual(plan["packageFileCount"], 2)
        self.assertTrue(plan["loaderPresent"] and plan["macroPresent"])
        self.assertTrue(package.is_dir())
        self.assertIn("legacy_bridge_backup", plan["backupDir"])

    def test_uninstall_removes_only_after_backup(self):
        scripts, startup, macros, data, _ = make_fixture(self.base)
        stamp = "unit"
        backup = data / self.helper.LEGACY_BACKUP_DIR / stamp
        order = []

        def fake_remover(path):
            p = Path(path)
            target = backup / self.helper.LEGACY_PACKAGE if p.is_dir() else backup / p.name
            order.append((p.name, target.exists()))
            return True

        report = self.helper.uninstall(scripts, startup, macros, data,
                                       unregister_runtime=lambda: True,
                                       remove_menu=lambda: True,
                                       remover=fake_remover, stamp=stamp,
                                       port=FREE_PORT)
        self.assertTrue(report["ok"])
        self.assertTrue(report["uninstalled"])
        self.assertEqual(report["removed"], ["loader", "macro", "package"])
        self.assertEqual(len(report["backups"]), 3)
        self.assertTrue(all(backed for _, backed in order))
        self.assertTrue((backup / self.helper.LEGACY_PACKAGE / "__init__.py").is_file())

    def test_uninstall_does_not_remove_package_when_backup_fails(self):
        scripts, startup, macros, data, package = make_fixture(self.base)

        def must_not_remove(path):
            raise AssertionError("remover must not be called for an unbacked-up package")

        with patch.object(self.helper.shutil, "copytree", side_effect=OSError("disk full")):
            report = self.helper.uninstall(scripts, startup, macros, data,
                                           remover=must_not_remove,
                                           stamp="failed", port=FREE_PORT)
        self.assertNotIn("package", report["removed"])
        self.assertTrue(any("backup package" in e for e in report["errors"]))
        self.assertTrue(package.is_dir())

    def test_quiesce_only_touches_an_already_loaded_module(self):
        fake = types.ModuleType(self.helper.LEGACY_PACKAGE)
        calls = []
        fake.unregister = lambda: calls.append(True)
        sys.modules[self.helper.LEGACY_PACKAGE] = fake
        self.assertTrue(self.helper.quiesce_legacy_runtime(port=FREE_PORT))
        self.assertEqual(len(calls), 1)
        sys.modules.pop(self.helper.LEGACY_PACKAGE, None)
        self.assertFalse(self.helper.quiesce_legacy_runtime(port=FREE_PORT))

    def test_source_contract_of_single_plugin(self):
        root = ROOT
        bridge = (root / "src/tripo_max_ai/bridge.py").read_text(encoding="utf-8")
        self.assertNotIn('importlib.import_module("Tripo3d_3dsMax_Bridge")', bridge)
        self.assertIn('importlib.import_module(__package__ + ".upstream_bridge")', bridge)
        bootstrap = (root / "src/tripo_max_ai/bootstrap.py").read_text(encoding="utf-8")
        self.assertIn("upstream_bridge.register(show_panel=False, register_menu=True,", bootstrap)
        self.assertIn("embed_panel=True", bootstrap)
        self.assertIn("def _stop_bridge()", bootstrap)
        install = (root / "install.py").read_text(encoding="utf-8")
        self.assertIn("migration = _retire_standalone_bridge", install)
        self.assertLess(install.find("migration = _retire_standalone_bridge"),
                        install.find("plugin.register(data_root"))
        for rel in ("src/tripo_max_ai/upstream_bridge/install.ms",
                    "src/tripo_max_ai/upstream_bridge/uninstall.ms"):
            body = (root / rel).read_text(encoding="utf-8")
            self.assertIn("intentionally inert", body)
            self.assertNotIn("python.execute", body)
            self.assertNotIn("python.Execute", body)


if __name__ == "__main__":
    unittest.main()
