"""Offline declaration checks; no fixture, wait, native reader or game is run."""

from copy import deepcopy
from hashlib import sha256
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

import build_swim_idle_steps as builder
from build_checkpoint_steps import PLAYER
from build_player_activity_steps import NATIVE_WAIT_HOURS, NATIVE_WAIT_TOLERANCE_HOURS, STOCK_MORPH_EPSILON


class SwimIdleBuilderTests(unittest.TestCase):
    fixture_day = 100.25

    def setUp(self):
        self.fixture = {"saveStem": "NONPLAYABLE_SYNTHETIC_DRY_TRAINED", "essSha256": "a"*64, "skseSha256": "b"*64}
        self.scenario = builder.build("SyntheticDryCell", self.fixture, self.fixture_day)
        self.steps = {step["name"]: step for step in self.scenario["steps"]}

    def test_only_four_unique_ordinary_waits_can_mutate_the_subject(self):
        steps = self.scenario["steps"]
        self.assertEqual(len(steps), 39)
        self.assertEqual(len(self.steps), len(steps))
        self.assertEqual(self.scenario["fixture"], self.fixture)
        waits = []
        for step in steps:
            tool, args = step["tool"], step["args"]
            self.assertTrue(step["assert"])
            if tool == "platform":
                self.assertIn(args["operation"], ("state.read", "world.read", "input.perform"))
                if args["operation"] == "input.perform":
                    request = args["request"]
                    self.assertEqual(request["action"], "wait_game_hours")
                    self.assertEqual(request["hours"], NATIVE_WAIT_HOURS)
                    self.assertEqual(request["toleranceGameHours"], NATIVE_WAIT_TOLERANCE_HOURS)
                    self.assertFalse(step.get("poll", False))
                    self.assertEqual(step["timeout"], 75)
                    waits.append(request["actionId"])
                elif args["operation"] == "world.read":
                    self.assertIn(args["request"]["quantity"], ("actor-base-weight", "body-morph-storage"))
            elif tool == "inspect":
                self.assertEqual(args, {"kind": "living_physique_actor_v1", "actorFormId": "0x00000014", "readSurvivalGlobals": False})
                self.assertTrue(step["poll"])
            else:
                self.assertEqual(tool, "test-extension")
                self.assertEqual(args, {"extension": "autotest.se-locomotion", "version": "1.0.0", "operation": "player", "request": {}})
        self.assertEqual(waits, list(builder.WAIT_IDS))

    def test_trained_and_below_start_require_the_same_three_real_keyed_morphs(self):
        for positive, prefix in ((True, "trained"), (False, "idle")):
            for morph in builder.WITNESSES:
                step = self.steps[prefix+"-storage-"+morph]
                self.assertEqual(step["args"]["request"], {"quantity": "body-morph-storage", "actor": PLAYER,
                                 "morph": morph, "key": "LivingPhysique.Morphs"})
                [rule] = [rule for rule in step["assert"] if rule["path"] == "morph.value"]
                if positive: self.assertGreater(rule["min"], STOCK_MORPH_EPSILON)
                else: self.assertLess(rule["max"], -STOCK_MORPH_EPSILON)
                self.assertTrue(step["poll"])
        for name, positive in (("trainedPlayer", True), ("trainedAfterStoragePlayer", True),
                               ("idlePlayer", False), ("idleAfterStoragePlayer", False)):
            rules = self.steps[name]["assert"]
            self.assertIn({"path": "pendingReceipts", "equals": 0}, rules)
            self.assertIn({"path": "cached.pendingCommands", "equals": 0}, rules)
            self.assertIn({"path": "admittedMeals", "equals": 0}, rules)
            for index in range(6):
                operator = "min" if positive else "max"
                [bound] = [rule[operator] for rule in rules if rule["path"] == f"cached.conditions.{index}" and operator in rule]
                if positive: self.assertGreater(bound, 0)
                else: self.assertLess(bound, 0)

    def test_each_wait_has_independent_dry_and_calendar_brackets(self):
        names = list(self.steps)
        for index, action_id in enumerate(builder.WAIT_IDS, 1):
            begin, wait, end = (names.index(name) for name in (f"sceneBeforeIdleDay{index}", action_id, f"sceneAfterIdleDay{index}"))
            self.assertLess(begin, wait)
            self.assertLess(wait, end)
            for name in (f"dryBeforeIdleDay{index}", f"dryAfterIdleDay{index}"):
                rules = self.steps[name]["assert"]
                for path in ("result.locomotion.swimming", "result.locomotion.moving", "result.ui.paused",
                             "result.ui.blockingMenu", "result.ui.freezeTime"):
                    self.assertIn({"path": path, "equals": False}, rules)
            rules = self.steps[action_id]["assert"]
            for path in ("wait.completed", "wait.nativeCompleted"):
                self.assertIn({"path": path, "equals": True}, rules)
            self.assertIn({"path": "wait.clockDisagreementGameHours", "max": NATIVE_WAIT_TOLERANCE_HOURS}, rules)
            checkpoint = self.steps[f"idleDay{index}Player"]
            expected = self.fixture_day + index * (1 - NATIVE_WAIT_TOLERANCE_HOURS / 24)
            self.assertIn({"path": "cached.day", "min": expected}, checkpoint["assert"])
            self.assertFalse(any(rule["path"] == "cached.day" and "equals" in rule for rule in checkpoint["assert"]))

    def test_missing_or_unsafe_pins_are_refused_and_inputs_are_unchanged(self):
        original = deepcopy(self.fixture)
        builder.build("SyntheticDryCell", self.fixture, self.fixture_day)
        self.assertEqual(self.fixture, original)
        for field, value in (("saveStem", "../foreign"), ("essSha256", "A"*64), ("skseSha256", "")):
            bad = {**self.fixture, field: value}
            with self.subTest(field=field), self.assertRaises(ValueError): builder.build("SyntheticDryCell", bad, self.fixture_day)
        for cell in ("", "../Somewhere", "VRPlayroom01"):
            with self.subTest(cell=cell), self.assertRaises(ValueError): builder.build(cell, self.fixture, self.fixture_day)
        for day in (None, True, -1, float("inf")):
            with self.subTest(day=day), self.assertRaises(ValueError): builder.build("SyntheticDryCell", self.fixture, day)

    def test_cli_does_not_overwrite_an_existing_output(self):
        with tempfile.TemporaryDirectory(prefix="lp-idle-builder-") as directory:
            root = Path(directory)
            descriptor, output = root/"fixture.json", root/"idle.scenario.json"
            descriptor.write_text(json.dumps({"cell": "SyntheticDryCell", "fixture": self.fixture, "fixtureDay": self.fixture_day}),
                                  encoding="utf-8")
            argv = ["build_swim_idle_steps.py", "--fixture", str(descriptor), "--output", str(output)]
            with patch.object(sys, "argv", argv): builder.main()
            self.assertEqual(json.loads(output.read_text(encoding="utf-8")), self.scenario)
            original = output.read_bytes()
            with patch.object(sys, "argv", argv), self.assertRaises(FileExistsError): builder.main()
            self.assertEqual(output.read_bytes(), original)

    @unittest.skipUnless(os.environ.get("LP_SWIM_IDLE_EXECUTOR"), "explicit exact 4b29 executor required")
    def test_exact_pinned_executor_validates_scope_and_all_four_native_waits(self):
        root = Path(os.environ["LP_SWIM_IDLE_EXECUTOR"])
        pins = {"scenarios.py": "537c38e105eb3bf999c053f5ac2189f27bbfe3d051ac8cacefa62ee8344e4426",
                "game_wait.py": "bf8948cc27a4ad072b6efb3b7a88263834f4b8759da5a90e3a9d12e3cf9e7127"}
        for name, expected in pins.items():
            self.assertEqual(sha256((root/"skyrim_autotest"/name).read_bytes()).hexdigest(), expected)
        script = ("import json,sys;sys.path.insert(0,sys.argv[1]);"
                  "from skyrim_autotest import scenarios,game_wait;"
                  "subject=json.load(sys.stdin);scenarios.validate(subject);"
                  "print(json.dumps(game_wait.planned_hours(subject)))")
        result = subprocess.run([sys.executable, "-c", script, str(root)], input=json.dumps(self.scenario),
                                text=True, capture_output=True, timeout=15)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(json.loads(result.stdout), [24, 24, 24, 24])


if __name__ == "__main__": unittest.main()
