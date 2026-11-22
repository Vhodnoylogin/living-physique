import unittest
from contextlib import redirect_stderr
import io
import json
from pathlib import Path
import tempfile
from unittest.mock import patch

from build_player_activity_steps import (HIT_MORPH, IDLE_MORPH, NATIVE_WAIT_HOURS, NATIVE_WAIT_IDS,
                                         NATIVE_WAIT_TOLERANCE_HOURS, build, main, with_native_waits)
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
    def test_strong_hit_is_opt_in_and_preserves_the_health_witness(self):
        baseline, _, _ = build(OUTCOMES, FIXTURE, observed_clock=True)
        strong, _, _ = build(OUTCOMES, FIXTURE, observed_clock=True, require_engine_hit=True)
        normal = next(s for s in baseline if s["name"] == "ordinary-attack-exact-target")
        attack = next(s for s in strong if s["name"] == normal["name"])
        self.assertNotIn("requireEngineHit", normal["parameters"]["request"])
        self.assertIs(attack["parameters"]["request"]["requireEngineHit"], True)
        for check in normal["assert"]:
            self.assertIn(check, attack["assert"])
        self.assertIn({"field": "combat.matchedPlayerHitObserved", "equals": True}, attack["assert"])
        self.assertIn({"field": "combat.engineHit.event.sourceForm", "equals": FIXTURE["weapon"]["runtimeId"]}, attack["assert"])
        for field in ("powerAttack", "sneakAttack", "bashAttack", "blocked"):
            self.assertIn({"field": f"combat.engineHit.event.{field}", "equals": False}, attack["assert"])
        with self.assertRaisesRegex(ValueError, "observed-clock"):
            build(OUTCOMES, FIXTURE, require_engine_hit=True)

    def test_joined_waits_are_exact_once_and_follow_the_reload(self):
        melee, grace, idle = build(OUTCOMES, FIXTURE, observed_clock=True, require_engine_hit=True)
        originals = json.dumps([melee, grace, idle], sort_keys=True)
        joined = with_native_waits(melee, grace, idle)
        waits = [s for s in joined if s.get("parameters", {}).get("request", {}).get("action") == "wait_game_hours"]
        self.assertEqual(len(joined), 26)
        self.assertEqual([s["name"] for s in waits], list(NATIVE_WAIT_IDS))
        self.assertEqual(len(set(NATIVE_WAIT_IDS)), 2)
        for s, action_id in zip(waits, NATIVE_WAIT_IDS):
            self.assertEqual(s["operation"], "input.perform")
            self.assertEqual(s["timeout"], 75)
            self.assertEqual(s["parameters"]["request"], {"action": "wait_game_hours", "hours": 24,
                "toleranceGameHours": .1, "actionId": action_id})
            self.assertIn({"field": "wait.completed", "equals": True}, s["assert"])
            self.assertIn({"field": "wait.nativeCompleted", "equals": True}, s["assert"])
            self.assertIn({"field": "wait.elapsedGameHours", "min": 23.9}, s["assert"])
            self.assertIn({"field": "wait.elapsedGameHours", "max": 24.1}, s["assert"])
        self.assertEqual(NATIVE_WAIT_HOURS, 24)
        self.assertEqual(NATIVE_WAIT_TOLERANCE_HOURS, .1)
        first = joined.index(waits[0])
        second = joined.index(waits[1])
        self.assertEqual(joined[:first], melee)
        self.assertEqual(joined[first + 1:second], grace)
        self.assertEqual(joined[second + 1:], idle)
        self.assertEqual(json.dumps([melee, grace, idle], sort_keys=True), originals)

    def test_cli_requires_observed_clock_before_reading_inputs(self):
        for option in ("--require-engine-hit", "--native-waits"):
            argv = ["build_player_activity_steps.py", "--native", "absent.exe", "--resources", "absent",
                    "--fixture", "absent.json", "--output", "absent-output", option]
            with self.subTest(option=option), patch("sys.argv", argv), redirect_stderr(io.StringIO()) as errors:
                with self.assertRaises(SystemExit) as failed:
                    main()
                self.assertEqual(failed.exception.code, 2)
                self.assertIn("require --observed-clock", errors.getvalue())

    def test_cli_writes_joined_subject_and_preserves_all_fragments(self):
        with tempfile.TemporaryDirectory() as temporary:
            folder = Path(temporary)
            resources = folder / "resources"
            (resources / "profiles").mkdir(parents=True)
            (resources / "settings.json").write_text(json.dumps({"morphEpsilon": .002}), encoding="utf-8")
            fixture = folder / "fixture.json"
            fixture.write_text(json.dumps(FIXTURE), encoding="utf-8")
            native = folder / "mocked-native.exe"
            native.write_bytes(b"Oracle is mocked; this file is never executed.")
            output = folder / "output"
            argv = ["build_player_activity_steps.py", "--native", str(native), "--resources", str(resources),
                    "--fixture", str(fixture), "--output", str(output), "--observed-clock",
                    "--require-engine-hit", "--native-waits"]
            with patch("sys.argv", argv), patch("build_player_activity_steps.native_outcomes", return_value=OUTCOMES) as oracle:
                main()
            oracle.assert_called_once()
            fragments = [json.loads((output / f"{name}.steps.json").read_text()) for name in ("melee", "grace", "idle")]
            joined = json.loads((output / "melee-idle.steps.json").read_text())
            self.assertEqual(joined, with_native_waits(*fragments))
            self.assertEqual([len(s) for s in fragments], [16, 3, 5])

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
