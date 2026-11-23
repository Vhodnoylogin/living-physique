"""Exercise the four-body photo projection with the exact packaged Workbench."""

from copy import deepcopy
import os
from pathlib import Path
import unittest

from build_checkpoint_steps import PLAYER
from compare_player_photo_series import STAGES, WITNESSES, stock_config
from four_body_photo_projection import verify_projection
from live_modes.projection_oracle import projection_state
from stock_pacing import exchange, read


ENVIRONMENT = ("LP_FOUR_BODY_PHOTO_NATIVE", "LP_FOUR_BODY_PHOTO_STAGE", "LP_FOUR_BODY_PHOTO_DECLARATIONS")
INCARNATION = {"sessionId": "synthetic-original-observer", "loadGeneration": 1, "runtimeHandle": 765}
CONDITIONS = {
    "neutral": [0., 0., 0., 0., 0., 0.],
    "trained": [.394, .411, .404, .452, .429, .426],
    "rested": [-.271, -.287, -.301, -.284, -.291, -.296],
}


@unittest.skipUnless(all(os.environ.get(var) for var in ENVIRONMENT), "set the packaged four-body photo inputs")
class FourBodyPhotoProjectionTests(unittest.TestCase):
    def setUp(self):
        self.native, self.stage, self.declarations = (Path(os.environ[var]).resolve() for var in ENVIRONMENT)

    def fixture(self, body, stage, weight):
        resources = self.stage / f"{body}.config/payload/SKSE/Plugins/LivingPhysique"
        declaration = read(self.declarations / f"{body}-w{weight}-hinterland.scenario.json")
        config = stock_config(resources)
        day = 100. + {"neutral": 0., "trained": 21., "rested": 42.}[stage]
        common = {"schema": 1, "config": config, "profile": body}
        seed, = exchange([str(self.native)], [{**common, "op": "initial", "day": day}])
        projection, = exchange([str(self.native)], [{**common, "op": "evaluate",
                                "state": projection_state(seed["state"], CONDITIONS[stage], 0.)}])
        observer = {"ok": True, **{key: INCARNATION[key] for key in ("sessionId", "loadGeneration")},
                    "refs": [{"status": "available", "deleted": False, "disabled": False, "loaded3D": True,
                              "baseForm": PLAYER["base"], "identity": {"form": PLAYER["reference"],
                              "loadGeneration": INCARNATION["loadGeneration"],
                              "runtimeHandle": INCARNATION["runtimeHandle"]}}]}
        actor = {"actor": {**PLAYER, "loaded3D": True, "race": "0x00013746",
                           "sex": "male" if body == "himbo" else "female", "weight": float(weight)},
                 "incarnation": INCARNATION, "providerObservation": observer}
        lp = {"contract": "living_physique.actor_readback", "schemaVersion": 1, "actorFormId": PLAYER["reference"],
              "session": 6, "available": True, "ready": True, "hasState": True, "admissionActive": True,
              "worldPaused": False, "inventoryOpen": False, "nutritionMode": 0, "admittedMeals": 0, "pendingReceipts": 0,
              "cached": {"baseFormId": PLAYER["base"], "incarnation": 19, "revision": 23, "day": day,
                         "nutritionDay": day, "nutritionSource": 0, "reserve": 0., "pendingCommands": 0,
                         "conditions": CONDITIONS[stage]}}
        responses = {}
        for step in declaration["steps"]:
            name, args = step["name"], step["args"]
            if not name.startswith(stage + "-"):
                continue
            if name.endswith("-actor"):
                responses[name] = deepcopy(actor)
            elif "-lp-" in name:
                responses[name] = deepcopy(lp)
            elif "-morph-" in name:
                morph = args["request"]["morph"]
                responses[name] = {**deepcopy(actor), "morph": {"value": projection["morphs"][morph]}}
        return resources, responses

    def verify(self, phase, body, weight, resources, responses):
        return verify_projection(phase, body, PLAYER["reference"], weight, responses, self.native, resources)

    def test_all_four_body_profiles_match_all_six_brackets(self):
        for index, body in enumerate(WITNESSES):
            weight = (0, 50, 100, 50)[index]
            for phase in STAGES:
                with self.subTest(body=body, stage=phase, weight=weight):
                    resources, responses = self.fixture(body, phase, weight)
                    evidence = self.verify(phase, body, weight, resources, responses)
                    self.assertEqual(set(evidence["shots"]), {f"{phase}-front", f"{phase}-side"})
                    for shot in evidence["shots"].values():
                        self.assertEqual(shot["raceMenuIncarnation"], INCARNATION)
                        self.assertEqual(shot["before"]["session"], 6)
                        self.assertEqual(shot["after"]["incarnation"], 19)
                        self.assertEqual(shot["after"]["baseFormId"], PLAYER["base"])
                        self.assertEqual(shot["after"]["conditions"], CONDITIONS[phase])
                        self.assertEqual(set(shot["morphs"]), set(WITNESSES[body].values()))
                        for observation in shot["morphs"].values():
                            self.assertEqual(observation["native"], observation["independent"])

    def test_rejects_mismatched_core_cache_and_missing_witness(self):
        resources, intact = self.fixture("bhunp", "trained", 100)
        for defect, message in (("age", "checkpoints disagree"), ("incarnation", "checkpoints disagree"),
                                ("within-day-growth", "checkpoints disagree"), ("wrong-phase", "six conditions"),
                                ("missing", "Missing original photo response")):
            with self.subTest(defect=defect):
                responses = deepcopy(intact)
                cache = responses["trained-front-lp-after"]["cached"]
                if defect == "age":
                    cache["day"] = cache["nutritionDay"] = cache["day"] - .001
                elif defect == "incarnation":
                    cache["incarnation"] += 1
                elif defect == "within-day-growth":
                    cache["conditions"][0] += .01
                    cache["revision"] += 1
                elif defect == "wrong-phase":
                    cache["conditions"][0] = -.1
                else:
                    del responses["trained-front-morph-after-soleus"]
                with self.assertRaisesRegex(ValueError, message):
                    self.verify("trained-front", "bhunp", 100, resources, responses)

    def test_rejects_stable_wrong_morph_and_mixed_racemenu_incarnation(self):
        resources, intact = self.fixture("bhunp", "rested", 100)
        for defect, message in (("stable-wrong", "differs from the native condition projection"),
                                ("other-actor-weight", "actor identity, sex, race or weight"),
                                ("other-incarnation", "changed player incarnation"), ("changed", "changed across")):
            with self.subTest(defect=defect):
                responses = deepcopy(intact)
                before = responses["rested-front-morph-before-soleus"]
                after = responses["rested-front-morph-after-soleus"]
                if defect == "stable-wrong":
                    before["morph"]["value"] = after["morph"]["value"] * 2.
                    after["morph"]["value"] = before["morph"]["value"]
                elif defect == "other-actor-weight":
                    after["actor"]["weight"] = 50.
                elif defect == "other-incarnation":
                    after["incarnation"]["runtimeHandle"] += 1
                    after["providerObservation"]["refs"][0]["identity"]["runtimeHandle"] += 1
                else:
                    after["morph"]["value"] *= 1.01
                with self.assertRaisesRegex(ValueError, message):
                    self.verify("rested-front", "bhunp", 100, resources, responses)


if __name__ == "__main__":
    unittest.main()
