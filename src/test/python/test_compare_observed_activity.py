import unittest

from build_player_activity_steps import HIT_MORPH, IDLE_MORPH, build
from compare_observed_activity import attack_witness
from live_modes.projection_oracle import REGIONS
from test_compare_player_activity_capture import capture, cases


FIXTURE = {
    "target": {"plugin": "Skyrim.esm", "localId": "013475", "runtimeId": "0x00013475"},
    "weapon": {"plugin": "Skyrim.esm", "localId": "01397E", "runtimeId": "0x0001397E"},
}


def nominal(day, conditions, reserve, **morphs):
    return {"day": day, "regions": {name: {"condition": value} for name, value in zip(REGIONS, conditions)},
            "nutrition": {"reserve": reserve}, "morphs": morphs}


OUTCOMES = {
    "initial": nominal(0, [0] * 6, 0),
    "hit": nominal(0, [.0004] * 5 + [0], -.00007, ArmsFore=.00000276),
    "grace": nominal(1, [.0004] * 5 + [0], -.0715),
    "idle": nominal(2, [-.034] * 6, -.1429, LegsThigh=-.00225),
}


class PlayerActivityStepTests(unittest.TestCase):
    def test_observed_clock_brackets_attack_save_reload_and_storage(self):
        melee, _, _ = build(OUTCOMES, FIXTURE, observed_clock=True)
        steps = {step["name"]: step for step in melee}
        names = list(steps)
        self.assertEqual(names[3:8], ["neutral-before-attack", "scene-before-attack", "ordinary-attack-exact-target",
                                    "scene-after-attack", "committed-one-melee-workload"])
        self.assertEqual(names[8:15], ["lp-after-melee-save", "lp-after-melee-owned-pair", "reload-melee-checkpoint",
                                      "reload-kept-process-and-invalidated-old-fixtures", "restored-one-melee-workload",
                                      "restored-owned-arm-morph", "restored-after-owned-arm-morph"])
        self.assertEqual([step["parameters"]["request"]["action"] for step in melee
                          if step["operation"] == "input.perform"], ["weapon-draw", "attack", "save_game", "load_game"])
        for name in ("scene-before-attack", "scene-after-attack"):
            self.assertEqual(steps[name]["operation"], "state.read")
            self.assertEqual(steps[name]["assert"], [{"field": "world.ready", "equals": True}])
        self.assertIn({"field": "lp.cached.day", "exists": True}, steps["neutral-before-attack"]["assert"])
        self.assertNotIn({"field": "lp.cached.pendingCommands", "equals": 0},
                         steps["committed-one-melee-workload"]["assert"])

    def test_wait_fragments_observe_without_advancing_game_time(self):
        epsilon = .0021
        melee, grace, idle = build(OUTCOMES, FIXTURE, observed_clock=True, morph_epsilon=epsilon)
        self.assertEqual(melee[-1]["name"], "scene-before-first-ordinary-wait")
        self.assertEqual([step["name"] for step in grace], ["scene-after-first-ordinary-wait",
            "settled-after-first-ordinary-wait", "scene-before-second-ordinary-wait"])
        self.assertEqual([step["name"] for step in idle], ["scene-after-second-ordinary-wait",
            "settled-two-game-days-idle", "owned-thigh-below-start", "idle-after-owned-thigh-morph",
            "scene-after-idle-application"])
        self.assertTrue(all(step["operation"] in {"state.read", "player.read", "world.read"} for step in grace + idle))
        arm = next(step for step in melee if step["name"] == "restored-owned-arm-morph")
        thigh = idle[2]
        for step, morph in ((arm, HIT_MORPH), (thigh, IDLE_MORPH)):
            self.assertEqual(step["parameters"]["request"]["morph"], morph)
            self.assertEqual(step["parameters"]["request"]["key"], "LivingPhysique.Morphs")
            self.assertTrue(step["poll"])
        arm_bounds = [check for check in arm["assert"] if check["field"] == "morph.value"]
        self.assertGreater(arm_bounds[0]["min"], 0)
        self.assertLess(arm_bounds[1]["max"], epsilon)
        thigh_bound = next(check["max"] for check in thigh["assert"] if check["field"] == "morph.value")
        self.assertLess(thigh_bound, -epsilon)


class EngineWitnessTests(unittest.TestCase):
    def test_health_only_report_fails_when_engine_event_is_required(self):
        payload = capture(cases(), FIXTURE)
        result = attack_witness(FIXTURE, payload["target"], payload["attack"])
        self.assertIs(result["matchedPlayerHitObserved"], False)
        with self.assertRaisesRegex(ValueError, "engine hit capture was required"):
            attack_witness(FIXTURE, payload["target"], payload["attack"], require_engine_hit=True)

    def test_match_requires_an_event_inside_the_pulse_capture_interval(self):
        payload = capture(cases(), FIXTURE)
        combat = payload["attack"]["combat"]
        combat["matchedPlayerHitObserved"] = True
        with self.assertRaisesRegex(ValueError, "Inconsistent matched engine hit witness"):
            attack_witness(FIXTURE, payload["target"], payload["attack"])
        event = {"causeForm": "0x00000014", "targetForm": combat["reference"],
                 "sourceForm": FIXTURE["weapon"]["runtimeId"], "projectileForm": "0x00000000", "flags": 0,
                 "powerAttack": False, "sneakAttack": False, "bashAttack": False, "blocked": False,
                 "sequence": 1, "qpcTicks": 11}
        combat["engineHit"] = {"event": event, "captureId": "a" * 32, "pulseStartQpc": 10, "closedQpc": 12,
                               "qpcFrequency": 10_000_000}
        self.assertIs(attack_witness(FIXTURE, payload["target"], payload["attack"], True)["matchedPlayerHitObserved"], True)
        event["qpcTicks"] = 9
        with self.assertRaisesRegex(ValueError, "valid capture interval"):
            attack_witness(FIXTURE, payload["target"], payload["attack"], True)


if __name__ == "__main__":
    unittest.main()
