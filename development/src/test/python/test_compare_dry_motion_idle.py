"""Replay synthetic dry-motion and idle checkpoints with the real native Workbench."""

from copy import deepcopy
import os
from pathlib import Path
import unittest

from build_checkpoint_steps import PLAYER
from compare_dry_motion_idle import MORPHS, compare
from stock_pacing import ROOT, exchange, read
from swim_morph_storage import storage_request
from test_compare_swim_idle import player, saved


def scene(day, position=(14, 2, 3)):
    return {"world": {"ready": True}, "scene": {"playerLoaded": True, "cell": {"formId": "0x00032AE7"},
                                               "position": list(position), "daysPassed": day}}


@unittest.skipUnless(os.environ.get("LP_DRY_MOTION_NATIVE"), "set the exact native Workbench CLI")
class DryMotionIdleComparisonTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.native = [str(Path(os.environ["LP_DRY_MOTION_NATIVE"]).resolve())]
        resources = ROOT / "src/main/resources"
        cls.config = {"settings": read(resources / "settings.json"),
                      "profiles": [read(path) for path in sorted((resources / "profiles").glob("*.json"))]}
        cls.config["settings"]["nutrition"]["mode"] = "standalone"
        model = {"schema": 1, "config": cls.config, "profile": "himbo"}

        def native(*requests):
            return exchange(cls.native, [{**model, **request} for request in requests])

        baseline, = native({"op": "initial", "day": 10.})
        motion, = native({"op": "activity", "state": baseline["state"], "day": 10.003, "activity": "walk", "units": 4.})
        trained, stored = native(*({"op": "advance", "state": motion["state"], "day": day} for day in (10.004, 10.005)))
        cls.decoded = saved(stored, 8)
        cls.observations = {"baseline-scene": scene(10.0001, (1, 2, 3)), "baseline-player": player(baseline, 1),
                            "trained-scene": scene(10.004), "trained-player": player(trained, 7),
                            "pre-idle-scene": scene(10.006)}
        cls.waits = []
        world = {"runId": "synthetic-dry-motion", "game": {"pid": 42, "birth": 123456},
                 "worldGeneration": 4, "port": 8920}
        for index, start in enumerate((10.01, 11.025, 12.04), start=1):
            associated_time = 10 * index
            end = start + 1
            cls.waits.append({"actionId": f"synthetic-idle-{index}", "commandId": f"synthetic-command-{index}",
                              "world": deepcopy(world), "cellFormId": "0x00032AE7", "startDay": start, "endDay": end,
                              "elapsedGameHours": (end - start) * 24, "beforeRequestedAtMonotonic": associated_time,
                              "beforeReceivedAtMonotonic": associated_time + 1, "afterRequestedAtMonotonic": associated_time + 2,
                              "afterReceivedAtMonotonic": associated_time + 3})
            checkpoint, = native({"op": "advance", "state": stored["state"], "day": end + .001})
            cls.observations[f"idle-day-{index}-before-scene"] = scene(start - .001)
            cls.observations[f"idle-day-{index}-after-scene"] = scene(end + .002)
            cls.observations[f"idle-day-{index}-player"] = player(checkpoint, 8 + index)
        last, = native({"op": "advance", "state": stored["state"], "day": 13.044})
        cls.observations["idle-after-morph-player"] = player(last, 12)
        cls.observations["final-idle-scene"] = scene(13.045)
        cls.morph_rows = {name: {"kind": "tool", "tool": "platform", "args": storage_request(name),
                                 "result": {"actor": {**PLAYER, "loaded3D": True}, "morph": {"value": last["morphs"][name]}}}
                          for name in MORPHS}

    def replay(self, *, observations=None, decoded=None, waits=None, morph_rows=None):
        return compare(self.observations if observations is None else observations,
                       self.decoded if decoded is None else decoded, self.waits if waits is None else waits,
                       self.native, self.config, self.morph_rows if morph_rows is None else morph_rows)

    def test_exact_leg_load_then_three_waits_take_cached_regions_and_owned_legs_below_start(self):
        report = self.replay()
        self.assertTrue(report["pass"])
        self.assertAlmostEqual(report["trainedLeg"]["coSaveDailyLoad"], .002)
        self.assertEqual(report["nativeWaitElapsedDays"], [1.] * 3)
        self.assertTrue(all(value < 0 for value in report["idleConditions"].values()))
        for entry in report["idleRaceMenuStorage"].values():
            self.assertLess(entry["observed"], -.004)
            self.assertLess(entry["nativeInterval"][1], -.004)

    def test_detects_unbound_or_missing_training_dose(self):
        for defect in ("cache", "save"):
            with self.subTest(defect=defect):
                decoded, observations = deepcopy(self.decoded), deepcopy(self.observations)
                if defect == "cache":
                    observations["trained-player"]["cached"]["conditions"][-1] = 0.
                    error = "positive committed leg change"
                else:
                    decoded["actors"][0]["regions"][-1]["dailyLoad"] = 0.
                    error = "different activity or daily loads"
                with self.assertRaisesRegex(ValueError, error):
                    self.replay(decoded=decoded, observations=observations)

    def test_detects_short_wait_wrong_world_or_unsettled_cache(self):
        for defect, reason in (("short", "24 game hours"), ("world", "same owned process and world"),
                               ("stale", "did not cover its original observed wait")):
            with self.subTest(defect=defect):
                waits, observations = deepcopy(self.waits), deepcopy(self.observations)
                if defect == "short":
                    waits[1].update(endDay=waits[1]["endDay"] - .1, elapsedGameHours=21.6)
                elif defect == "world":
                    waits[1]["world"]["worldGeneration"] += 1
                else:
                    stale = observations["idle-day-2-player"]["cached"]
                    stale["day"] = stale["nutritionDay"] = waits[1]["endDay"] - .001
                with self.assertRaisesRegex(ValueError, reason):
                    self.replay(waits=waits, observations=observations)

    def test_accepts_one_deadband_of_application_lag_but_not_a_day_two_or_foreign_value(self):
        good = self.replay()["idleRaceMenuStorage"]["LegsCalfSize"]
        old, current = good["nativeInterval"]
        rows = deepcopy(self.morph_rows)
        calf = rows["LegsCalfSize"]["result"]["morph"]
        calf["value"] = current + good["deadband"] / 2
        self.assertTrue(self.replay(morph_rows=rows)["pass"])
        calf["value"] = -.0021
        with self.assertRaisesRegex(ValueError, "negative storage cutoff"):
            self.replay(morph_rows=rows)
        calf["value"] = old - .001
        with self.assertRaisesRegex(ValueError, "outside the passive native interval"):
            self.replay(morph_rows=rows)
        calf["value"] = old
        rows["LegsCalfSize"]["args"]["request"]["key"] = "foreign"
        with self.assertRaisesRegex(ValueError, "ownership key"):
            self.replay(morph_rows=rows)


if __name__ == "__main__":
    unittest.main()
