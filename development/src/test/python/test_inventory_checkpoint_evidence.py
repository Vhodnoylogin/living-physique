"""Generate synthetic Inventory A/B receipts backed by the native LP co-save codec."""

import argparse
import json
import os
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from collect_inventory_attempt import collect
from compare_food_reserve_series import STANDALONE_SAMPLE
from compare_save_checkpoint import compare_checkpoint
from live_modes.projection_oracle import REGIONS
from stock_pacing import exchange
from test_collect_inventory_attempt import InventoryFixture, digest, read, write
from test_food_reserve_reload import save_bytes


SOURCE_RESOURCES = Path(__file__).resolve().parents[2] / "main" / "resources"
TAGS = ("baseline", "fed")
MORPH = "TorsoBellyChub"


def emit_checkpoint_fixture(output, native, *, archive=None, scenario=None, altered_save=None, resource_source=None):
    """Create synthetic custody records, ESS markers and real-codec LP co-saves.

    With an archive and scenario, the original a308 receipt and Inventory input
    producer runs against mocked native replies, as in its own evidence test.
    """
    if (archive is None) != (scenario is None):
        raise ValueError("The synthetic a308 route needs both the archive and the scenario")
    if altered_save not in (None, "marker", "unfed", "independent-baseline"):
        raise ValueError("Unknown synthetic co-save defect")
    output, native = Path(output).resolve(), Path(native).resolve()
    output.mkdir(parents=True)
    resources = output / "checkpoint-resources"
    (resources / "profiles").mkdir(parents=True)
    source_root = Path(resource_source) if resource_source is not None else SOURCE_RESOURCES
    settings_path = source_root / "settings.json"
    settings = read(settings_path)
    if resource_source is None:
        settings["nutrition"]["mode"] = "standalone"
        write(resources / "settings.json", settings)
    else:
        if settings["nutrition"]["mode"] != "standalone":
            raise ValueError("Fixture replay requires staged standalone nutrition settings")
        (resources / "settings.json").write_bytes(settings_path.read_bytes())
    profiles = []
    for source in sorted((source_root / "profiles").glob("*.json")):
        (resources / "profiles" / source.name).write_bytes(source.read_bytes())
        profiles.append(read(source))
    staged = [{"destination": "Data/SKSE/Plugins/LivingPhysique/" + path.relative_to(resources).as_posix(),
               "sha256": digest(path)} for path in sorted(resources.rglob("*.json"))]
    common = {"schema": 1, "profile": "himbo", "config": {"settings": settings, "profiles": profiles}}

    def model(op, day, origin=None, **fields):
        request = {**common, "op": op, "day": day, **fields}
        if origin is not None:
            request["state"] = origin["state"]
        return exchange([str(native)], [request])[0]

    neutral = model("initial", 10.)
    baseline_origin = neutral
    if altered_save == "independent-baseline":
        baseline_origin = model("feed", neutral["day"], neutral, portions=.25, survival=STANDALONE_SAMPLE)
    baseline_saved = model("advance", 10.00013, baseline_origin)
    before_meal = model("advance", 10.00020, neutral)
    fed = model("feed", before_meal["day"], before_meal, portions=1., survival=STANDALONE_SAMPLE)
    fed_before_save = model("advance", 10.00025, fed)
    fed_saved = model("advance", 10.00030, fed_before_save)
    saved = {"baseline": baseline_saved, "fed": fed_saved}
    checkpoints = {"baseline-lp-before-save": baseline_origin,
                   "lp-before-paused-apple": before_meal,
                   "lp-committed-paused-apple": fed,
                   "fed-lp-before-save": fed_before_save}
    for tag, state in saved.items():
        checkpoints[tag + "-lp-restored"] = model("advance", state["day"] + .00001, state)
        checkpoints[tag + "-lp-after-morph"] = model("advance", state["day"] + .00003, state)

    class NativeCheckpointFixture(InventoryFixture):
        co_saves_ready = False

        def seed_saves(self):
            self.state["stagedPlugins"] = staged
            for sequence, (tag, state) in enumerate(saved.items(), start=1):
                ess, skse = self.pairs[tag]
                if tag == "baseline" and altered_save == "independent-baseline":
                    ess.write_bytes(b"TESV_SAVEGAME synthetic independent baseline chronology")
                if tag == "fed" and altered_save == "marker":
                    payload = b"SKSE synthetic marker without LP native records"
                else:
                    if tag == "fed" and altered_save == "unfed":
                        state = model("advance", state["day"], before_meal)
                    payload = save_bytes(state["state"], sequence, STANDALONE_SAMPLE, [])
                skse.write_bytes(payload)
                for extension, path in (("ess", ess), ("skse", skse)):
                    pin = digest(path)
                    self.saves[tag]["save"][extension + "Sha256"] = pin
                    self.transitions[tag]["loadIntent"]["files"][extension]["sha256"] = pin
            self.co_saves_ready = True

        def response(self, step):
            if not self.co_saves_ready:
                self.seed_saves()
            response = super().response(step)
            name = step["name"]
            if name in checkpoints:
                state = checkpoints[name]
                response["cached"].update(day=state["day"], nutritionDay=state["nutrition"]["day"],
                                          reserve=state["nutrition"]["reserve"],
                                          conditions=[state["regions"][key]["condition"] for key in REGIONS])
                if "lastAdmittedMeal" in response:
                    response["lastAdmittedMeal"].update(day=fed["day"], survival=STANDALONE_SAMPLE)
            if name in ("scene-before-inventory", "scene-after-inventory"):
                response["scene"]["daysPassed"] = before_meal["day"] + (-.00001 if "before" in name else .00001)
            for tag in TAGS:
                if name == tag + "-owned-morph-restored":
                    response["morph"]["value"] = checkpoints[tag + "-lp-restored"]["morphs"][MORPH]
                    break
            return response

    if archive is None:
        return NativeCheckpointFixture(output), resources

    import test_inventory_movie_a308_evidence as a308

    created = []

    def create(*args, **kwargs):
        fixture = NativeCheckpointFixture(*args, **kwargs)
        created.append(fixture)
        return fixture

    with patch.object(a308, "InventoryFixture", side_effect=create):
        a308.emit(Path(archive).resolve(), Path(scenario).resolve(), output)
    fixture, = created
    return fixture, resources


@unittest.skipUnless(os.environ.get("LP_INVENTORY_CHECKPOINT_NATIVE") and os.environ.get("LP_INVENTORY_CHECKPOINT_INSPECTOR"),
                     "set the exact native workbench CLI and LP co-save inspector")
class InventoryCheckpointEvidenceTests(unittest.TestCase):
    def setUp(self):
        self.directory = Path(self.enterContext(TemporaryDirectory()))
        self.native = Path(os.environ["LP_INVENTORY_CHECKPOINT_NATIVE"]).resolve()
        self.inspector = Path(os.environ["LP_INVENTORY_CHECKPOINT_INSPECTOR"]).resolve()

    def collect(self, fixture, resources, *, archive=None):
        return collect(fixture.root, fixture.scenario_path, fixture.pairs, executor_archive=archive,
                       inspector=self.inspector, native=self.native, resources=resources)

    def test_native_codecs_replay_neutral_and_fed_checkpoints(self):
        fixture, resources = emit_checkpoint_fixture(self.directory / "run", self.native)
        report = self.collect(fixture, resources)
        replay = report["checkpointReplay"]
        self.assertTrue(replay["pass"])
        baseline, fed = replay["baseline"], replay["fed"]
        self.assertEqual((baseline["appleCount"], fed["appleCount"]), (1, 0))
        self.assertLess(baseline["persisted"]["day"], fed["persisted"]["day"])
        self.assertLess(baseline["committedSequence"], fed["committedSequence"])
        self.assertEqual(baseline["keyedMorph"]["observed"], 0.)
        self.assertGreater(fed["keyedMorph"]["observed"], .001)
        self.assertGreater(replay["meal"]["observedReserve"], replay["meal"]["reserveWithoutFood"])
        self.assertGreater(fed["persisted"]["reserve"], replay["fedReserveWithoutFoodAtSave"])
        self.assertIn(str(self.native), report["inputs"])
        self.assertIn(str(self.inspector), report["inputs"])
        self.assertNotEqual(digest(fixture.pairs["baseline"][1]), digest(fixture.pairs["fed"][1]))
        self.assertNotIn("checkpointReplay", collect(fixture.root, fixture.scenario_path, fixture.pairs))

    def test_marker_or_valid_unfed_co_save_fails_after_rebinding_pair_hashes(self):
        for defect, reason in (("marker", "inspector|co-save"), ("unfed", "saved bytes|reserve|fed")):
            with self.subTest(defect=defect):
                fixture, resources = emit_checkpoint_fixture(self.directory / defect, self.native, altered_save=defect)
                self.assertIn("saves", collect(fixture.root, fixture.scenario_path, fixture.pairs))
                with self.assertRaisesRegex(ValueError, reason):
                    self.collect(fixture, resources)

    def test_refuses_changed_resources_and_a_plausible_false_keyed_morph(self):
        fixture, resources = emit_checkpoint_fixture(self.directory / "run", self.native)
        settings = resources / "settings.json"
        original = settings.read_bytes()
        settings.write_bytes(original + b"\n")
        with self.assertRaisesRegex(ValueError, "Staged LP settings or profiles"):
            self.collect(fixture, resources)
        settings.write_bytes(original)
        key = "fed-owned-morph-restored"
        response = {**fixture.responses[key], "morph": {"value": .2}}
        fixture.replace_response(key, response)
        with self.assertRaisesRegex(ValueError, "Keyed morph"):
            self.collect(fixture, resources)

    def test_refuses_independent_baseline_even_when_each_checkpoint_replays(self):
        fixture, resources = emit_checkpoint_fixture(self.directory / "run", self.native,
                                                     altered_save="independent-baseline")
        custody = collect(fixture.root, fixture.scenario_path, fixture.pairs)
        observed = custody["observations"]
        config = {"settings": read(resources / "settings.json"),
                  "profiles": [read(path) for path in sorted((resources / "profiles").glob("*.json"))]}
        for tag in TAGS:
            case = {suffix: observed[f"{tag}-{suffix}"] for suffix in
                    ("lp-before-save", "lp-restored", "loaded-lifecycle", "lp-after-morph", "owned-morph-restored")}
            decoded = json.loads(subprocess.check_output([str(self.inspector), str(fixture.pairs[tag][1]), "--player-replay"],
                                                         timeout=15))
            replay = {"native": [str(self.native)], "config": config,
                      "applied": fixture.journal[case["owned-morph-restored"]["line"] - 1],
                      "after_morph": case["lp-after-morph"]["response"]}
            self.assertTrue(compare_checkpoint(case["lp-before-save"]["response"], case["lp-restored"]["response"],
                                               decoded, case["loaded-lifecycle"]["response"], replay=replay)["pass"])
        with self.assertRaisesRegex(ValueError, "baseline co-save to pre-meal cache"):
            self.collect(fixture, resources)

    @unittest.skipUnless(os.environ.get("LP_INVENTORY_JOURNAL_ARCHIVE") and os.environ.get("LP_INVENTORY_MOVIE_SCENARIO"),
                         "set the exact a308 portable and frozen Inventory scenario")
    def test_numeric_replay_accepts_the_exact_a308_receipt_producer(self):
        archive = Path(os.environ["LP_INVENTORY_JOURNAL_ARCHIVE"]).resolve()
        scenario = Path(os.environ["LP_INVENTORY_MOVIE_SCENARIO"]).resolve()
        fixture, resources = emit_checkpoint_fixture(self.directory / "run", self.native, archive=archive, scenario=scenario)
        report = self.collect(fixture, resources, archive=archive)
        self.assertIn("checkpointReplay", report)
        self.assertFalse(report["inventoryMovieEvidence"]["continuousPauseProven"])


if __name__ == "__main__":
    if len(sys.argv) > 1 and sys.argv[1] == "--emit":
        parser = argparse.ArgumentParser(description=__doc__)
        parser.add_argument("--emit", type=Path, required=True)
        parser.add_argument("--native", type=Path, required=True)
        parser.add_argument("--archive", type=Path)
        parser.add_argument("--scenario", type=Path)
        parser.add_argument("--resources", type=Path, help="Existing staged standalone settings and profiles to copy exactly")
        args = parser.parse_args()
        emit_checkpoint_fixture(args.emit, args.native, archive=args.archive, scenario=args.scenario,
                                resource_source=args.resources)
    else:
        unittest.main()
