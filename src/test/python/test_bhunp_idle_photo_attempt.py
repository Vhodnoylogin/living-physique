"""Exercise the BHUNP paired subject with modeled waits and the native Workbench."""

from copy import deepcopy
import os
from pathlib import Path
import unittest

from build_bhunp_idle_photo_steps import CELL_FORM, MORPHS, OUTFIT_EDITOR_ID, PHOTO_IDS, WAIT_IDS, build
from collect_bhunp_idle_photo_attempt import equipped, replay_elapsed
from compare_player_photo_series import stock_config
from stock_pacing import ROOT, exchange
from test_compare_swim_idle import player, saved


class BhunpPhotoSubjectTests(unittest.TestCase):
    def test_restores_camera_through_all_fourteen_native_waits(self):
        fixture = {"saveStem": "synthetic-only", "essSha256": "a"*64, "skseSha256": "b"*64}
        scenario = build(fixture)
        self.assertEqual(scenario["fixture"], fixture)
        steps = {step["name"]: step for step in scenario["steps"]}
        first, last = list(steps).index(WAIT_IDS[0]), list(steps).index(WAIT_IDS[-1])
        self.assertEqual(list(steps)[first:last + 1], list(WAIT_IDS))
        self.assertTrue(all(steps[name]["args"]["request"]["hours"] == 24 for name in WAIT_IDS))
        self.assertLess(list(steps).index("neutral-restore"), first)
        self.assertGreater(list(steps).index("rested-frame"), last)
        requests = [steps[f"{stage}-frame"]["args"]["request"] for stage in PHOTO_IDS]
        self.assertEqual(*requests)
        self.assertEqual(requests[0]["framing"]["azimuthDegrees"], 90)
        for stage, identifier in PHOTO_IDS.items():
            request = steps[f"{stage}-original"]["args"]["request"]
            self.assertEqual(request["photoId"], identifier)
            self.assertEqual(request["configuration"]["morphs"], list(MORPHS))

    def test_equipped_armor_requires_the_pinned_item_and_complete_observation(self):
        pants = {"formId": "0xE1000815", "editorId": OUTFIT_EDITOR_ID, "equipped": True}
        response = {"owner": {"formId": "0x00000014"}, "truncated": False, "returned": 1, "count": 1, "items": [pants]}
        self.assertEqual(equipped(response), pants)
        with self.assertRaisesRegex(ValueError, "incomplete"):
            equipped({**response, "truncated": True})
        with self.assertRaisesRegex(ValueError, "Pants"):
            equipped({**response, "items": [{**pants, "equipped": False}]})


@unittest.skipUnless(os.environ.get("LP_PHOTO_NATIVE"), "set the exact native Workbench")
class BhunpPhotoReplayTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.native = [str(Path(os.environ["LP_PHOTO_NATIVE"]).resolve())]
        cls.config = stock_config(ROOT / "src/main/resources")
        cls.config["settings"]["femaleProfile"] = "bhunp"
        common = {"schema": 1, "profile": "bhunp", "config": cls.config}
        seed, = exchange(cls.native, [{**common, "op": "initial", "day": 10.}])
        cls.decoded = saved(seed, 1)
        cls.bounds = {"neutral": (10.002, 10.009), "rested": (24.04, 24.05)}
        endpoints = (10.003, 10.006, 24.042, 24.047)
        recorded = exchange(cls.native, [{**common, "op": "advance", "state": seed["state"], "day": day}
                                         for day in endpoints])
        brackets = []
        for revision, result in enumerate(recorded, 1):
            raw = player(result, revision)
            raw.update(nutritionMode=0, contract="living_physique.actor_readback", schemaVersion=1)
            raw["cached"]["nutritionSource"] = 0
            brackets.append(raw)
        cls.captures = [{"stage": "neutral", "lpBefore": brackets[0], "lpAfter": brackets[1]},
                        {"stage": "rested", "lpBefore": brackets[2], "lpAfter": brackets[3]}]
        cls.waits = []
        for index, action_id in enumerate(WAIT_IDS):
            start = 10.01 + index * 1.002
            cls.waits.append({"actionId": action_id, "commandId": str(index),
                              "world": {"runId": "modeled"}, "cellFormId": CELL_FORM, "startDay": start,
                              "endDay": start + 1, "elapsedGameHours": 24.,
                              "beforeRequestedAtMonotonic": 3 * index, "afterReceivedAtMonotonic": 3 * index + 1})

    def test_passive_replay_matches_both_photo_brackets_after_observed_waits(self):
        report = replay_elapsed(self.captures, self.decoded, self.waits, self.bounds, self.config, self.native)
        self.assertEqual(report["totalObservedHours"], 336.)
        self.assertEqual(report["projectedSoleus"][:2], [0., 0.])
        self.assertTrue(all(value < -.15 for value in report["projectedSoleus"][2:]))

    def test_partial_time_and_relabelled_rest_are_rejected(self):
        waits = deepcopy(self.waits)
        waits[-1]["endDay"] -= .1
        with self.assertRaisesRegex(ValueError, "observed game clock"):
            replay_elapsed(self.captures, self.decoded, waits, self.bounds, self.config, self.native)
        altered = deepcopy(self.captures)
        altered[-1]["lpBefore"]["cached"]["conditions"][-1] -= .01
        with self.assertRaisesRegex(ValueError, "passive replay"):
            replay_elapsed(altered, self.decoded, self.waits, self.bounds, self.config, self.native)
