"""Exercise the opt-in HIMBO fat witness with native synthetic saved states."""

from copy import deepcopy
import os
from pathlib import Path
import tempfile
import unittest

from build_checkpoint_steps import PLAYER
from compare_save_checkpoint import digest
from compare_survival_swim import sample
from compare_swimming_capture import compare, verify_exercise_fat_inputs
from live_modes.projection_oracle import f32
from stock_pacing import ROOT, exchange, read
from swim_morph_storage import EXERCISE_FAT_MORPH, storage_request
from test_compare_swim_idle import player, saved


FAT = EXERCISE_FAT_MORPH


def storage(value, at):
    identity = {"sessionId": "SYNTHETIC-swim", "loadGeneration": 2, "runtimeHandle": 123}
    provider = {"ok": True, "sessionId": identity["sessionId"], "loadGeneration": 2,
                "refs": [{"status": "available", "loaded3D": True, "disabled": False, "deleted": False,
                          "identity": {"form": PLAYER["reference"], "loadGeneration": 2, "runtimeHandle": 123}}]}
    return {"at": at, "kind": "tool", "tool": "platform", "args": storage_request(FAT),
            "result": {"actor": {**PLAYER, "loaded3D": True, "sex": "male", "weight": 50.},
                       "incarnation": identity, "providerObservation": provider, "morph": {"value": f32(value)}}}


class FatWitnessOriginalInputTests(unittest.TestCase):
    def test_binds_complete_capture_opportunity_and_original_resource_paths(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            resources = root / "staged"
            (resources / "profiles").mkdir(parents=True)
            settings, profile = (resources / name for name in ("settings.json", "profiles/himbo.json"))
            for file in (settings, profile):
                file.write_bytes(b"synthetic staged bytes")
            pins = {str(path.resolve()): digest(path) for path in (settings, profile)}
            capture = {"before": {"player": {"cached": {"reserve": .5}}}, "after": {"player": {"cached": {"reserve": .49}}},
                       "scenes": {"before": {"daysPassed": 10.}}, "exerciseFatWitness": FAT,
                       "fatMorphStorage": {"before": storage(.5, 10.), "after": storage(.49, 11.)},
                       "swimResourceSha256": {path.relative_to(resources).as_posix(): digest(path) for path in (settings, profile)}}
            original = {"capture": deepcopy(capture), "runId": "synthetic-test", "inputs": pins,
                        "acceptedStepReceipts": {"beforeFat": {"digest": "a"}}, "movementEvidence": {"maximumEligibleSeconds": 330}}
            capture.update(movement={"minimumEligibleSeconds": 0, "maximumEligibleSeconds": 330},
                           collection={"runId": "synthetic-test", "inputs": pins})
            verify_exercise_fat_inputs(capture, original, resources, (settings, profile), pins)
            for field, changed in (("before", {"player": {"cached": {"reserve": .49}}}),
                                   ("scenes", {"before": {"daysPassed": 11.}}),
                                   ("fatMorphStorage", {"before": storage(.5, 10.), "after": storage(.48, 11.)}),
                                   ("movement", {"minimumEligibleSeconds": 0, "maximumEligibleSeconds": 331})):
                with self.subTest(field=field), self.assertRaisesRegex(ValueError, "differs from the collected original"):
                    verify_exercise_fat_inputs({**capture, field: changed}, original, resources, (settings, profile), pins)
            copied = root / "copy"
            (copied / "profiles").mkdir(parents=True)
            files = [copied / path.relative_to(resources) for path in (settings, profile)]
            for replacement, path in zip(files, (settings, profile), strict=True):
                replacement.write_bytes(path.read_bytes())
            other_pins = {str(path.resolve()): digest(path) for path in files}
            with self.assertRaisesRegex(ValueError, "exact staged settings and profile paths"):
                verify_exercise_fat_inputs(capture, original, copied, files, other_pins)


@unittest.skipUnless(os.environ.get("LP_SWIMMING_NATIVE"), "explicit exact native CLI required")
class NativeFatWitnessTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.native = [str(Path(os.environ["LP_SWIMMING_NATIVE"]).resolve())]
        cls.stock = {"settings": read(ROOT / "src/main/resources/settings.json"),
                     "profiles": [read(path) for path in sorted((ROOT / "src/main/resources/profiles").glob("*.json"))]}

    def fixture(self, mode, *, portions=(8,), span=.075, hunger=0.):
        config = deepcopy(self.stock)
        config["settings"]["nutrition"]["mode"] = mode
        common = {"schema": 1, "config": config, "profile": "himbo"}
        threshold = f32(.08)
        held = sample(f32(hunger), threshold)

        def call(**body):
            return exchange(self.native, [{**common, **body}])[0]

        def observed(row, revision):
            raw = player(row, revision)
            if mode == "survival":
                raw.update(nutritionMode=2, officialSurvivalGlobals={"providerLoaded": True, "enabled": 1.,
                           "hunger": hunger * 1000., "maximum": 1000., "stage1": 80.})
                raw["cached"]["nutritionSource"] = 2
            return raw

        def cosave(row, sequence):
            raw = saved(row, sequence)
            if mode == "survival":
                raw["actors"][0]["playerReplay"]["heldSurvival"] = held
            return raw

        day = 10.
        seed = call(op="initial", day=day)
        for meal in portions:
            seed = call(op="feed", day=day, state=seed["state"], portions=meal, survival=sample(f32(.05), threshold))
        start = call(op="advance", day=day + .0005, state=seed["state"], survival=held)
        workout = call(op="activity", activity="swim", units=300., day=day + span - .001, state=start["state"], survival=held)
        after = call(op="advance", day=day + span, state=workout["state"], survival=held)
        last = call(op="advance", day=day + span + .0005, state=after["state"], survival=held)
        dates = {"before": day, "swimStart": day + .001, "swimEnd": day + span - .0005, "after": day + span + .001}
        capture = {"nutritionMode": mode, "before": {"player": observed(seed, 1)}, "after": {"player": observed(last, 3)},
                   "movement": {"minimumEligibleSeconds": 0, "maximumEligibleSeconds": 320},
                   "minimumRequiredAdmittedSeconds": 300, "exerciseFatWitness": FAT,
                   "fatMorphStorage": {"before": storage(start["morphs"][FAT], 1.), "after": storage(after["morphs"][FAT], 2.)},
                   "scenes": {key: {"playerLoaded": True, "cell": {"formId": "0x00012345"},
                                    "position": [0., 0., 0.], "daysPassed": value} for key, value in dates.items()}}
        return capture, cosave(start, 2), cosave(after, 8), self.native, config, "himbo"

    def test_standalone_and_resolved_survival_distinguish_owned_fat_and_activity(self):
        for mode, portions, hunger in (("standalone", (8,), 0.), ("survival", (8, 8, 5), .55)):
            with self.subTest(mode=mode):
                report = compare(*self.fixture(mode, portions=portions, hunger=hunger))["exerciseFatStorageComparison"]
                low, high = report["exerciseReserveCostBounds"]
                self.assertGreater(low, 0)
                self.assertLessEqual(low, high)
                self.assertAlmostEqual(high, 300 * .0008 / 42)
                if mode == "standalone":
                    self.assertAlmostEqual(low, high)
                self.assertTrue(report["exerciseReserveDistinguishedFromPassive"])
                self.assertTrue(report["keyedMorphDistinguishedFromPassive"])
                self.assertLess(report["afterStoredUpperWithDeadband"], report["passiveOnlyTargetBoundsAtFinalClock"][0])
                self.assertLess(report["storedDifference"], 0)

    def test_reports_subthreshold_and_indeterminate_survival_separately(self):
        for span, distinguish in ((.075, True), (.085, False)):
            with self.subTest(span=span):
                inputs = self.fixture("survival", span=span)
                result = compare(*inputs)["exerciseFatStorageComparison"]
                self.assertEqual(result["exerciseReserveDistinguishedFromPassive"], distinguish)
                self.assertFalse(result["keyedMorphDistinguishedFromPassive"])
                if not distinguish:
                    legacy = {key: value for key, value in inputs[0].items() if key not in {"exerciseFatWitness", "fatMorphStorage"}}
                    with self.assertRaisesRegex(ValueError, "did not distinguish"):
                        compare(legacy, *inputs[1:], positive_reserve=True)

    def test_save_can_distinguish_exercise_even_if_final_clock_cannot(self):
        result = compare(*self.fixture("survival", span=.08025))
        survival = result["survivalReserveComparison"]
        self.assertTrue(survival["afterSave"]["expenditureDistinguishedFromPassive"])
        self.assertFalse(survival["afterCache"]["expenditureDistinguishedFromPassive"])
        witness = result["exerciseFatStorageComparison"]
        self.assertTrue(witness["exerciseReserveDistinguishedFromPassive"])
        self.assertFalse(witness["keyedMorphDistinguishedFromPassive"])

    def test_rejects_changed_stock_projection_wrong_actor_and_storage_outside_deadband(self):
        base = self.fixture("standalone")
        for field, value, pattern in (("weight", 51., "different native player"), ("sex", "female", "loaded male player")):
            inputs = deepcopy(base)
            inputs[0]["fatMorphStorage"]["after"]["result"]["actor"][field] = value
            with self.subTest(field=field), self.assertRaisesRegex(ValueError, pattern):
                compare(*inputs)
        changed = deepcopy(base)
        changed[0]["fatMorphStorage"]["after"]["result"]["morph"]["value"] += .01
        with self.assertRaisesRegex(ValueError, "ordinary deadband"):
            compare(*changed)
        changed = deepcopy(base)
        profile, = (row for row in changed[4]["profiles"] if row["id"] == "himbo")
        profile["matrices"]["athletic"]["rows"].append({"output": FAT, "above": {"legs": .01}})
        with self.assertRaisesRegex(ValueError, "unchanged monotone nutrition-only"):
            compare(*changed)


if __name__ == "__main__":
    unittest.main()
