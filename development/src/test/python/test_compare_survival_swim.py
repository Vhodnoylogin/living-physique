"""Exercise the Survival swim comparison with native C++ and controlled samples."""

from copy import deepcopy
import os
from pathlib import Path
import unittest

from build_swim_series_steps import EXTENDED_MINIMUM_ADMITTED_SECONDS, EXTENDED_MINIMUM_MORPH, build
from compare_survival_swim import sample
from compare_swimming_capture import compare
from live_modes.projection_oracle import f32
from stock_pacing import ROOT, exchange, read
from test_compare_swim_idle import player, saved


class SurvivalSwimScopeTests(unittest.TestCase):
    def test_only_survival_scenario_reads_and_asserts_official_globals(self):
        fixture = {"saveStem": "STATIC_WATER", "essSha256": "1" * 64, "skseSha256": "2" * 64}
        baseline = build("StaticWater", fixture)
        survival = build("StaticWater", fixture, "survival")
        self.assertEqual(survival["nutritionMode"], "survival")
        self.assertNotIn("nutritionMode", baseline)
        for stock, linked in zip(baseline["steps"], survival["steps"], strict=True):
            if stock["name"] in ("beforePlayer", "afterPlayer"):
                self.assertFalse(stock["args"]["readSurvivalGlobals"])
                self.assertTrue(linked["args"]["readSurvivalGlobals"])
                self.assertIn({"path": "cached.nutritionSource", "equals": 2}, linked["assert"])
                self.assertIn({"path": "officialSurvivalGlobals.enabled", "equals": 1}, linked["assert"])
            else:
                self.assertEqual(stock, linked)

    def test_extended_series_retains_the_seed_and_uses_eight_bounded_alternating_holds(self):
        fixture = {"saveStem": "STATIC_WATER", "essSha256": "1" * 64, "skseSha256": "2" * 64}
        for mode in ("standalone", "survival"):
            short = build("StaticWater", fixture, mode)
            extended = build("StaticWater", fixture, mode, extended=True)
            self.assertEqual(len(short["steps"]), 17)
            self.assertEqual(len(extended["steps"]), 21)
            self.assertEqual(extended["fixture"], fixture)
            self.assertEqual(extended["minimumRequiredAdmittedSeconds"], EXTENDED_MINIMUM_ADMITTED_SECONDS)
            self.assertEqual(short["steps"][:5], extended["steps"][:5])
            self.assertEqual(short["steps"][9:-3], extended["steps"][13:-3])
            for index, hold in enumerate(extended["steps"][5:13], 1):
                self.assertEqual(hold["name"], f"lp-swim-{index}")
                self.assertEqual(hold["args"]["request"]["direction"], "forward" if index % 2 else "back")
                self.assertEqual(hold["args"]["request"]["durationSeconds"], 40)
                self.assertEqual(hold["timeout"], 58)
            for step in extended["steps"][-3:]:
                self.assertIn({"path": "morph.value", "min": EXTENDED_MINIMUM_MORPH}, step["assert"])


@unittest.skipUnless(os.environ.get("LP_SWIMMING_NATIVE"), "explicit native CLI required")
class SurvivalSwimComparisonTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.native = [str(Path(os.environ["LP_SWIMMING_NATIVE"]).resolve())]
        cls.config = {"settings": read(ROOT / "src/main/resources/settings.json"),
                      "profiles": [read(path) for path in sorted((ROOT / "src/main/resources/profiles").glob("*.json"))]}
        cls.config["settings"]["nutrition"]["mode"] = "survival"
        cls.common = {"schema": 1, "profile": "himbo", "config": cls.config}
        cls.threshold = f32(80 / 1000)

    def native_result(self, **request):
        return exchange(self.native, [{**self.common, **request}])[0]

    def case(self, span=.031, exercise_source=True, end_hunger=.14):
        # Synthetic prior surplus. A real run needs an originally witnessed
        # history and a new LP session before this exercise-only bracket.
        start_day = 10.
        initial = self.native_result(op="initial", day=start_day)
        seed = self.native_result(op="feed", day=start_day, state=initial["state"], portions=8,
                                  survival=sample(f32(.05), self.threshold))
        before = self.native_result(op="advance", day=start_day + .0005, state=seed["state"],
                                    survival=sample(f32(.11), self.threshold))
        later = before
        for ordinal in range(4):
            hunger = sample(f32((110 + ordinal * 10) / 1000), self.threshold) if exercise_source else {
                **sample(0., self.threshold), "available": False}
            later = self.native_result(op="activity", activity="swim", units=30., survival=hunger,
                                       day=start_day + .003 + ordinal * .007, state=later["state"])
        close = self.native_result(op="advance", day=start_day + span, state=later["state"],
                                   survival=sample(f32(end_hunger), self.threshold))
        live = self.native_result(op="advance", day=start_day + span + .0005, state=close["state"],
                                  survival=sample(f32(end_hunger), self.threshold))

        def cache(row, revision, raw):
            result = player(row, revision)
            result.update(nutritionMode=2, officialSurvivalGlobals={"providerLoaded": True, "enabled": 1.,
                           "hunger": raw, "maximum": 1000., "stage1": 80.})
            result["cached"]["nutritionSource"] = 2
            return result

        def cosave(row, sequence, hunger):
            result = saved(row, sequence)
            result["actors"][0]["playerReplay"]["heldSurvival"] = sample(f32(hunger), self.threshold)
            return result

        return ({"nutritionMode": "survival", "before": {"player": cache(seed, 1, 110.)},
                 "after": {"player": cache(live, 3, end_hunger * 1000)},
                 "movement": {"minimumEligibleSeconds": 0, "maximumEligibleSeconds": 132},
                 "minimumRequiredAdmittedSeconds": 108,
                 "scenes": {label: {"playerLoaded": True, "cell": {"formId": "0x00012345"},
                                     "position": [0., 0., 0.], "daysPassed": day}
                            for label, day in (("before", start_day), ("swimStart", start_day + .002),
                                               ("swimEnd", start_day + span - .001), ("after", start_day + span + .001))}},
                cosave(before, 2, .11), cosave(close, 8, end_hunger))

    def compare(self, inputs, **options):
        return compare(*inputs, self.native, self.config, "himbo", **options)["survivalReserveComparison"]

    def test_distinguishes_exercise_using_measured_clock_and_isolates_the_fat_projection(self):
        report = self.compare(self.case(), positive_reserve=True)
        for observation in (report["afterSave"], report["afterCache"]):
            self.assertTrue(observation["expenditureDistinguishedFromPassive"])
            self.assertTrue(observation["consistentWithFullyActiveExercise"])
            lo, hi = observation["observedCostBounds"]
            self.assertTrue(0 < lo <= report["nativeFullyActiveExerciseCost"] <= hi)
        self.assertIn("TorsoBellyChub", report["positiveReserveProjection"])
        belly = report["positiveReserveProjection"]["TorsoBellyChub"]
        self.assertLess(belly["observedReserveProjection"], belly["passiveOnlyProjectionBounds"][0])

    def test_longer_interval_allows_passive_explanation_and_strict_case_rejects_it(self):
        inputs = self.case(span=.05)
        report = self.compare(inputs)
        self.assertTrue(report["afterSave"]["consistentWithFullyActiveExercise"])
        self.assertFalse(report["afterSave"]["expenditureDistinguishedFromPassive"])
        with self.assertRaisesRegex(ValueError, "did not distinguish"):
            self.compare(inputs, positive_reserve=True)

    def test_active_endpoints_do_not_establish_interior_source_availability(self):
        report = self.compare(self.case(exercise_source=False, end_hunger=.025))
        self.assertFalse(report["afterSave"]["expenditureDistinguishedFromPassive"])
        self.assertFalse(report["afterSave"]["consistentWithFullyActiveExercise"])

    def test_requires_actual_endpoint_provider_and_rejects_fabricated_expenditure(self):
        capture, before, after = self.case()
        changed = deepcopy(capture)
        changed["after"]["player"]["officialSurvivalGlobals"]["enabled"] = 0.
        with self.assertRaisesRegex(ValueError, "not observed enabled"):
            self.compare((changed, before, after))
        changed = deepcopy(capture)
        changed["after"]["player"]["cached"]["reserve"] -= .01
        with self.assertRaisesRegex(ValueError, "outside the native Survival bounds"):
            self.compare((changed, before, after))
