"""Offline checks for the first naturally enabled Bethesda Survival meal."""

from copy import deepcopy
from hashlib import sha256
import json
import os
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest

from build_survival_meal_steps import build_receipt_scenario
from collect_survival_meal_attempt import verify_subject_commands
from collect_survival_meal_attempt import evaluate_meal
from compare_survival_capture import official
from inventory_movie_evidence import (
    EFFECT_ARCHIVE_SHA, LOAD_PROVENANCE_ARCHIVE_SHA, PHOTO_PLAN_ARCHIVE_SHA, PROBE_JOURNAL_ARCHIVE_SHA,
)
from test_compare_survival_capture import case
from test_food_reserve_reload import save_bytes


CELL = "RiverwoodSleepingGiantInn"
FIXTURE = {"saveStem": "synthetic_survival_fixture", "essSha256": "a" * 64, "skseSha256": "b" * 64}
FOOD = "0x00064B2E"
ROUTE = ("inventory-open", "inventory-navigate-skyui", "inventory-consume-selected", "inventory-close")


class SurvivalReceiptScenarioTests(unittest.TestCase):
    def setUp(self):
        self.scenario = build_receipt_scenario(CELL, FIXTURE, 32, "well-fed")
        self.steps = self.scenario["steps"]
        self.named = {step["name"]: step for step in self.steps}

    def test_requires_a_natural_fixture_read_before_item_preparation_or_input(self):
        self.assertEqual(self.scenario["cell"], CELL)
        self.assertEqual(self.scenario["fixture"], FIXTURE)
        self.assertNotIn("startMode", self.scenario)
        self.assertEqual(tuple(self.named)[:2], ("verify-survival-himbo-player", "survival-fixture-ready"))
        readbacks = [step for step in self.steps if step["tool"] == "inspect"]
        self.assertEqual(readbacks[0]["name"], "survival-fixture-ready")
        for probe in readbacks:
            self.assertEqual(probe["args"], {"kind": "living_physique_actor_v1", "actorFormId": "0x00000014",
                                             "readSurvivalGlobals": True})
        checks = {rule["path"]: rule for rule in readbacks[0]["assert"]}
        for path, expected in (("ready", True), ("available", True), ("worldPaused", False),
                               ("inventoryOpen", False), ("admittedMeals", 0), ("pendingReceipts", 0),
                               ("cached.pendingCommands", 0), ("nutritionMode", 2), ("cached.nutritionSource", 2),
                               ("officialSurvivalGlobals.providerLoaded", True), ("officialSurvivalGlobals.enabled", 1)):
            self.assertEqual(checks[path]["equals"], expected)
        for key in ("hunger", "maximum", "stage1"):
            self.assertEqual(checks[f"officialSurvivalGlobals.{key}"]["type"], "number")
        mutations = [step["args"]["request"] for step in self.steps if step["args"].get("operation") == "object.perform"]
        self.assertEqual(mutations, [{"action": "set_fixture_inventory_quantity",
                                      "item": {"plugin": "Skyrim.esm", "localId": "064B2E"},
                                      "owner": "player", "quantityItems": 1}])
        self.assertTrue(all(step["tool"] in {"inspect", "platform"} for step in self.steps))

    def test_four_ordinary_inventory_actions_two_saves_and_one_reload(self):
        inputs = [step["args"]["request"] for step in self.steps if step["args"].get("operation") == "input.perform"]
        route = [request for request in inputs if request.get("domain") == "se-gameplay"]
        self.assertEqual(tuple(request["action"] for request in route), ROUTE)
        self.assertIs(route[0]["nativeUi"], True)
        self.assertIs(route[3]["nativeUi"], True)
        self.assertEqual(route[1]["categoryFlag"], 32)
        self.assertEqual(route[1]["itemFormId"], FOOD)
        self.assertEqual(route[2]["itemFormId"], FOOD)
        self.assertIs(route[2]["skyUi"], True)
        self.assertEqual([(request["action"], request["saveTag"], request["scope"])
                          for request in inputs if "saveTag" in request],
                         [("save_game", "survival-before", "owned-disposable-profile"),
                          ("save_game", "survival-after", "owned-disposable-profile"),
                          ("load_game", "survival-after", "owned-disposable-profile")])
        lookup = tuple(self.named)
        chronological = ("survival-before-save", "inventory-open", "select-exact-skyui-apple",
                         "lp-before-paused-apple", "apple-selected-while-paused", "consume-exact-selected-apple",
                         "lp-committed-paused-apple", "inventory-close", "survival-after-save",
                         "survival-after-load", "survival-after-loaded-lifecycle", "survival-after-lp-restored")
        self.assertEqual(tuple(name for name in lookup if name in chronological), chronological)
        committed = {rule["path"]: rule.get("equals") for rule in self.named["lp-committed-paused-apple"]["assert"]}
        self.assertEqual((committed["admittedMeals"], committed["cached.pendingCommands"], committed["pendingReceipts"]),
                         (1, 0, 0))
        self.assertIs(committed["lastAdmittedMeal.survival.enabled"], True)

    def test_rejects_invalid_roles_and_unpinned_or_unsupported_fixtures(self):
        self.assertEqual(build_receipt_scenario(CELL, FIXTURE, 32, "hungry")["survivalBand"], "hungry")
        for role in (None, "well_fed", "standalone"):
            with self.subTest(role=role), self.assertRaisesRegex(ValueError, "naturally observed Bethesda"):
                build_receipt_scenario(CELL, FIXTURE, 32, role)
        for cell, fixture in (("VRPlayroom01", FIXTURE), (CELL, None), (CELL, {**FIXTURE, "essSha256": "unverified"}),
                              (CELL, {**FIXTURE, "saveStem": "../foreign"})):
            with self.subTest(cell=cell, fixture=fixture), self.assertRaisesRegex(ValueError, "exact initial SE Survival"):
                build_receipt_scenario(cell, fixture, 32, "well-fed")
        with self.assertRaisesRegex(ValueError, "unsigned 32-bit"):
            build_receipt_scenario(CELL, FIXTURE, -1, "well-fed")

    def test_original_meal_rejects_a_manual_hunger_mutation(self):
        state = {"ownedSaves": {"survival-before": {"requestedStem": "first"},
                                "survival-after": {"requestedStem": "second", "stem": "second_owned"}}}
        names = ("survival-before-save", "survival-after-save", "survival-after-load")
        contexts = {name: {"receiptId": name, "requestAttempt": 1} for name in names}
        journal = [(i + 2, {"kind": "tool", "tool": "game", "scenarioStep": contexts[name],
                            "args": {"action": action, "name": stem}})
                   for i, (name, action, stem) in enumerate(zip(names, ("save", "save", "load"),
                                                               ("first", "second", "second_owned"), strict=True))]
        observations = {"latest": {"line": 15}}
        verify_subject_commands(state, journal, observations, contexts, {"actions": []}, 1)
        journal.append((8, {"kind": "tool", "tool": "papyrus",
                            "args": {"action": "call", "script": "GlobalVariable", "function": "SetValue"}}))
        with self.assertRaisesRegex(ValueError, "Unlisted Papyrus call"):
            verify_subject_commands(state, journal, observations, contexts, {"actions": []}, 1)

    @unittest.skipUnless(os.environ.get("LP_INVENTORY_CURRENT_ARCHIVE"), "set one of the reviewed Autotest portables")
    def test_pinned_executor_rechecks_the_scenario_and_refuses_pretend_readiness(self):
        archive = Path(os.environ["LP_INVENTORY_CURRENT_ARCHIVE"]).resolve()
        self.assertIn(sha256(archive.read_bytes()).hexdigest(),
                      (EFFECT_ARCHIVE_SHA, PROBE_JOURNAL_ARCHIVE_SHA, LOAD_PROVENANCE_ARCHIVE_SHA, PHOTO_PLAN_ARCHIVE_SHA))
        sample, _, _ = case(prepared=60, admitted=60, later=50)
        sample.update(inventoryOpen=False, worldPaused=False, admittedMeals=0)
        sample["cached"].update(nutritionSource=2, conditions=[0.] * 6)
        command = """
import json
import copy
import sys
sys.path.insert(0, sys.argv[1])
from skyrim_autotest import editions, inventory_movie, scenarios
scenario, sample, route = json.load(sys.stdin)
scenarios.validate(scenario)
editions.validate_scenario({"game_edition": "se", "allow_owned_save_load": True}, scenario, "none", "devbench")
assert [action for step in scenario["steps"] if (action := inventory_movie.input_action(step))] == route
rules = scenario["steps"][1]["assert"]
assert scenarios.first_unsatisfied(sample, rules) is None, scenarios.first_unsatisfied(sample, rules)
for raw_patch in ({"providerLoaded": False}, {"enabled": 0}, {"maximum": None}):
    changed = copy.deepcopy(sample)
    changed["officialSurvivalGlobals"].update(raw_patch)
    assert scenarios.first_unsatisfied(changed, rules) is not None, raw_patch
"""
        payload = json.dumps([self.scenario, sample, ROUTE], allow_nan=False)
        process = subprocess.run([sys.executable, "-I", "-B", "-X", "utf8", "-c", command, str(archive)],
                                 input=payload, capture_output=True, text=True, encoding="utf-8", timeout=20)
        self.assertEqual(process.returncode, 0, process.stdout + process.stderr)


@unittest.skipUnless(os.environ.get("LP_SURVIVAL_MEAL_REPLAY_PACKET"), "set the retained synthetic Survival reload packet")
class SurvivalMealEvaluationTests(unittest.TestCase):
    def setUp(self):
        self.packet = Path(os.environ["LP_SURVIVAL_MEAL_REPLAY_PACKET"]).resolve()
        self.assertIs(json.loads((self.packet / "RELOAD-OFFLINE.json").read_bytes())["gameQualified"], False)
        pins = json.loads((self.packet / "INPUTS.json").read_bytes())
        for pin in (pins["cli"], pins["inspector"], pins["settings"], *pins["profiles"].values()):
            self.assertEqual(sha256(Path(pin["path"]).read_bytes()).hexdigest(), pin["sha256"])
        self.native = [pins["cli"]["path"]]
        self.inspector = Path(pins["inspector"]["path"])
        self.config = {"settings": json.loads(Path(pins["settings"]["path"]).read_bytes()),
                       "profiles": [json.loads(Path(pin["path"]).read_bytes()) for pin in pins["profiles"].values()]}

    def inputs(self, label):
        folder = self.packet / "reload-proof" / label

        def read(name):
            return json.loads((folder / f"{name}.json").read_bytes())

        before, after, closed, consume = (read(name) for name in ("before", "after", "after-close", "consume"))
        ready = {**deepcopy(before), "worldPaused": False, "inventoryOpen": False}
        remaining = {"menu": {"open": False, "worldPaused": False,
                               "item": {"formId": FOOD, "ownerFormId": "0x00000014", "count": 0}}}
        observations = {name: {"response": response} for name, response in (
            ("survival-fixture-ready", ready), ("lp-before-paused-apple", before), ("lp-committed-paused-apple", after),
            ("read-official-survival-after-close", closed), ("consume-exact-selected-apple", consume),
            ("no-apple-after-close", remaining), ("scene-before-inventory", {"scene": read("scene-before")}),
            ("scene-after-inventory", {"scene": read("scene-after")}))}
        captures = read("save-captures")
        for capture in captures.values():
            for suffix in ("ess", "skse"):
                capture[suffix] = str(folder / capture[suffix])
        return observations, captures, read("accepted-capture")

    def compare(self, observations, captures, reload, *, role):
        return evaluate_meal(observations, role, self.native, self.config, self.inspector, captures, reload)

    def amend_after_save(self, captures, reload, directory, extra_commits, *, held=None):
        after = captures["after"]
        ess, skse = Path(after["ess"]), Path(after["skse"])
        decoded = json.loads(subprocess.check_output([str(self.inspector), str(skse), "--player-replay"], timeout=15))
        player, = [actor for actor in decoded["actors"] if actor["id"] == 0x14]
        replay = player["playerReplay"]
        sample = replay["heldSurvival"] if held is None else held
        authored = save_bytes(replay["state"], player["committedSequence"] + extra_commits, sample, [])
        # Retain the original SKSE and runtime identity with the changed synthetic LP record.
        amended = skse.read_bytes()[:16] + authored[16:]
        copied_ess, copied_skse = (directory / path.name for path in (ess, skse))
        copied_ess.write_bytes(ess.read_bytes())
        copied_skse.write_bytes(amended)
        digest = sha256(amended).hexdigest()
        after.update(ess=str(copied_ess), skse=str(copied_skse))
        after["saveReceipt"]["save"]["skseSha256"] = digest
        reload["transition"]["loadIntent"]["files"]["skse"].update(sha256=digest, bytes=len(amended))

    def test_well_fed_food_distinguishes_credit_and_restoration_from_fresh_state(self):
        observations, captures, reload = self.inputs("well-fed")
        report = self.compare(observations, captures, reload, role="well-fed")
        self.assertTrue(report["supportsDeclaredMealBand"])
        self.assertTrue(report["restorationDistinguishedFromFresh"])
        self.assertGreater(report["exactSavedReplay"]["mealReserveCredit"], 1e-6)
        with self.assertRaisesRegex(ValueError, "declared, measurable Survival band"):
            self.compare(observations, captures, reload, role="hungry")
        observations["survival-fixture-ready"]["response"]["officialSurvivalGlobals"]["enabled"] = 0
        with self.assertRaisesRegex(ValueError, "prepared Survival fixture: the official Survival mode was not observed enabled"):
            self.compare(observations, captures, reload, role="well-fed")

    def test_later_official_relief_does_not_turn_a_hungry_meal_into_surplus(self):
        observations, captures, reload = self.inputs("ambiguous-hungry")
        report = self.compare(observations, captures, reload, role="hungry")
        self.assertEqual(report["capture"]["admittedBand"], "hungry")
        self.assertEqual(report["capture"]["laterOfficial"]["band"], "well-fed")
        self.assertTrue(report["supportsDeclaredMealBand"])
        self.assertAlmostEqual(report["exactSavedReplay"]["mealReserveCredit"], 0.)
        self.assertFalse(report["restorationDistinguishedFromFresh"])

    def test_same_day_refresh_holds_corroborated_hunger_without_changing_the_meal_gate(self):
        observations, captures, reload = self.inputs("ambiguous-hungry")
        paused = observations["lp-committed-paused-apple"]["response"]
        admitted = paused["lastAdmittedMeal"]["survival"]
        latest = {**admitted, "hunger": official(paused, "after meal")["hunger"]}
        with TemporaryDirectory() as temp:
            self.amend_after_save(captures, reload, Path(temp), 1, held=latest)
            report = self.compare(observations, captures, reload, role="hungry")
        exact = report["exactSavedReplay"]
        self.assertEqual(exact["case"], "exact-meal-with-same-day-refresh")
        self.assertEqual(exact["committedCommandsAfterBeforePrefix"], 2)
        self.assertGreater(exact["admittedSurvival"]["hunger"], admitted["wellFedThreshold"])
        self.assertLess(exact["latestSurvival"]["hunger"], admitted["wellFedThreshold"])
        self.assertEqual(exact["mealReserveCredit"], 0.)
        self.assertGreater(exact["reserveIfOppositeMealBand"], exact["afterMealReserve"])
        self.assertTrue(report["supportsDeclaredMealBand"])

    def test_same_day_extra_commit_needs_a_distinct_and_corroborated_held_sample(self):
        for defect in ("uncorroborated", "still-held", "unchanged-official"):
            with self.subTest(defect=defect), TemporaryDirectory() as temp:
                observations, captures, reload = self.inputs("ambiguous-hungry")
                paused = observations["lp-committed-paused-apple"]["response"]
                admitted = paused["lastAdmittedMeal"]["survival"]
                if defect == "unchanged-official":
                    paused["officialSurvivalGlobals"]["hunger"] = 110.
                sample = {**admitted, "hunger": 0.} if defect == "uncorroborated" else admitted
                self.amend_after_save(captures, reload, Path(temp), 1, held=sample)
                report = self.compare(observations, captures, reload, role="hungry")
                self.assertTrue(report["boundedReplay"]["pass"])
                self.assertFalse(report["exactSavedReplay"]["pass"])
                self.assertIn("corroborated same-day refresh", report["exactSavedReplay"]["reason"])
                self.assertFalse(report["supportsDeclaredMealBand"])

    def test_inspectable_but_nonisolated_co_save_is_inconclusive(self):
        observations, captures, reload = self.inputs("well-fed")
        with TemporaryDirectory() as temp:
            self.amend_after_save(captures, reload, Path(temp), 2)
            report = self.compare(observations, captures, reload, role="well-fed")
            self.assertTrue(report["boundedReplay"]["pass"])
            self.assertFalse(report["exactSavedReplay"]["pass"])
            self.assertIn("Co-saves must isolate the meal", report["exactSavedReplay"]["reason"])
            self.assertFalse(report["supportsDeclaredMealBand"])
            self.assertFalse(report["restorationDistinguishedFromFresh"])


if __name__ == "__main__":
    unittest.main()
