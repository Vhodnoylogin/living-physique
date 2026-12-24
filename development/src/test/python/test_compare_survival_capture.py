from copy import deepcopy
import json
from pathlib import Path
import unittest
from unittest.mock import patch

from build_checkpoint_steps import build as build_save
from build_survival_meal_steps import build
from compare_survival_capture import classify_capture, compare_observed, verify_after_close
from live_modes.projection_oracle import REGIONS, f32
from test_compare_live_meal import APPLE, observations


def case(prepared=145, admitted=100, later=70):
    before, after = observations()
    for payload, hunger in ((before, prepared), (after, later)):
        payload["officialSurvivalGlobals"] = {"providerLoaded": True, "enabled": 1, "maximum": 1000,
                                              "stage1": 80, "hunger": hunger}
    after["lastAdmittedMeal"]["survival"].update(hunger=f32(admitted / 1000), wellFedThreshold=f32(.08))
    consume = {"gameplay": {"completed": True}, "inventory": {"consumed": True, "itemFormId": APPLE,
              "open": True, "paused": True, "beforeCount": 1, "afterCount": 0}}
    return before, after, consume


def observed_case(reserve):
    before, after, consume = case()
    before["cached"]["nutritionSource"] = 2
    after["cached"].update(day=10.02, nutritionDay=10.02, nutritionSource=2, reserve=reserve)
    after["cached"]["conditions"][0] -= .001
    after["lastAdmittedMeal"]["day"] = 10.02
    scene = {"playerLoaded": True, "cell": {"formId": "0x00032AE7"}, "position": [1, 2, 3]}
    scenes = ({**scene, "daysPassed": 10.01}, {**scene, "daysPassed": 10.03})
    return before, after, classify_capture(before, after, consume, APPLE, "hungry"), scenes


class SurvivalCaptureTests(unittest.TestCase):
    def test_later_hunger_relief_does_not_change_the_admitted_band(self):
        report = classify_capture(*case(), APPLE, "hungry")
        self.assertTrue(report["coversDeclaredBand"])
        self.assertEqual(report["admittedBand"], "hungry")
        self.assertEqual(report["laterOfficial"]["band"], "well-fed")

    def test_crossing_before_admission_is_not_hungry_acceptance(self):
        report = classify_capture(*case(admitted=75), APPLE, "hungry")
        self.assertFalse(report["coversDeclaredBand"])
        self.assertEqual(report["classification"], "transition-before-admission")
        self.assertEqual(report["admittedBand"], "well-fed")

    def test_hunger_crossing_reports_exact_matches_to_bracketing_reads(self):
        for admitted, after, expected in ((90, 72, (True, False)), (72, 72, (False, True)),
                                          (85, 72, (False, False)), (90, 90, (True, True))):
            with self.subTest(admitted=admitted, after=after):
                report = classify_capture(*case(90, admitted, after), APPLE, "hungry")
                self.assertEqual(report["admittedHungerMatches"],
                                 dict(zip(("beforeConsumption", "afterConsumption"), expected, strict=True)))

    def test_prepared_well_fed_and_unusable_fixtures(self):
        self.assertTrue(classify_capture(*case(60, 58, 50), APPLE, "well-fed")["coversDeclaredBand"])
        with self.assertRaisesRegex(ValueError, "measurable Survival band"):
            classify_capture(*case(81, 81, 80), APPLE, "hungry")
        with self.assertRaisesRegex(ValueError, "declared"):
            classify_capture(*case(145, 70, 60), APPLE, "well-fed")

    def test_count_denominator_and_frozen_threshold_are_separate_gates(self):
        before, after, consume = case()
        for variant, message in (("quantity", "one-item"), ("stage", "calibration changed"),
                                 ("frozen", "comparable frozen"), ("typed", "binary32 game global")):
            a, b, action = deepcopy((before, after, consume))
            if variant == "quantity":
                action["inventory"]["afterCount"] = False
            elif variant == "stage":
                b["officialSurvivalGlobals"]["stage1"] += 1
            elif variant == "frozen":
                b["lastAdmittedMeal"]["survival"]["wellFedThreshold"] = f32(.081)
            else:
                a["officialSurvivalGlobals"]["stage1"] = 80.0000000001
            with self.subTest(variant=variant), self.assertRaisesRegex(ValueError, message):
                classify_capture(a, b, action, APPLE, "hungry")

    def test_semantic_variant_keeps_navigation_before_read_and_one_physical_consume(self):
        path = Path(__file__).resolve().parents[3] / "src/test/fixtures/live-acceptance/paused-standalone-apple.steps.json"
        standalone = json.loads(path.read_bytes())
        skyui = build(standalone, 32)
        self.assertEqual(skyui[1]["parameters"]["request"]["action"], "inventory-navigate-skyui")
        self.assertEqual(skyui[1]["parameters"]["request"]["categoryFlag"], 32)
        self.assertEqual(skyui[2]["operation"], "player.read")
        self.assertTrue(all(type(rule) is dict and "field" in rule
                            for step in skyui for rule in step.get("assert", [])))
        consumes = [step for step in skyui if step["name"] == "consume-exact-selected-apple"]
        self.assertEqual(len(consumes), 1)
        self.assertIs(consumes[0]["parameters"]["request"]["skyUi"], True)
        self.assertNotIn("skyUi", standalone[2]["parameters"]["request"])
        with self.assertRaisesRegex(ValueError, "unsigned 32-bit"):
            build(standalone, 2**32)

    def test_optional_fixture_preparation_is_distinct_from_the_only_consume(self):
        path = Path(__file__).resolve().parents[3] / "src/test/fixtures/live-acceptance/paused-standalone-apple.steps.json"
        paused = json.loads(path.read_bytes())
        for steps in (build(paused, 32, prepare=True), build_save(paused, 10, .02, .003, 32, prepare=True)):
            self.assertEqual([entry["operation"] for entry in steps[:3]], ["world.read", "object.perform", "menu.read"])
            request = steps[1]["parameters"]["request"]
            self.assertEqual(request, {"action": "set_fixture_inventory_quantity", "item": {
                "plugin": "Skyrim.esm", "localId": "064B2E"}, "owner": "player", "quantityItems": 1})
            self.assertTrue(steps[1]["observe"])
            self.assertIn({"field": "menu.item.count", "equals": 1}, steps[2]["assert"])
            self.assertEqual(sum(step["name"] == "consume-exact-selected-apple" for step in steps), 1)

    def test_observed_clock_brackets_inventory_and_the_keyed_restore(self):
        path = Path(__file__).resolve().parents[3] / "src/test/fixtures/live-acceptance/paused-standalone-apple.steps.json"
        paused = json.loads(path.read_bytes())
        steps = build_save(paused, None, None, None, 32, prepare=True)
        names = [entry["name"] for entry in steps]
        self.assertLess(names.index("scene-before-inventory"), names.index("inventory-open"))
        self.assertLess(names.index("inventory-close"), names.index("scene-after-inventory"))
        for tag in ("baseline", "fed"):
            self.assertLess(names.index(f"{tag}-lp-restored"), names.index(f"{tag}-owned-morph-restored"))
            self.assertLess(names.index(f"{tag}-owned-morph-restored"), names.index(f"{tag}-lp-after-morph"))
        checks = steps[names.index("fed-lp-before-save")]["assert"]
        self.assertIn({"field": "lp.cached.day", "exists": True}, checks)
        self.assertIn({"field": "lp.cached.reserve", "exists": True}, checks)

    def test_after_close_retains_same_lp_outcome_while_bethesda_may_settle(self):
        _, after, _ = case()
        closed = deepcopy(after)
        closed.update(worldPaused=False, inventoryOpen=False)
        closed["officialSurvivalGlobals"]["hunger"] -= 10
        self.assertEqual(verify_after_close(after, closed)["raw"]["hunger"], 60)
        closed["admittedMeals"] += 1
        with self.assertRaisesRegex(ValueError, "additional meal"):
            verify_after_close(after, closed)

    def test_observed_clock_allows_later_passive_loss_and_pending_advance(self):
        _, after, _, _ = observed_case(-.001)
        closed = deepcopy(after)
        closed.update(worldPaused=False, inventoryOpen=False)
        closed["cached"].update(day=10.03, nutritionDay=10.03, reserve=-.002, pendingCommands=1)
        self.assertEqual(verify_after_close(after, closed, observed_clock=True)["band"], "well-fed")
        closed["cached"]["reserve"] = 0
        with self.assertRaisesRegex(ValueError, "clock/body"):
            verify_after_close(after, closed, observed_clock=True)

    def test_observed_clock_gate_distinguishes_credit_when_the_native_bounds_allow_it(self):
        def state(reserve):
            return {"state": [0], "nutrition": {"reserve": reserve}}

        for observed, fed_minimum, distinguished in ((-.001, .022, True), (0, -.001, False), (.01, .022, None)):
            before, after, evidence, scenes = observed_case(observed)
            calls = [[{"nutrition": {"mode": "survival", "foodPortion": 1}}, {"state": [0]}],
                     [state(-.002), state(0)], [state(fed_minimum), state(.024)]]
            with self.subTest(observed=observed), patch("compare_survival_capture.exchange", side_effect=calls) as exchange, \
                    patch("compare_survival_capture.projection_state", return_value=[0]):
                if distinguished is None:
                    with self.assertRaisesRegex(ValueError, "outside the native bounds"):
                        compare_observed(before, after, evidence, APPLE, scenes, ["native"], {}, "himbo")
                    continue
                result = compare_observed(before, after, evidence, APPLE, scenes, ["native"], {}, "himbo")
                self.assertIs(result["gateDistinguished"], distinguished)
                self.assertIs(result["frozenVsLatestDistinguishable"], distinguished)
                self.assertEqual([request["survival"]["hunger"] for request in exchange.call_args_list[1].args[1]], [1., 0.])
                self.assertTrue(all(request["day"] == after["cached"]["day"] for request in exchange.call_args.args[1]))

    def test_observed_clock_refuses_wrong_source_clock_and_training(self):
        for error in ("nutrition source", "clock bracket", "calendar or muscle"):
            before, after, evidence, scenes = observed_case(0)
            if error == "nutrition source":
                after["cached"]["nutritionSource"] = 3
            elif error == "clock bracket":
                scenes[0]["daysPassed"] = 10.025
            else:
                after["cached"]["conditions"] = [.3] * len(REGIONS)
            with self.subTest(error=error), self.assertRaisesRegex(ValueError, error):
                compare_observed(before, after, evidence, APPLE, scenes, ["native"], {}, "himbo")


if __name__ == "__main__":
    unittest.main()
