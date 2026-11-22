"""Synthetic save files and optionally exact archived producer bodies; never game."""

import ast
import copy
from hashlib import sha256
import hashlib
import os
from pathlib import Path
import re
import tempfile
from types import SimpleNamespace
import unittest

import swim_save_evidence as saves


GAME = {"pid": 94, "birth": 123456, "path": "C:/synthetic/SkyrimSE.exe"}
CELL = {"editorId": "SyntheticWater", "formId": "0x000032AE"}
PRODUCER_HASHES = {
    "b8e08b13c469a6e3921d2046e88f0ba49c693c3c808107fe29781354db67f764": saves.LEGACY_SAVE_REVISIONS[1],
    "2eede6914925f270d0260396551dd23132fb5244f672d591a32683cb01305c20": saves.CELL_SAVE_REVISION,
}


class SwimSaveEvidenceTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory(prefix="lp-owned-swim-save-")
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name)
        self.ess, self.skse = (self.root/("Autotest_synthetic_swim."+ext) for ext in ("ess", "skse"))
        self.ess.write_bytes(b"TESV_SAVEGAMEsynthetic ESS")
        self.skse.write_bytes(b"SKSEsynthetic co-save")
        self.files = {ext: {"sha256": sha256(path.read_bytes()).hexdigest(), "bytes": path.stat().st_size}
                      for ext, path in (("ess", self.ess), ("skse", self.skse))}
        self.record = {"completed": True, "ownedByAttempt": True, "requestedStem": self.ess.stem,
                       "stem": self.ess.stem, "eventCursor": 11, "files": copy.deepcopy(self.files),
                       "completionBasis": saves.CELL_SAVE_BASIS, "cell": copy.deepcopy(CELL),
                       "sourceGame": copy.deepcopy(GAME), "sourceWorldGeneration": 7}
        self.receipt = {"save": {"completed": True, "ownedByAttempt": True, "stem": self.ess.stem,
                                 "essSha256": self.files["ess"]["sha256"], "skseSha256": self.files["skse"]["sha256"],
                                 "basis": saves.CELL_SAVE_BASIS, "cell": copy.deepcopy(CELL)}}

    def verify(self, revision=saves.CELL_SAVE_REVISION, **kwargs):
        return saves.verify_owned_save(self.record, self.receipt, self.ess, self.skse,
            producer_revision=revision, game=GAME, world_generation=7, destination_cell=kwargs.get("cell", CELL))

    def test_modern_exact_state_receipt_and_files_are_accepted_without_mutation(self):
        before = copy.deepcopy((self.record, self.receipt))
        self.assertEqual(self.verify(), {ext+"Sha256": row["sha256"] for ext, row in self.files.items()})
        self.assertEqual((self.record, self.receipt), before)
        self.assertEqual(self.verify(cell={**CELL, "formId": "0x32ae", "nativeExtra": True}), self.verify())

    def test_legacy_preserves_hash_only_records_without_invented_context(self):
        for key in ("cell", "sourceGame", "sourceWorldGeneration"): self.record.pop(key)
        self.receipt["save"].pop("cell")
        self.record["completionBasis"] = self.receipt["save"]["basis"] = saves.LEGACY_SAVE_BASIS
        for row in self.record["files"].values(): row.pop("bytes")
        for revision in saves.LEGACY_SAVE_REVISIONS:
            with self.subTest(revision=revision): self.assertEqual(len(self.verify(revision)), 2)

    def test_versions_cannot_borrow_another_basis_or_fall_back_to_legacy(self):
        with self.assertRaisesRegex(ValueError, "producer revision"): self.verify("f"*40)
        with self.assertRaisesRegex(ValueError, "original completed"): self.verify(saves.LEGACY_SAVE_REVISIONS[1])
        self.record["completionBasis"] = self.receipt["save"]["basis"] = saves.LEGACY_SAVE_BASIS
        with self.assertRaisesRegex(ValueError, "original completed"): self.verify()

    def test_missing_or_cross_process_and_world_witnesses_are_rejected(self):
        original = copy.deepcopy(self.record)
        for field, value in (("sourceGame", None), ("sourceGame", {**GAME, "pid": 95}),
                             ("sourceGame", {**GAME, "birth": float(GAME["birth"])}),
                             ("sourceWorldGeneration", None), ("sourceWorldGeneration", 8),
                             ("sourceWorldGeneration", True), ("sourceWorldGeneration", 7.0)):
            self.record = copy.deepcopy(original)
            if value is None: self.record.pop(field)
            else: self.record[field] = value
            with self.subTest(field=field, value=value), self.assertRaisesRegex(ValueError, "source process/world"): self.verify()

    def test_state_and_receipt_must_bind_same_named_canonical_cell(self):
        original = copy.deepcopy((self.record, self.receipt))
        for destination in (None, {"editorId": CELL["editorId"]}, {"formId": CELL["formId"]},
                            {**CELL, "editorId": "OtherCell"}, {**CELL, "formId": "0x00000018"},
                            {**CELL, "formId": "0x32ae"}, {**CELL, "extra": True}):
            for target in ("state", "receipt"):
                self.record, self.receipt = copy.deepcopy(original)
                value = self.record if target == "state" else self.receipt["save"]
                if destination is None: value.pop("cell")
                else: value["cell"] = destination
                with self.subTest(target=target, cell=destination), self.assertRaisesRegex(ValueError, "destination cell"): self.verify()

    def test_modern_file_sizes_and_original_receipt_hashes_cannot_be_spliced(self):
        for ext in ("ess", "skse"):
            original = copy.deepcopy(self.record["files"][ext])
            for value in (None, original["bytes"]+1, True, float(original["bytes"])):
                self.record["files"][ext] = copy.deepcopy(original)
                if value is None: self.record["files"][ext].pop("bytes")
                else: self.record["files"][ext]["bytes"] = value
                with self.subTest(ext=ext, size=value), self.assertRaisesRegex(ValueError, "file identities"): self.verify()
            self.record["files"][ext] = copy.deepcopy(original)
            key = ext+"Sha256"; saved = self.receipt["save"][key]
            self.receipt["save"][key] = "f"*64
            with self.subTest(ext=ext), self.assertRaisesRegex(ValueError, "owned receipt"): self.verify()
            self.receipt["save"][key] = saved
            self.record["files"][ext]["sha256"] = "f"*64
            with self.subTest(ext=ext), self.assertRaisesRegex(ValueError, "original completed"): self.verify()
            self.record["files"][ext] = copy.deepcopy(original)

    def test_changed_file_bytes_with_valid_headers_still_fail_original_receipt(self):
        for path in (self.ess, self.skse):
            original = path.read_bytes()
            path.write_bytes(original+b"changed")
            with self.subTest(file=path.suffix), self.assertRaisesRegex(ValueError, "owned receipt"): self.verify()
            path.write_bytes(original)

    def test_original_completion_and_record_identity_remain_required(self):
        original = copy.deepcopy(self.record)
        for field, value in (("completed", False), ("ownedByAttempt", False), ("stem", "another"),
                             ("eventCursor", 0), ("eventCursor", True)):
            self.record = copy.deepcopy(original); self.record[field] = value
            with self.subTest(field=field), self.assertRaisesRegex(ValueError, "original completed"): self.verify()

    def test_changed_headers_and_file_stems_are_refused(self):
        self.skse.write_bytes(b"changed")
        with self.assertRaisesRegex(ValueError, "SKSE co-save header"): self.verify()
        self.skse.write_bytes(b"SKSEsynthetic co-save")
        other = self.root/"other.skse"; other.write_bytes(self.skse.read_bytes())
        with self.assertRaisesRegex(ValueError, "exact owned save pair"):
            saves.verify_owned_save(self.record, self.receipt, self.ess, other,
                producer_revision=saves.CELL_SAVE_REVISION, game=GAME, world_generation=7, destination_cell=CELL)

    @unittest.skipUnless(os.environ.get("LP_AUTOTEST_SAVE_SOURCE"), "explicit exact 17a/4b29 producer source required")
    def test_exact_archived_save_producer_emits_accepted_fields(self):
        source = Path(os.environ["LP_AUTOTEST_SAVE_SOURCE"])/"skyrim_autotest"
        raw = (source/"owned_saves.py").read_bytes()
        revision = PRODUCER_HASHES.get(sha256(raw).hexdigest())
        self.assertIsNotNone(revision, "Explicit producer source is not the exact reviewed 17a or 4b29 file")
        namespace = {"copy": copy, "hashlib": hashlib, "os": os, "Path": Path, "re": re}
        def load(path, names, expected):
            raw = path.read_bytes()
            self.assertEqual(sha256(raw).hexdigest(), expected)
            nodes = [node for node in ast.parse(raw.decode("utf-8")).body
                     if isinstance(node, (ast.FunctionDef, ast.Assign)) and
                     ((isinstance(node, ast.FunctionDef) and node.name in names) or
                      (isinstance(node, ast.Assign) and any(isinstance(target, ast.Name) and target.id in names for target in node.targets)))]
            exec(compile(ast.Module(body=nodes, type_ignores=[]), str(path), "exec"), namespace)
        if revision == saves.CELL_SAVE_REVISION:
            load(source/"actor_domain.py", {"form"}, "7ca03d7ed433ac486451af2fbd1a0c061f4f96c8a224ef0bcb9a921b3bfd301e")
            load(source/"readiness_state.py", {"OFFICIAL_MENU_CONTRACT", "OFFICIAL_BENIGN_MENUS", "world_loaded",
                "menus_block_gameplay", "gameplay_ready"}, "1a7ff5814838fc660d436e6731859f706f9fb9b9c307ba95dab7a6daa20b4083")
        names = {"pair", "saved", "_saved_pair", "lifecycle", "perform", "observe"}
        if revision == saves.CELL_SAVE_REVISION: names |= {"_scene_and_menus", "_ready_cell", "_save_world_changed"}
        load(source/"owned_saves.py", names, sha256(raw).hexdigest())
        ticks = iter((0., 0., 2.));namespace["time"] = SimpleNamespace(monotonic=lambda: next(ticks))
        namespace["directory"] = lambda backend: self.root
        class Events:
            def __init__(self, backend, cursor): self.cursor = cursor
            def read(self):
                if self.cursor: return []
                self.cursor = 1;return [{"seq": 1, "topic": "lifecycle", "data": {"event": "saveGame"}}]
        namespace["Events"] = Events
        state = {"id": "synthetic-owned-run", "game": copy.deepcopy(GAME), "ownedWorldGeneration": 7,
                 "gameplayBootstrap": {"completed": True}}
        backend = SimpleNamespace(s=SimpleNamespace(state=state, capture_probe_cursor=lambda: 0, save=lambda: None), pause=lambda value: None)
        def call(tool, args):
            if tool == "inspect": return {"playerLoaded": True, "cell": {**CELL, "formId": "0x32ae"}}
            if tool == "menu": return {"messageBoxOpen": False, "openMenus": [], "menuStates": []}
            self.assertEqual((tool, args["action"]), ("game", "save"))
            (self.root/(args["name"]+".ess")).write_bytes(b"TESV_SAVEGAMEexact producer synthetic")
            (self.root/(args["name"]+".skse")).write_bytes(b"SKSEexact producer synthetic")
        backend.call = call
        receipt = namespace["perform"](backend, {"action": "save_game", "saveTag": "swim-before", "scope": "owned-disposable-profile"})
        record = state["ownedSaves"]["swim-before"]
        paths = [self.root/(record["stem"]+"."+ext) for ext in ("ess", "skse")]
        result = saves.verify_owned_save(record, receipt, *paths, producer_revision=revision,
            game=GAME, world_generation=7, destination_cell=CELL)
        self.assertEqual(set(result), {"essSha256", "skseSha256"})
        self.assertEqual(set(record["files"]["ess"]), {"sha256", "bytes"})
        if revision == saves.CELL_SAVE_REVISION:
            self.assertEqual(record["cell"], CELL);self.assertEqual(receipt["save"]["cell"], CELL)
            self.assertEqual(record["sourceGame"], GAME);self.assertEqual(record["sourceWorldGeneration"], 7)
            self.assertEqual(record["completionBasis"], saves.CELL_SAVE_BASIS)
        else:
            self.assertNotIn("cell", record);self.assertNotIn("cell", receipt["save"])
            self.assertEqual(record["completionBasis"], saves.LEGACY_SAVE_BASIS)


if __name__ == "__main__": unittest.main()
