"""Check actual compiled optional MCM inputs without a DLL, package or game."""
from pathlib import Path
import argparse
import importlib.util
import shutil
import struct
import sys
import tempfile
import unittest

sys.dont_write_bytecode = True
ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT / "src/main/python"))
spec = importlib.util.spec_from_file_location("lp_package", ROOT / "src/main/python/package.py")
package = importlib.util.module_from_spec(spec)
spec.loader.exec_module(package)


class ComponentTests(unittest.TestCase):
    def test_actual_authored_outputs(self):
        files = package.mcm_payload(COMPONENT)
        self.assertEqual(set(files), {"LivingPhysiqueMCM.esp", "Scripts/LivingPhysique.pex", "Scripts/LivingPhysiqueMCM.pex"})
        self.assertIn(b"GetNutritionMode", files["Scripts/LivingPhysique.pex"])
        self.assertIn(b"SetNutritionMode", files["Scripts/LivingPhysique.pex"])
        self.assertIn(b"SKI_ConfigBase", files["Scripts/LivingPhysiqueMCM.pex"])

    def test_regular_plugin_and_matching_component_required(self):
        with tempfile.TemporaryDirectory(prefix="lp-mcm-package-test-", dir=SCRATCH) as value:
            directory = Path(value).resolve()
            self.assertTrue(directory.is_relative_to(SCRATCH))
            (directory / "Scripts").mkdir()
            for name in ("LivingPhysique", "LivingPhysiqueMCM"):
                shutil.copyfile(COMPONENT / "Scripts" / (name + ".pex"), directory / "Scripts" / (name + ".pex"))
            original = (COMPONENT / "LivingPhysiqueMCM.esp").read_bytes()
            esp = directory / "LivingPhysiqueMCM.esp"
            for flags in (1, 0x200, 0x400):
                changed = bytearray(original)
                struct.pack_into("<I", changed, 8, flags)
                esp.write_bytes(changed)
                with self.assertRaisesRegex(ValueError, "ordinary ESP"):
                    package.mcm_payload(directory)
            esp.write_bytes(original)
            (directory / "Scripts/LivingPhysique.pex").unlink()
            with self.assertRaises(ValueError):
                package.mcm_payload(directory)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--component", type=Path, required=True)
    parser.add_argument("--scratch", type=Path, required=True)
    args = parser.parse_args()
    COMPONENT = args.component.resolve(strict=True)
    SCRATCH = args.scratch.resolve(strict=True)
    unittest.main(argv=[sys.argv[0]])
