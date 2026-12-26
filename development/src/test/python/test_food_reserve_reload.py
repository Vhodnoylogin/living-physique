"""Use the candidate's actual LPAS/LPIN reader for synthetic food checkpoints."""

from copy import deepcopy
from hashlib import sha256
import json
import os
from pathlib import Path
import struct
import subprocess
import sys
import tempfile
import unittest

from check_cosave_inspect import plugin, record, wire
from compare_food_reserve_series import FAT, LEAN, STANDALONE_SAMPLE, compare_reloads
from compare_save_checkpoint import digest
from live_modes.projection_oracle import REGIONS, f32
from stock_pacing import exchange
import test_compare_food_reserve_series as food_series


def sample_wire(sample):
    return [sample[name] for name in ("available", "enabled", "hunger", "wellFedThreshold", "modeKnown")]


def save_bytes(state, sequence, sample, pending):
    actor = [0x14, 7, bytes(state).hex(), sample_wire(sample), True, True, 0, sequence, pending, None]
    actors = wire(b"LPDF", 2, json.dumps({"actors": [actor]}, allow_nan=False).encode())
    lp = plugin(b"LPYH", record(b"LPAS", 1, actors), record(b"LPIN", 3, wire(b"LPIN", 3, b"[]")))
    return struct.pack("<4sIIII", b"SKSE", 1, 0x02020006, 0x01064920, 1) + lp


def native_milestones(model, capture, config):
    mode = capture["nutritionMode"]
    observed = capture["meals"][0]["player"]["lastAdmittedMeal"]["survival"]
    fed_sample = STANDALONE_SAMPLE if mode == "standalone" else observed
    lean_sample = STANDALONE_SAMPLE if mode == "standalone" else {**observed, "hunger": f32(.9)}
    common = {"schema": 1, "config": config, "profile": "himbo"}

    def call(**body):
        return exchange(model.native, [{**common, **body}])[0]

    state = call(op="initial", day=10.)
    state = call(op="advance", day=capture["beforePlayer"]["cached"]["day"], state=state["state"], survival=fed_sample)
    for meal in capture["meals"]:
        state = call(op="feed", day=meal["player"]["cached"]["day"], state=state["state"], portions=1., survival=fed_sample)
    fed = call(op="advance", day=capture["fedPlayer"]["cached"]["day"], state=state["state"], survival=fed_sample)
    lean = call(op="advance", day=capture["leanPlayer"]["cached"]["day"], state=fed["state"], survival=lean_sample)
    return call, [(fed, fed_sample), (lean, lean_sample)]


def fixture_owned_reloads(model, directory, capture, config, *, pending=True):
    # Keep the original key spelling identical to the resolved checkpoint path,
    # including Windows TEMP paths whose on-disk casing differs.
    directory = directory.resolve(strict=True)
    call, milestones = native_milestones(model, capture, config)
    mode = capture["nutritionMode"]
    world = capture["waits"][0]["result"]["evidence"]
    game, generation = world["game"], world["worldGeneration"]
    cell = capture["scenes"]["afterInventory"]["cell"]
    capture["collection"] = {"runId": world["runId"], "inputs": {}}
    pins = capture["collection"]["inputs"]
    capture["checkpoints"] = {}
    for index, (endpoint, (state, sample)) in enumerate(zip(("fed", "lean"), milestones, strict=True), 1):
        tag = "food-reserve-" + endpoint
        stem = "synthetic-ESS-marker-" + endpoint
        ess, skse = (directory / (stem + extension) for extension in (".ess", ".skse"))
        ess.write_bytes(b"TESV_SAVEGAME synthetic placeholder only " + stem.encode())
        queued = []
        restored = state
        if pending and mode == "survival" and endpoint == "fed":
            rules = config["settings"]["rules"]
            nutrition = config["settings"]["nutrition"]
            queued = [[0, 10.00045, 0., [[rules[field][region] for region in REGIONS] for field in ("gain", "decay")] +
                       [rules["graceDays"], rules["dailyLimit"]], [2, *[nutrition[field] for field in
                       ("basalPerDay", "reserveDays", "foodPortion", "maxMeal")]], [[0.] * len(REGIONS), 1., 0.], sample_wire(sample)]]
            restored = call(op="advance", day=queued[0][1], state=state["state"], survival=sample)
        skse.write_bytes(save_bytes(state["state"], index * 10, sample, queued))
        hashes = {"ess": digest(ess), "skse": digest(skse)}
        pins.update({str(ess): hashes["ess"], str(skse): hashes["skse"]})
        receipt = {"save": {"completed": True, "ownedByAttempt": True, "stem": stem, "cell": cell,
                            **{field + "Sha256": value for field, value in hashes.items()}}}
        events = [{"topic": "lifecycle", "data": {"event": event}} for event in ("preLoadGame", "postLoadGame")]
        intent = {"saveTag": tag, "game": game, "stem": stem, "requestAttempted": True, "acknowledged": True,
                  "receipt": {"queued": True, "name": stem}, "files": {ext: {"sha256": pin} for ext, pin in hashes.items()}}
        transition = {"completed": True, "saveTag": tag, "beforeGame": game, "afterGame": game, "events": events,
                      "loadIntent": intent, "worldGeneration": generation + index, "destinationCell": cell}
        lifecycle = {"lifecycle": {"worldReady": True, "pidChanged": False, "generationChanged": True,
                                   "oldReferenceTagsInvalidated": True, "worldGeneration": generation + index}}
        player = deepcopy(capture[endpoint + "Player"])
        player["session"] += index
        player["admittedMeals"] = 0
        del player["lastAdmittedMeal"]
        player["cached"].update(incarnation=player["cached"]["incarnation"] + index, day=restored["day"],
                                nutritionDay=restored["nutrition"]["day"], reserve=restored["nutrition"]["reserve"],
                                conditions=[restored["regions"][name]["condition"] for name in REGIONS])
        if endpoint == "fed":
            shapes = {FAT: deepcopy(capture["fedMorph"])}
        else:
            shapes = {FAT: deepcopy(capture["leanMorph"]), LEAN: deepcopy(capture["leanShape"])}
        for morph, row in shapes.items():
            result = row["result"]
            result["incarnation"]["loadGeneration"] += index
            result["providerObservation"]["loadGeneration"] += index
            result["providerObservation"]["refs"][0]["identity"]["loadGeneration"] += index
            result["morph"]["value"] = restored["morphs"][morph]
        scene = {**capture["scenes"]["afterInventory"], "daysPassed": restored["day"]}
        capture["checkpoints"][tag] = {"ess": str(ess), "skse": str(skse), "saveReceipt": receipt,
            "transition": transition, "lifecycle": lifecycle, "restoredPlayer": player,
            "restoredScene": scene, "restoredStorage": shapes}
    return pins, world


@unittest.skipUnless(os.environ.get("LP_FOOD_RESERVE_NATIVE") and os.environ.get("LP_FOOD_RESERVE_INSPECTOR"),
                     "explicit exact native CLI and co-save inspector required")
class NativeFoodReserveReloadTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        food_series.NativeFoodReserveSeriesTests.setUpClass()
        cls.model = food_series.NativeFoodReserveSeriesTests()
        cls.inspector = Path(os.environ["LP_FOOD_RESERVE_INSPECTOR"]).resolve()

    def test_both_native_codecs_restore_separate_checkpoints_and_pending_survival_advance(self):
        for mode in ("standalone", "survival"):
            with self.subTest(mode=mode), tempfile.TemporaryDirectory() as temp:
                capture, config = self.model.fixture(mode)
                pins, world = fixture_owned_reloads(self.model, Path(temp), capture, config)
                report = compare_reloads(capture, self.inspector, self.model.native, config, pins, world)
                fed, lean = (report["checkpoints"]["food-reserve-" + endpoint] for endpoint in ("fed", "lean"))
                self.assertEqual(report["runtimeVersion"], 0x01064920)
                self.assertEqual(fed["savedPassiveCommands"], int(mode == "survival"))
                self.assertGreater(fed["restoredReserve"], .16)
                self.assertLess(lean["restoredReserve"], -.1)
                self.assertGreater(lean["restoredKeyedMorphs"][LEAN], .01)

    def test_aliases_marker_only_pairs_and_new_unmodeled_restore_are_rejected(self):
        with tempfile.TemporaryDirectory() as temp:
            capture, config = self.model.fixture("standalone")
            pins, world = fixture_owned_reloads(self.model, Path(temp), capture, config)
            fed, lean = "food-reserve-fed", "food-reserve-lean"
            alias = deepcopy(capture)
            alias["checkpoints"][lean]["skse"] = alias["checkpoints"][fed]["skse"]
            with self.assertRaisesRegex(ValueError, "two distinct ESS/SKSE pairs"):
                compare_reloads(alias, self.inspector, self.model.native, config, pins, world)
            drift = deepcopy(capture)
            drift["checkpoints"][lean]["restoredPlayer"]["cached"]["reserve"] += .05
            with self.assertRaisesRegex(ValueError, "reserve differs from native bounds"):
                compare_reloads(drift, self.inspector, self.model.native, config, pins, world)
            wrong = deepcopy(capture)
            wrong["checkpoints"][fed]["restoredStorage"][FAT]["result"]["morph"]["value"] = .25
            with self.assertRaisesRegex(ValueError, "differs from the native projection"):
                compare_reloads(wrong, self.inspector, self.model.native, config, pins, world)

            checkpoint = capture["checkpoints"][fed]
            marker = b"SKSE placeholder only"
            Path(checkpoint["skse"]).write_bytes(marker)
            pin = sha256(marker).hexdigest()
            pins[checkpoint["skse"]] = pin
            checkpoint["saveReceipt"]["save"]["skseSha256"] = pin
            checkpoint["transition"]["loadIntent"]["files"]["skse"]["sha256"] = pin
            with self.assertRaisesRegex(ValueError, "inspector rejected"):
                compare_reloads(capture, self.inspector, self.model.native, config, pins, world)

    def test_cli_reports_strict_replay_only_with_inspector_and_unchanged_originals(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            capture, config = self.model.fixture("standalone")
            fixture_owned_reloads(self.model, root, capture, config)
            source = root / "capture.json"
            source.write_text(json.dumps(capture), encoding="utf-8")
            (root / "settings.json").write_text(json.dumps(config["settings"]), encoding="utf-8")
            (root / "profiles").mkdir()
            for profile in config["profiles"]:
                (root / "profiles" / (profile["id"] + ".json")).write_text(json.dumps(profile), encoding="utf-8")
            command = [sys.executable, "-B", str(Path(__file__).with_name("compare_food_reserve_series.py")),
                       "--capture", str(source), "--resources", str(root), "--native", self.model.native[0]]
            for strict in (False, True):
                output = root / ("strict.json" if strict else "numeric.json")
                arguments = ["--output", str(output)] + (["--inspector", str(self.inspector)] if strict else [])
                process = subprocess.run(command + arguments, capture_output=True, text=True, timeout=60)
                self.assertEqual(process.returncode, 0, process.stderr)
                report = json.loads(output.read_bytes())
                self.assertEqual(report["coSaveReplayVerified"], strict)
                self.assertTrue(report["originalRunInputsVerified"])
            stale = Path(capture["checkpoints"]["food-reserve-fed"]["skse"])
            stale.write_bytes(stale.read_bytes() + b"CHANGED")
            output = root / "stale.json"
            process = subprocess.run(command + ["--output", str(output), "--inspector", str(self.inspector)],
                                     capture_output=True, text=True, timeout=60)
            self.assertNotEqual(process.returncode, 0)
            self.assertIn("original differs", process.stderr)
            self.assertFalse(output.exists())


if __name__ == "__main__":
    unittest.main()
