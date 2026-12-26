"""Exercise PEX metadata sanitation without a compiler or any third-party scripts."""
import importlib.util
from pathlib import Path
import unittest

spec = importlib.util.spec_from_file_location("lp_build", Path(__file__).resolve().parents[3] / "tools/build.py")
build = importlib.util.module_from_spec(spec)
spec.loader.exec_module(build)


def value(text):
    return len(text).to_bytes(2, "big") + text


class PexMetadata(unittest.TestCase):
    header = bytes.fromhex("fa57c0de 0302 0001")
    table = b"\0\2" + value(b"Name") + value(b"")
    payload = bytes(range(256))

    def sample(self, name=b"Builder", debug=True):
        return (self.header + b"12345678" + value(b"Test.psc") + value(name) + value(b"Host") +
                self.table + (b"\1abcdefgh" if debug else b"\0") + self.payload)

    def test_deterministic_both_layouts(self):
        for debug in (True, False):
            cleaned = build.clean_pex(self.sample(debug=debug), "Test")
            self.assertEqual(cleaned, self.header + bytes(8) + value(b"Test.psc") + bytes(4) +
                             self.table + (b"\1" + bytes(8) if debug else b"\0") + self.payload)
            self.assertEqual(build.clean_pex(cleaned, "Test"), cleaned)
            self.assertEqual(build.clean_pex(self.sample(b"Another", debug), "Test"), cleaned)

    def test_refuse_other_versions_and_truncated_metadata(self):
        data = self.sample()
        for end in range(len(data) - len(self.payload)):
            with self.assertRaises(ValueError):
                build.clean_pex(data[:end], "Test")
        for bad in (b"\0" + data[1:], data.replace(b"\1abcdefgh", b"\2abcdefgh"),
                    data.replace(b"Test.psc", b"Fake.psc")):
            with self.assertRaises(ValueError):
                build.clean_pex(bad, "Test")


if __name__ == "__main__":
    unittest.main()
