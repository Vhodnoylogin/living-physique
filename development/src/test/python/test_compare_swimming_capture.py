from copy import deepcopy
import os
from pathlib import Path
import struct
import unittest
from unittest.mock import patch

from compare_swimming_capture import continuous_scene_days, positive_reserve_comparison, swim_seconds
from live_modes.projection_oracle import REGIONS
from stock_pacing import ROOT, exchange, read
from swim_morph_storage import WITNESSES, storage_request
from build_checkpoint_steps import PLAYER


class SwimmingCaptureTests(unittest.TestCase):
    settings = read(ROOT / "src/main/resources/settings.json")

    def test_all_six_loads_must_agree_on_uncapped_duration(self):
        swim = self.settings["activities"]["swim"]
        loads = [{"dailyLoad": 30 * swim["scale"] * swim["regions"][name]} for name in REGIONS]
        self.assertAlmostEqual(swim_seconds(loads, swim, 1), 30)
        mixed = deepcopy(loads)
        mixed[-1]["dailyLoad"] += .003
        with self.assertRaisesRegex(ValueError, "do not share one"):
            swim_seconds(mixed, swim, 1)
        loads[0]["dailyLoad"] = 1.
        with self.assertRaisesRegex(ValueError, "below their daily cap"):
            swim_seconds(loads, swim, 1)

    def test_motion_scenes_allow_displacement_but_require_one_day_and_cell(self):
        scenes = {key: {"playerLoaded": True, "cell": {"formId": "0x00012345"},
                        "position": [index * 100, 0, 0], "daysPassed": 10 + index / 100}
                  for index, key in enumerate(("before", "swimStart", "swimEnd", "after"))}
        self.assertEqual(continuous_scene_days(scenes), [10, 10.01, 10.02, 10.03])
        scenes["after"]["daysPassed"] = 11
        with self.assertRaisesRegex(ValueError, "one observed calendar day"):
            continuous_scene_days(scenes)
        scenes["after"]["cell"]["formId"] = "0x00012346"
        with self.assertRaisesRegex(ValueError, "one cell"):
            continuous_scene_days(scenes)


class PositiveReserveProjectionTests(unittest.TestCase):
    """Synthetic counterfactual responses; never applied storage or game evidence."""
    def setUp(self):
        self.reserves = {"beforeCache": .55, "beforeSave": .54, "afterPassivePrefix": .53,
                         "passiveOnly": .5, "afterSave": .49, "afterCache": .48}
        self.conditions = [.1] * 6
        self.seed = bytearray(192)
        self.seed[:12] = b"LPST" + struct.pack("<II", 2, 176)

    def project(self, *, target=.401):
        def responses(native, requests):
            self.assertEqual([struct.unpack_from("<d", bytes(r["state"]), 172)[0] for r in requests], [.49, .5])
            self.assertTrue(all(r["op"] == "evaluate" for r in requests))
            return [{"nutrition": {"reserve": reserve}, "regions": {r: {"condition": .1} for r in REGIONS},
                     "morphs": {"FatProbe": fat, "UnchangedMuscle": .2}}
                    for reserve, fat in ((.49, .4), (.5, target))]
        with patch("compare_swimming_capture.exchange", side_effect=responses) as native:
            result = positive_reserve_comparison(self.reserves, self.conditions, list(self.seed), ["fake-native"],
                                                 {"schema": 1}, .002, .01)
        self.assertEqual(native.call_count, 1)
        self.assertEqual(self.seed[172:180], bytes(8))
        return result

    def test_isolates_reserve_without_replacing_final_muscles_and_reports_subthreshold_delta(self):
        result = self.project()
        self.assertAlmostEqual(result["measuredExerciseReserveCost"], .01)
        self.assertEqual(result["sameObservedConditions"], dict.fromkeys(REGIONS, .1))
        self.assertAlmostEqual(result["projectedMorphDifferences"]["FatProbe"]["difference"], -.001)
        self.assertFalse(result["projectedMorphDifferences"]["FatProbe"]["atOrAboveMorphEpsilon"])
        self.assertEqual(result["morphsAtOrAboveEpsilon"], [])
        self.assertEqual(result["unchangedMorphCount"], 1)

    def test_threshold_is_reported_rather_than_a_required_success(self):
        result = self.project(target=.404)
        self.assertEqual(result["morphsAtOrAboveEpsilon"], ["FatProbe"])
        self.assertAlmostEqual(result["maximumAbsoluteMorphDifference"], .004)

    def test_every_reserve_checkpoint_must_be_positive_and_unsaturated(self):
        for name in self.reserves:
            for value in (0., 1., -.01, float("nan")):
                reserves = {**self.reserves, name: value}
                with self.subTest(name=name, value=value), self.assertRaisesRegex(ValueError, "positive, unsaturated"):
                    positive_reserve_comparison(reserves, self.conditions, list(self.seed), ["not-called"], {}, .002, .01)

    def test_nonpositive_or_inconsistent_expenditure_is_rejected(self):
        for expected in (0., .02):
            with self.subTest(expected=expected), self.assertRaisesRegex(ValueError, "native exercise cost"):
                positive_reserve_comparison(self.reserves, self.conditions, list(self.seed), ["not-called"], {}, .002, expected)

    @unittest.skipUnless(os.environ.get("LP_SWIMMING_NATIVE"), "explicit native CLI required for projection smoke")
    def test_real_native_positive_reserve_swim_and_default_output_compatibility(self):
        from compare_swimming_capture import compare
        from test_compare_live_meal import observations

        native = [str(Path(os.environ["LP_SWIMMING_NATIVE"]).resolve())]
        config = {"settings": deepcopy(SwimmingCaptureTests.settings), "profiles": [read(p) for p in
                  sorted((ROOT / "src/main/resources/profiles").glob("*.json"))]}
        config["settings"]["nutrition"]["mode"] = "standalone"
        common = {"schema": 1, "config": config, "profile": "himbo"}
        def call(**request):
            return exchange(native, [{**common, **request}])[0]
        initial = call(op="initial", day=10.)
        origin = call(op="feed", state=initial["state"], day=10., portions=8)
        origin = call(op="feed", state=origin["state"], day=10., portions=8)
        trained = call(op="activity", activity="swim", units=120., state=origin["state"], day=10.001)
        end = call(op="advance", state=trained["state"], day=10.002)
        latest = call(op="advance", state=end["state"], day=10.003)
        def player(result, revision):
            value, _ = observations()
            value.update(worldPaused=False, inventoryOpen=False, nutritionMode=1, admittedMeals=0)
            value["cached"].update(nutritionSource=1, revision=revision, pendingCommands=0, day=result["day"],
                nutritionDay=result["nutrition"]["day"], reserve=result["nutrition"]["reserve"],
                conditions=[result["regions"][r]["condition"] for r in REGIONS])
            return value
        def saved(result, sequence):
            return {"contract": "living_physique.cosave_inspection", "schemaVersion": 1, "runtimeVersion": 1,
                "actorFormat": "LPDF", "actorCodecVersion": 2, "inboxVersion": 3, "pendingReceipts": 0,
                "clockOffset": 0, "actors": [{"id": 20, "baseId": 7, "active": True, "admissionActive": True,
                    "pendingCommands": 0, "committedSequence": sequence, "day": result["day"],
                    "nutritionDay": result["nutrition"]["day"], "reserve": result["nutrition"]["reserve"],
                    "regions": [result["regions"][r] for r in REGIONS], "playerReplay": {"state": result["state"]}}]}
        capture = {"before": {"player": player(origin, 1)}, "after": {"player": player(latest, 2)},
            "movement": {"minimumEligibleSeconds": 0, "maximumEligibleSeconds": 123},
            "scenes": {key: {"playerLoaded": True, "cell": {"formId": "0x00012345"}, "position": [0., 0., 0.], "daysPassed": day}
                       for key, day in (("before", 10.), ("swimStart", 10.0005), ("swimEnd", 10.0015), ("after", 10.003))}}
        args = (capture, saved(origin, 2), saved(end, 4), native, config, "himbo")
        legacy = compare(*args)
        stronger = compare(*args, positive_reserve=True)
        extra = stronger.pop("positiveReserveComparison")
        self.assertEqual(stronger, legacy)
        self.assertNotIn("positiveReserveComparison", legacy)
        self.assertAlmostEqual(extra["measuredExerciseReserveCost"], 120 * .0008 / 42)
        self.assertTrue(extra["projectedMorphDifferences"])
        self.assertTrue(all(value > 0 for value in extra["reserves"].values()))
        self.assertEqual(compare({**capture, "minimumRequiredAdmittedSeconds": 108}, *args[1:])["minimumRequiredAdmittedSeconds"], 108)
        with self.assertRaisesRegex(ValueError, "admitted-time coverage floor"):
            compare({**capture, "minimumRequiredAdmittedSeconds": 121}, *args[1:])
        storage = {name: {"kind": "tool", "tool": "platform", "args": storage_request(name),
                          "result": {"actor": {**PLAYER, "loaded3D": True},
                                     "morph": {"value": latest["morphs"][name] - .001}}} for name in WITNESSES}
        report = compare({**capture, "appliedMorphStorage": storage}, *args[1:])
        self.assertEqual(set(report["observedRaceMenuStorage"]), set(WITNESSES))
        storage["ArmsFore"]["result"]["morph"]["value"] = .010
        with self.assertRaisesRegex(ValueError, "application deadband"):
            compare({**capture, "appliedMorphStorage": storage}, *args[1:])


if __name__ == "__main__":
    unittest.main()
