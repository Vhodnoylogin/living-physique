"""The optional editor owns its own sources, caches and local settings."""
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[3] / "tools"))
import package as runtime_package
sys.path.pop(0)


class GameArchiveInputs(unittest.TestCase):
    def test_editor_files_are_not_runtime_inputs(self):
        with tempfile.TemporaryDirectory() as scratch, patch.object(runtime_package, "ROOT", Path(scratch)):
            root = Path(scratch)
            (root / "development/src/main/cpp").mkdir(parents=True)
            (root / "development/src/main/cpp/Core.cpp").write_bytes(b"native")
            before = runtime_package.source_hashes()
            self.assertIn("development/src/main/cpp/Core.cpp", before)
            editor = root / "development/src/main/morphbench-plugin"
            for name in ("build.local.json", "target/plugin/source.json", "src/main/web/addon.json"):
                path = editor / name
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_bytes(b"{}")
            self.assertEqual(before, runtime_package.source_hashes())


if __name__ == "__main__":
    unittest.main()
