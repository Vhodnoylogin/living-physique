"""Exercise the exact generic save/load verifier on its retained modeled SE archive."""

from hashlib import sha256
import json
import os
from pathlib import Path
import shutil
from tempfile import TemporaryDirectory
import unittest
from zipfile import ZipFile

from inventory_load_archive_evidence import verify_loads
from inventory_movie_evidence import PHOTO_ARCHIVE_SHA, PHOTO_PLAN_ARCHIVE_SHA


@unittest.skipUnless(os.environ.get("LP_OWNED_LOAD_PORTABLE") and os.environ.get("LP_OWNED_LOAD_FIXTURE"),
                     "set the exact dd1d482 portable and retained modeled SE archive")
class InventoryLoadArchiveTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        fixture = Path(os.environ["LP_OWNED_LOAD_FIXTURE"]).resolve(strict=True)
        cls.executor = Path(os.environ["LP_OWNED_LOAD_PORTABLE"]).resolve(strict=True)
        temporary = TemporaryDirectory(prefix="lp-reviewed-load-test-")
        cls.addClassCleanup(temporary.cleanup)
        cls.archive_dir = Path(temporary.name) / "modeled"
        shutil.copytree(fixture, cls.archive_dir)
        cls.state = json.loads((cls.archive_dir / "state.json").read_bytes())
        # The Autotest unit fixture retains a subset of sources. Complete the
        # mocked snapshot using the same package that produced its journal.
        with ZipFile(cls.executor) as portable:
            for member in portable.namelist():
                path = Path(member)
                if path.parent.as_posix() != "skyrim_autotest" or path.suffix not in (".py", ".h", ".json"):
                    continue
                content = portable.read(member)
                expected = sha256(content).hexdigest()
                target = cls.archive_dir / "executor-source" / path.name
                if path.name in cls.state["executorHashes"]:
                    if cls.state["executorHashes"][path.name] != expected or target.read_bytes() != content:
                        raise ValueError("The modeled Autotest fixture was produced with a different executable")
                else:
                    target.write_bytes(content)
                    cls.state["executorHashes"][path.name] = expected
        (cls.archive_dir / "state.json").write_text(json.dumps(cls.state), encoding="utf-8")
        cls.pairs = {tag: tuple(cls.archive_dir / "test-profile" / "saves" / (record["stem"] + suffix)
                                for suffix in (".ess", ".skse")) for tag, record in cls.state["ownedSaves"].items()}

    def collect(self, pairs):
        return verify_loads(self.archive_dir, self.state, self.executor, Path.read_bytes, pairs)

    def test_binds_two_loads_to_the_original_ordered_worlds_and_packages(self):
        proofs = list(self.collect(self.pairs).values())
        self.assertEqual([proof["load"]["beforeWorld"]["worldGeneration"] for proof in proofs], [1, 2])
        self.assertEqual([proof["load"]["worldGeneration"] for proof in proofs], [2, 3])
        self.assertEqual([proof["save"]["sourceWorld"]["worldGeneration"] for proof in proofs], [1, 1])

    def test_rejects_a_swapped_pair_even_when_both_archived_loads_were_valid(self):
        tags = list(self.pairs)
        foreign = {tags[0]: self.pairs[tags[1]], tags[1]: self.pairs[tags[1]]}
        with self.assertRaisesRegex(ValueError, "different archived ESS than LP replay"):
            self.collect(foreign)

    def test_photo_archive_binds_each_guarded_read_to_its_original_load(self):
        if sha256(self.executor.read_bytes()).hexdigest() not in (PHOTO_ARCHIVE_SHA, PHOTO_PLAN_ARCHIVE_SHA):
            self.skipTest("requires the exact 1939278 or 19ceb41 portable and its modeled SE archive")
        first, second = self.pairs
        selected = {first: "inspect generation 2", second: "inspect generation 3"}
        proofs = verify_loads(self.archive_dir, self.state, self.executor, Path.read_bytes, self.pairs,
                              readback_steps=selected)
        self.assertEqual([proof["readback"]["worldGeneration"] for proof in proofs.values()], [2, 3])
        with self.assertRaisesRegex(ValueError, "load archive is unverified"):
            verify_loads(self.archive_dir, self.state, self.executor, Path.read_bytes, self.pairs,
                         readback_steps={**selected, first: selected[second]})
