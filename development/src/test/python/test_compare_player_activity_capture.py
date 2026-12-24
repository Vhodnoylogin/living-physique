from copy import deepcopy
import unittest

from build_player_activity_steps import build, selector
from compare_player_activity_capture import compare
from live_modes.projection_oracle import REGIONS


def fixture():
    return {"day": 100.25,
            "target": {"plugin": "Skyrim.esm", "localId": "013475", "runtimeId": "0x00013475"},
            "weapon": {"plugin": "Skyrim.esm", "localId": "01397E", "runtimeId": "0x0001397E"}}


def cases():
    def result(day, conditions, reserve, arms=0, legs=0):
        return {"day": day, "regions": {name: {"condition": condition} for name, condition in zip(REGIONS, conditions)},
                "nutrition": {"reserve": reserve}, "morphs": {"ArmsFore": arms, "LegsThigh": legs}}

    return {"initial": result(100.25, [0] * 6, 0),
            "hit": result(100.25, [.00096, .0006, .00036, .00036, .00036, 0], -.00007142857, 2.76e-6),
            "grace": result(101.25, [.00096, .0006, .00036, .00036, .00036, 0], -.0715, 2.76e-6),
            "idle": result(102.25, [-.034] * 6, -.1429285714, legs=-.00225)}


def capture(outcomes, source):
    def readback(result, session, revision):
        day = result["day"]
        return {"contract": "living_physique.actor_readback", "schemaVersion": 1, "actorFormId": "0x00000014",
                "available": True, "ready": True, "hasState": True, "admissionActive": True,
                "inventoryOpen": False, "worldPaused": False, "nutritionMode": 1, "pendingReceipts": 0,
                "session": session, "admittedMeals": 0, "cached": {
                    "baseFormId": "0x00000007", "incarnation": session + 6, "revision": revision, "nutritionSource": 1,
                    "day": day, "nutritionDay": day, "pendingCommands": 0, "reserve": result["nutrition"]["reserve"],
                    "conditions": [result["regions"][name]["condition"] for name in REGIONS]}}

    def morph(name, value):
        return {"at": 1795330000.0, "kind": "tool", "tool": "platform",
                "args": {"operation": "world.read", "request": {
                    "quantity": "body-morph-storage",
                    "actor": {"reference": "0x00000014", "base": "0x00000007"},
                    "morph": name, "key": "LivingPhysique.Morphs"}},
                "result": {"actor": {"reference": "0x00000014", "base": "0x00000007", "loaded3D": True},
                           "morph": {"value": value}}}

    target = "0xFF000800"
    return {"target": {"gameplay": {"completed": True},
                "fixture": {"created": True, "base": source["target"]["runtimeId"], "reference": target}},
            "attack": {"gameplay": {"completed": True, "action": "attack"},
                "combat": {"reference": target, "healthBeforePoints": 1000, "healthAfterPoints": 995.5,
                           "healthDeltaPoints": -4.5, "attackInputs": 1, "targetAlive": True,
                           "stableHealthBeforeInputSeconds": .2, "matchedPlayerHitObserved": False}},
            "before": readback(outcomes["initial"], 3, 9), "hit": readback(outcomes["hit"], 3, 10),
            "restored": readback(outcomes["hit"], 4, 0), "grace": readback(outcomes["grace"], 4, 2),
            "idle": readback(outcomes["idle"], 4, 3),
            "restoredMorph": morph("ArmsFore", outcomes["hit"]["morphs"]["ArmsFore"]),
            "idleMorph": morph("LegsThigh", outcomes["idle"]["morphs"]["LegsThigh"]),
            "idleClock": {"beforeDaysPassed": outcomes["hit"]["day"], "afterFirstDaysPassed": outcomes["grace"]["day"],
                          "afterDaysPassed": outcomes["idle"]["day"],
                          "waits": [{"completed": True, "hours": 24}, {"completed": True, "hours": 24}]}}


class PlayerActivityTests(unittest.TestCase):
    def test_plan_contains_one_ordinary_attack_and_independent_post_load_projection(self):
        main, grace, idle = build(cases(), fixture())
        requests = [row["parameters"]["request"] for row in main if row["operation"] == "input.perform"]
        self.assertEqual([row["action"] for row in requests], ["weapon-draw", "attack", "save_game", "load_game"])
        morph_read = main[-1]["parameters"]["request"]
        self.assertEqual((morph_read["key"], morph_read["morph"]), ("LivingPhysique.Morphs", "ArmsFore"))
        self.assertTrue(all(row["operation"] in {"player.read", "world.read"} for row in grace + idle))
        with self.assertRaisesRegex(ValueError, "observed runtime ID|non-light"):
            selector(dict(fixture()["weapon"], runtimeId="0xFE01397E"))

    def test_compares_all_stages_and_retains_independent_hit_observation_limit(self):
        outcomes, source = cases(), fixture()
        result = compare(source, outcomes, capture(outcomes, source))
        self.assertFalse(result["attack"]["matchedPlayerHitObserved"])
        self.assertLess(result["idle"]["ownedLegsThigh"], -.002)
        self.assertEqual(result["idle"]["gracePhysiology"]["conditions"], result["hit"]["conditions"])

    def test_wrong_attack_identity_input_and_health_are_rejected(self):
        outcomes, source = cases(), fixture()
        for field, value in (("reference", "0xFF000801"), ("attackInputs", True), ("healthDeltaPoints", -5)):
            actual = capture(outcomes, source)
            actual["attack"]["combat"][field] = value
            with self.subTest(field=field), self.assertRaises(ValueError):
                compare(source, outcomes, actual)

    def test_partial_or_stale_state_zero_morph_and_spoofed_clock_are_rejected(self):
        outcomes, source = cases(), fixture()
        baseline = capture(outcomes, source)
        for fields, value in ((("hit", "cached", "pendingCommands"), 1),
                              (("hit", "cached", "revision"), 9), (("restored", "session"), 3),
                              (("restored", "cached", "incarnation"), 9),
                              (("restoredMorph", "result", "morph", "value"), 0.0),
                              (("idle", "cached", "conditions"), [0] * 6),
                              (("idleClock", "afterDaysPassed"), 102.5),
                              (("idleClock", "waits"), [{"completed": True, "hours": 48}])):
            actual = deepcopy(baseline)
            destination = actual
            for key in fields[:-1]:
                destination = destination[key]
            destination[fields[-1]] = value
            with self.subTest(fields=fields), self.assertRaises(ValueError):
                compare(source, outcomes, actual)

    def test_equal_value_from_wrong_morph_key_actor_or_quantity_is_rejected(self):
        outcomes, source = cases(), fixture()
        for stage in ("restoredMorph", "idleMorph"):
            for field, value in (("morph", "TorsoBellyChub"), ("key", "Foreign.Contribution"),
                                 ("actor", {"reference": "0x00000015", "base": "0x00000007"}),
                                 ("quantity", "actor-base-weight")):
                actual = capture(outcomes, source)
                actual[stage]["args"]["request"][field] = value
                with self.subTest(stage=stage, field=field), self.assertRaisesRegex(ValueError, "different quantity"):
                    compare(source, outcomes, actual)

    def test_unbound_provider_response_and_wrong_tool_or_operation_are_rejected(self):
        outcomes, source = cases(), fixture()
        for stage in ("restoredMorph", "idleMorph"):
            for field, value in (("kind", "tool-error"), ("tool", "inspect"), ("args", {}),
                                 ("result", {"morph": {"value": 0}})):
                actual = capture(outcomes, source)
                actual[stage][field] = value
                with self.subTest(stage=stage, field=field), self.assertRaises(ValueError):
                    compare(source, outcomes, actual)
            actual = capture(outcomes, source)
            actual[stage]["args"]["operation"] = "object.perform"
            with self.subTest(stage=stage, field="operation"), self.assertRaises(ValueError):
                compare(source, outcomes, actual)
            actual = capture(outcomes, source)
            actual[stage] = actual[stage]["result"]
            with self.subTest(stage=stage, field="unbound result"), self.assertRaisesRegex(ValueError, "complete platform"):
                compare(source, outcomes, actual)

    def test_missing_idle_report_can_only_cover_the_melee_slice(self):
        outcomes, source = cases(), fixture()
        full = capture(outcomes, source)
        partial = {name: value for name, value in full.items() if name not in {"grace", "idle", "idleMorph", "idleClock"}}
        self.assertIsNone(compare(source, outcomes, partial)["idle"])
        partial["idle"] = full["idle"]
        with self.assertRaisesRegex(ValueError, "incomplete"):
            compare(source, outcomes, partial)


if __name__ == "__main__":
    unittest.main()
