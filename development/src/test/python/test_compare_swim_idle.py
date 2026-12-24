"""Replay observed-clock-shaped idle data on the exact native Workbench."""

from copy import deepcopy
import os
from pathlib import Path
import unittest

from build_checkpoint_steps import PLAYER
from compare_swim_idle import compare
from live_modes.projection_oracle import REGIONS
from stock_pacing import ROOT, exchange, read
from swim_morph_storage import WITNESSES, storage_request
from test_compare_live_meal import observations


def saved(result, sequence):
    return {"contract": "living_physique.cosave_inspection", "schemaVersion": 1, "runtimeVersion": 1,
            "actorFormat": "LPDF", "actorCodecVersion": 2, "inboxVersion": 3, "pendingReceipts": 0,
            "clockOffset": 0, "actors": [{"id": 20, "baseId": 7, "active": True, "admissionActive": True,
                "pendingCommands": 0, "committedSequence": sequence, "day": result["day"],
                "nutritionDay": result["nutrition"]["day"], "reserve": result["nutrition"]["reserve"],
                "regions": [deepcopy(result["regions"][region]) for region in REGIONS],
                "playerReplay": {"state": result["state"]}}]}


def player(result, revision):
    value, _ = observations()
    value.update(worldPaused=False, inventoryOpen=False, nutritionMode=1, admittedMeals=0)
    value["cached"].update(nutritionSource=1, revision=revision, pendingCommands=0, day=result["day"],
                           nutritionDay=result["nutrition"]["day"], reserve=result["nutrition"]["reserve"],
                           conditions=[result["regions"][region]["condition"] for region in REGIONS])
    return value


def storage(projected):
    return {name: {"kind": "tool", "tool": "platform", "args": storage_request(name),
                   "result": {"actor": {**PLAYER, "loaded3D": True}, "morph": {"value": projected["morphs"][name]}}}
            for name in WITNESSES}


@unittest.skipUnless(os.environ.get("LP_SWIMMING_NATIVE"), "explicit native CLI required")
class SwimIdleComparisonTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.native = [str(Path(os.environ["LP_SWIMMING_NATIVE"]).resolve())]
        cls.config = {"settings": read(ROOT / "src/main/resources/settings.json"),
                      "profiles": [read(path) for path in sorted((ROOT / "src/main/resources/profiles").glob("*.json"))]}
        cls.config["settings"]["nutrition"]["mode"] = "standalone"
        common = {"schema": 1, "profile": "himbo", "config": cls.config}

        def request(**args):
            return exchange(cls.native, [{**common, **args}])[0]

        initial = request(op="initial", day=10.)
        swim = request(op="activity", day=10.01, activity="swim", units=120., state=initial["state"])
        dry = request(op="advance", day=10.03, state=swim["state"])
        days = [10.04, 10.05, 11.07, 12.09, 13.11, 14.13, 14.134, 14.137]
        results = [request(op="advance", state=dry["state"], day=day) for day in days]
        players = [player(result, revision + 1) for revision, result in enumerate(results)]
        brackets = [[10.06 + index * 1.02, 11.069 + index * 1.02] for index in range(4)]
        waits = [{"before": {"daysPassed": day + .002, "requestedAtMonotonic": 10. * index},
                  "after": {"daysPassed": day + 1.002, "receivedAtMonotonic": 10. * index + 2},
                  "toleranceGameHours": .1} for index, (day, _) in enumerate(brackets)]
        cls.capture = {"players": {"trained": players[0], "trainedAfterStorage": players[1], "waits": players[2:6],
                                   "idle": players[6], "idleAfterStorage": players[7]},
                       "calendarDays": {"start": 10.039, "waits": brackets, "end": 14.14}, "waits": waits,
                       "fixtureDay": dry["day"], "trainedStorage": storage(results[1]), "idleStorage": storage(results[-1])}
        cls.dry, cls.swim = saved(dry, 4), saved(swim, 3)

    def test_four_measured_days_take_each_native_region_below_start(self):
        report = compare(self.capture, self.dry, self.native, self.config, swim_decoded=self.swim)
        self.assertEqual(report["finalSwimDay"], 10.01)
        self.assertEqual(report["nativeWaitElapsedDays"], [1.] * 4)
        self.assertTrue(all(value < 0 for value in report["idleConditions"].values()))
        self.assertTrue(all(value < -.002 for value in report["idleRaceMenuStorage"].values()))

    def test_short_or_missing_ordinary_wait_is_rejected(self):
        capture = deepcopy(self.capture)
        capture["waits"][2]["after"]["daysPassed"] -= .6
        with self.assertRaisesRegex(ValueError, "24 observed game hours"):
            compare(capture, self.dry, self.native, self.config)

    def test_hidden_training_between_the_swim_and_dry_save_is_rejected(self):
        dry = deepcopy(self.dry)
        dry["actors"][0]["regions"][0]["lastActiveDay"] = 10.025
        with self.assertRaisesRegex(ValueError, "different activity or daily loads"):
            compare(self.capture, dry, self.native, self.config, swim_decoded=self.swim)

    def test_below_start_projection_needs_equally_signed_owned_key(self):
        capture = deepcopy(self.capture)
        capture["idleStorage"]["LegsThigh"]["result"]["morph"]["value"] = 0.
        with self.assertRaisesRegex(ValueError, "signed native target"):
            compare(capture, self.dry, self.native, self.config)
