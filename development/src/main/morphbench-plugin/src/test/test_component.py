"""Run with Python unittest. No SDK, native library, game, or web server is needed."""
import importlib.util
import json
from pathlib import Path
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import patch

EDITOR = Path(__file__).resolve().parents[2]
SPEC = importlib.util.spec_from_file_location("editor_build", EDITOR / "src/main/python/build.py")
build = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(build)


class IntegratedEditor(unittest.TestCase):
    def test_native_files_belong_to_this_tree(self):
        source = build.native_root(None)
        self.assertEqual(source / "src/main/morphbench-plugin", EDITOR)
        self.assertEqual(build.native_root(str(source)), source)
        self.assertEqual(build.native_root(str(source.parent)), source)
        lock = json.loads(build.LOCK.read_bytes())
        self.assertEqual(set(lock["files"]), set(build.SHARED_FILES))
        for name, expected in lock["files"].items():
            self.assertEqual(build.sha(source / name), expected, name)

    def test_reject_foreign_source_in_either_setting(self):
        here = str(build.PRODUCT)
        other = str(EDITOR)
        for paths in [(here, other), (other, here), (None, other)]:
            with self.subTest(paths=paths), self.assertRaises(ValueError):
                build.native_root(*paths)

    def test_output_stays_out_of_product_sources_and_game(self):
        self.assertEqual(build.output_path("target/plugin"), EDITOR / "target/plugin")
        for directory in [EDITOR, build.PRODUCT, build.PRODUCT.parent, build.PRODUCT / "src",
                          EDITOR / "target", EDITOR / "target/mods/output"]:
            with self.subTest(path=directory), self.assertRaises(ValueError):
                build.output_path(str(directory))

    def test_unrelated_revision_is_not_a_new_native_dependency(self):
        envelope = json.loads(build.LOCK.read_bytes())
        with patch.object(build, "source_identity", return_value=dict(envelope, revision="1" * 40)):
            self.assertEqual(build.verify_source(None, None, None, False), envelope)
        for name in ("projectionSha256", "projectionCmakeSha256", "files", "jsonHeaders"):
            changed = dict(envelope)
            changed[name] = None
            with self.subTest(name=name), patch.object(build, "source_identity", return_value=changed):
                with self.assertRaises(ValueError):
                    build.verify_source(None, None, None, False)

    def test_helper_drift_prevents_execution(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            header = root / "nlohmann/json.hpp"
            header.parent.mkdir()
            header.touch()
            lock = json.loads(build.LOCK.read_bytes())
            lock["files"]["src/main/python/projection.py"] = "0" * 64
            bad_lock = root / "drift.json"
            bad_lock.write_text(json.dumps(lock), encoding="utf-8")
            settings = root / "settings.json"
            settings.write_text("{}", encoding="ascii")
            args = SimpleNamespace(config=str(settings), native_source=None, emscripten=__file__,
                                   json_include=str(root), output_dir=str(root / "plugin"),
                                   pin_source=False, offline=True, projection_dir=None)
            with patch.object(build, "LOCK", bad_lock), patch.object(build.subprocess, "check_output") as call:
                with self.assertRaisesRegex(ValueError, "projection.py"):
                    build.build(args)
                call.assert_not_called()
            self.assertFalse((root / "plugin").exists())


if __name__ == "__main__":
    unittest.main()
