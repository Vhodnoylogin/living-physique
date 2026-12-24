"""Offline regression checks for acquiring naturally active Survival save pairs."""

from copy import deepcopy
from hashlib import sha256
import json
import os
from pathlib import Path
import subprocess
import sys
import unittest

from build_survival_fixture_acquisition import build
from collect_survival_fixture_acquisition import verify_band, verify_guarded_read, verify_transition
from inventory_movie_evidence import PHOTO_ARCHIVE_SHA, PHOTO_PLAN_ARCHIVE_SHA, RESTART_ARCHIVE_SHA
from scenario_receipts import canonical
from test_compare_survival_capture import case


CELL = "RiverwoodSleepingGiantInn"
FIXTURE = {"saveStem": "synthetic_donor", "essSha256": "a" * 64, "skseSha256": "b" * 64}
CALIBRATION = {"maximum": 1000, "stage1": 80}


def player(hunger, *, day=10.125):
    raw, _, _ = case(prepared=hunger)
    raw.update(inventoryOpen=False, worldPaused=False, admittedMeals=0)
    raw["cached"].update(nutritionSource=2, conditions=[0.] * 6, day=day, nutritionDay=day)
    return raw


def scene(day):
    return {"cell": {"formId": "0x0001346B", "editorId": CELL}, "playerLoaded": True,
            "position": [10, 20, 30], "daysPassed": day}


class SurvivalFixtureAcquisitionTests(unittest.TestCase):
    def setUp(self):
        self.scenario = build(CELL, FIXTURE, CALIBRATION, 4)
        self.steps = self.scenario["steps"]

    def test_scenario_order_saves_each_band_and_loads_only_those_pairs(self):
        self.assertEqual(self.scenario["cell"], CELL)
        self.assertEqual(self.scenario["fixture"], FIXTURE)
        self.assertNotIn("startMode", self.scenario)
        self.assertEqual([step["name"] for step in self.steps], [
            "male-himbo-donor",
            "well-fed-before-save-scene-before", "well-fed-before-save-player", "well-fed-before-save-scene-after",
            "donor-well-fed-save", "donor-well-fed-owned-pair",
            "well-fed-after-save-scene-before", "well-fed-after-save-player", "well-fed-after-save-scene-after",
            "fixture-ordinary-wait",
            "hungry-before-save-scene-before", "hungry-before-save-player", "hungry-before-save-scene-after",
            "donor-hungry-save", "donor-hungry-owned-pair",
            "hungry-after-save-scene-before", "hungry-after-save-player", "hungry-after-save-scene-after",
            "donor-well-fed-load", "donor-well-fed-loaded-lifecycle",
            "well-fed-restored-scene-before", "well-fed-restored-player", "well-fed-restored-scene-after",
            "donor-hungry-load", "donor-hungry-loaded-lifecycle",
            "hungry-restored-scene-before", "hungry-restored-player", "hungry-restored-scene-after",
        ])
        actions = {index: step["args"]["request"] for index, step in enumerate(self.steps)
                   if step["args"].get("operation") == "input.perform"}
        self.assertEqual(set(actions), {4, 9, 13, 18, 23})
        self.assertEqual(actions.pop(9), {"action": "wait_game_hours", "hours": 4, "toleranceGameHours": .1,
                                          "actionId": "fixture-ordinary-wait"})
        self.assertEqual([(request["action"], request["saveTag"], request["scope"]) for request in actions.values()], [
            ("save_game", "donor-well-fed", "owned-disposable-profile"),
            ("save_game", "donor-hungry", "owned-disposable-profile"),
            ("load_game", "donor-well-fed", "owned-disposable-profile"),
            ("load_game", "donor-hungry", "owned-disposable-profile"),
        ])
        for index, step in enumerate(self.steps):
            if step["tool"] == "inspect":
                self.assertIn(index, {2, 7, 11, 16, 21, 26})
                self.assertEqual(step["args"], {"kind": "living_physique_actor_v1", "actorFormId": "0x00000014",
                                                "readSurvivalGlobals": True})

    def test_static_and_collected_role_margins_match_at_stock_binary32_edges(self):
        for role, index, cutoff, operator, passing, failing in (
                ("well-fed", 2, 75, "max", (50, 74), (75, 80)),
                ("hungry", 11, 85, "min", (85, 120), (80, 84))):
            step = self.steps[index]
            rules = [rule for rule in step["assert"] if rule["path"] == "officialSurvivalGlobals.hunger"]
            bound = next(rule[operator] for rule in rules if operator in rule)
            self.assertAlmostEqual(bound, cutoff, places=4)
            for hunger in (*passing, *failing):
                with self.subTest(role=role, hunger=hunger):
                    admitted = hunger <= bound if operator == "max" else hunger >= bound
                    if hunger in passing:
                        self.assertTrue(admitted)
                        self.assertEqual(verify_band(player(hunger), role, CALIBRATION, "acquired")["survival"]["band"], role)
                    else:
                        self.assertFalse(admitted)
                        with self.assertRaisesRegex(ValueError, "expected a clear"):
                            verify_band(player(hunger), role, CALIBRATION, "acquired")

    def test_numeric_band_does_not_cover_inactive_provider_stale_player_or_changed_calibration(self):
        for field, value, error in (
                ("officialSurvivalGlobals.enabled", 0, "not observed enabled"),
                ("officialSurvivalGlobals.providerLoaded", False, "not observed enabled"),
                ("officialSurvivalGlobals.stage1", 81, "observed calibration"),
                ("actorFormId", "0x00000015", "exact player readback"),
                ("cached.baseFormId", "0x00000008", "neutral Survival player"),
                ("cached.nutritionSource", 1, "neutral Survival player"),
                ("cached.nutritionDay", 10, "clock disagree"),
                ("pendingReceipts", 1, "unexpected pending work"),
                ("cached.conditions", [0, 0, 0.01, 0, 0, 0], "neutral Survival player"),
                ("lastAdmittedMeal", None, "without LP meals"),
        ):
            with self.subTest(field=field), self.assertRaisesRegex(ValueError, error):
                raw = player(50)
                parent, _, key = field.rpartition(".")
                (raw[parent] if parent else raw)[key] = value
                verify_band(raw, "well-fed", CALIBRATION, "acquired")

    def test_single_wait_crosses_a_stable_player_and_scene_bracket(self):
        before = verify_band(player(50), "well-fed", CALIBRATION, "before")
        after = verify_band(player(120, day=10.31), "hungry", CALIBRATION, "after")
        waiting = {"startDay": 10.125, "endDay": 10.30}
        scenes = (scene(10.12), scene(10.32))
        verify_transition(before, after, waiting, scenes)
        for adjusted_before, adjusted_after, adjusted_wait in (
                ({**before, "day": 10.13}, after, waiting),
                (before, {**after, "day": 10.29}, waiting),
                (before, {**after, "session": after["session"] + 1}, waiting),
                (before, {**after, "incarnation": after["incarnation"] + 1}, waiting),
                (before, {**after, "survival": before["survival"]}, waiting),
                (before, after, {**waiting, "startDay": 10.11}),
                (before, after, {**waiting, "endDay": 10.33}),
        ):
            with self.subTest(before=adjusted_before, after=adjusted_after, waiting=adjusted_wait):
                with self.assertRaisesRegex(ValueError, "same-player hunger increase"):
                    verify_transition(adjusted_before, adjusted_after, adjusted_wait, scenes)
        with self.assertRaisesRegex(ValueError, "Player moved"):
            verify_transition(before, after, waiting, (scenes[0], {**scenes[1], "position": [10, 20, 32]}))

    @unittest.skipUnless(os.environ.get("LP_SURVIVAL_FIXTURE_EXECUTOR"), "set the exact 995a080 portable archive")
    def test_reviewed_executor_emits_the_guarded_readback_consumed_by_lp(self):
        self.check_guarded_readback("LP_SURVIVAL_FIXTURE_EXECUTOR", RESTART_ARCHIVE_SHA)

    @unittest.skipUnless(os.environ.get("LP_SURVIVAL_FIXTURE_PHOTO_EXECUTOR"), "set the exact 1939278 portable archive")
    def test_photo_archive_executor_emits_the_guarded_readback_consumed_by_lp(self):
        self.check_guarded_readback("LP_SURVIVAL_FIXTURE_PHOTO_EXECUTOR", PHOTO_ARCHIVE_SHA)

    @unittest.skipUnless(os.environ.get("LP_SURVIVAL_FIXTURE_PHOTO_PLAN_EXECUTOR"), "set the exact 19ceb41 portable archive")
    def test_photo_plan_executor_emits_the_guarded_readback_consumed_by_lp(self):
        self.check_guarded_readback("LP_SURVIVAL_FIXTURE_PHOTO_PLAN_EXECUTOR", PHOTO_PLAN_ARCHIVE_SHA)

    def check_guarded_readback(self, variable, archive_sha):
        archive = Path(os.environ[variable]).resolve()
        self.assertEqual(sha256(archive.read_bytes()).hexdigest(), archive_sha)
        raw = player(74)
        state = {"game": {"pid": 88, "birth": 4096}, "port": 10151}
        context = {"receiptId": "2" * 32, "section": "steps", "index": 2, "requestAttempt": 1}
        command = """
import json
import sys
from unittest.mock import patch
sys.path.insert(0, sys.argv[1])
from skyrim_autotest import editions, inspect_dependencies, scenarios

scenario, raw, state, context = json.load(sys.stdin)
scenarios.validate(scenario)
editions.validate_scenario({"game_edition": "se", "allow_owned_save_load": True}, scenario, "none", "devbench")
step = scenario["steps"][2]
assert scenarios.first_unsatisfied(raw, step["assert"]) is None
raw["officialSurvivalGlobals"]["hunger"] = 75
assert scenarios.first_unsatisfied(raw, step["assert"]) is not None
raw["officialSurvivalGlobals"]["hunger"] = 74
hungry = scenario["steps"][11]
raw["officialSurvivalGlobals"]["hunger"] = 85
assert scenarios.first_unsatisfied(raw, hungry["assert"]) is None
raw["officialSurvivalGlobals"]["hunger"] = 84
assert scenarios.first_unsatisfied(raw, hungry["assert"]) is not None
raw["officialSurvivalGlobals"]["hunger"] = 74

class Session:
    def __init__(self):
        self.rows = []

    def log(self, kind, **fields):
        self.rows.append({"kind": kind, "scenarioStep": context, **fields})

session = Session()
guard = {**state, "worldGeneration": 1, "transitionKey": "initialWorldTransition"}
admission = {"context": {**state, "worldGeneration": 1}}
def observed(tool, args):
    session.log("tool", tool=tool, args=args, result=raw)
    return raw

with (patch("skyrim_autotest.platform.Backend") as backend,
      patch("skyrim_autotest.initial_world.guard_checkpoint", side_effect=[{**guard, "cursor": 19},
                                                                            {**guard, "cursor": 21}]),
      patch.object(inspect_dependencies, "validate_request", return_value=admission)):
    backend.return_value.call.side_effect = observed
    assert inspect_dependencies.observe(session, step["args"], 100) == raw
print(json.dumps(session.rows))
"""
        completed = subprocess.run([sys.executable, "-I", "-B", "-X", "utf8", "-c", command, str(archive)],
                                   input=json.dumps([self.scenario, raw, state, context]), capture_output=True,
                                   text=True, encoding="utf-8", timeout=20)
        self.assertEqual(completed.returncode, 0, completed.stdout + completed.stderr)
        scope = list(enumerate(json.loads(completed.stdout), start=20))
        step = self.steps[2]
        admission_sha = sha256(canonical({"context": {**state, "worldGeneration": 1}})).hexdigest()
        verify_guarded_read(step, step["name"], raw, 20, context, scope, state, admission_sha)
        for field, value, suffix in (
                ("scenarioStep", {**context, "requestAttempt": 2}, "missing the original"),
                ("requestSha256", "a" * 64, "same-process world"),
                ("replySha256", "b" * 64, "same-process world"),
                ("admissionSha256", "c" * 64, "same-process world"),
                ("before", {**scope[1][1]["before"], "cursor": 22}, "same-process world"),
                ("after", {**scope[1][1]["after"], "worldGeneration": 2}, "same-process world"),
                ("after", {**scope[1][1]["after"], "game": {"pid": 89, "birth": 4096}}, "same-process world"),
        ):
            with self.subTest(field=field), self.assertRaisesRegex(ValueError, suffix):
                changed = deepcopy(scope)
                changed[1][1][field] = value
                verify_guarded_read(step, step["name"], raw, 20, context, changed, state, admission_sha)


if __name__ == "__main__":
    unittest.main()
