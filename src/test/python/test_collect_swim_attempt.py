"""Original-shaped synthetic journal/file pairs; never a Skyrim result."""
from copy import deepcopy
from hashlib import sha256
import json
from pathlib import Path
import unittest

import collect_swim_attempt as attempt
import collect_swim_movement as movement
import test_collect_swim_movement as movement_fixtures


class SwimAttemptTests(unittest.TestCase):
    def setUp(self):
        self.fixture = movement_fixtures.SwimMovementTests()
        self.fixture.setUp()
        self.addCleanup(self.fixture.doCleanups)
        self.root = self.fixture.root
        self.build()

    def build(self):
        f = self.fixture
        old = f.state["scenarioHash"]
        old_steps = deepcopy(f.scenario["steps"])
        old_checks = {check["name"]: check for check in f.state["checks"]}
        starts = [i for i, row in enumerate(f.journal) if row["kind"] == "test-extension-intent"]
        chunks = [f.journal[start:end] for start, end in zip(starts, starts[1:]+[len(f.journal)])]
        self.results, self.source_steps, self.blocks = {}, {}, {}
        cells = {"formId": "0x000032AE"}
        for label, day, x in (("sceneBefore", 10., 0.), ("sceneSwimStart", 10.0001, 0.),
                              ("sceneSwimEnd", 10.0012, 40.), ("sceneAfter", 10.002, 40.)):
            self.results[label] = {"world": {"ready": True}, "scene": {"playerLoaded": True,
                "cell": deepcopy(cells), "position": [x, 0., 0.], "daysPassed": day}, "menus": {"openMenus": ["HUD Menu"]}}
            self.source_steps[label] = {"name": label, "tool": "platform", "args": {"operation": "state.read"},
                                       "assert": [{"path": "world.ready", "equals": True}]}
        for key, revision, day, conditions in (("before", 1, 10., [0.]*6), ("after", 2, 10.0015, [.001]*6)):
            self.results[key+"Player"] = {"contract": "living_physique.actor_readback", "schemaVersion": 1,
                "actorFormId": "0x00000014", "session": 8, "available": True, "ready": True, "hasState": True,
                "admissionActive": True, "worldPaused": False, "inventoryOpen": False, "nutritionMode": 1,
                "admittedMeals": 0, "pendingReceipts": 0, "cached": {"baseFormId": "0x00000007", "incarnation": 9,
                    "revision": revision, "day": day, "nutritionDay": day, "nutritionSource": 1,
                    "reserve": .1, "pendingCommands": 0, "conditions": conditions}}
            self.source_steps[key+"Player"] = {"name": key+"Player", "tool": "inspect", "args": deepcopy(attempt.PLAYER_ARGS),
                                              "assert": [{"path": "ready", "equals": True}]}
            stem = "Autotest_synthetic_owned_run_lp_swim_"+key
            ess = f.pin(stem+".ess", b"TESV_SAVEGAME"+key.encode())
            skse = f.pin(stem+".skse", b"SKSE"+key.encode())
            self.results[key+"Save"] = {"save": {"completed": True, "ownedByAttempt": True, "stem": stem,
                "essSha256": ess["sha256"], "skseSha256": skse["sha256"], "basis": attempt.SAVE_BASIS}}
            self.source_steps[key+"Save"] = {"name": key+"Save", "tool": "platform", "args": {
                "operation": "input.perform", "request": {"action": "save_game", "saveTag": "lp-swim-"+key,
                "scope": "owned-disposable-profile"}}, "assert": [{"path": "save.completed", "equals": True},
                                                               {"path": "save.ownedByAttempt", "equals": True}]}
            f.state.setdefault("ownedSaves", {})["lp-swim-"+key] = {"completed": True, "ownedByAttempt": True,
                "requestedStem": stem, "stem": stem, "eventCursor": 11 if key == "before" else 12,
                "completionBasis": attempt.SAVE_BASIS, "files": {"ess": {"sha256": ess["sha256"]}, "skse": {"sha256": skse["sha256"]}}}
        old_labels = {"outerBefore": 0, "workout": 1, "outerAfter": 2}
        steps = [old_steps[old_labels[label]] if label in old_labels else self.source_steps[label] for label in attempt.ORDER]
        f.scenario = {"schemaVersion": 1, "cell": "SyntheticWater", "steps": steps}
        f.state["scenario"] = f.scenario
        f.journal = []
        for label, step in zip(attempt.ORDER, steps):
            block = [{"kind": "phase", "name": "scenario: "+step["name"], "deadline": 2000.}]
            if label in old_labels:
                block.extend(chunks[old_labels[label]])
            else:
                result = self.results[label]
                if label.startswith("scene"):
                    block.append({"kind": "tool", "tool": "inspect", "args": {"kind": "scene"}, "result": result["scene"]})
                if label.endswith("Save"):
                    block.append({"kind": "tool", "tool": "game", "args": {"action": "save", "name": result["save"]["stem"]},
                                  "result": {"queued": True}})
                block.append({"kind": "tool", "tool": step["tool"], "args": step["args"], "result": result})
            self.blocks[label] = block
            f.journal.extend(block)
        for index, row in enumerate(f.journal): row["at"] = 1000.+index/100
        f.state["checks"] = [old_checks[step["name"]] if label in old_labels else {
            "name": step["name"], "result": "passed", "observation": self.results[label]}
            for label, step in zip(attempt.ORDER, steps)]
        by_name = {step["name"]: index for index, step in enumerate(steps)}

        def remap(value):
            if isinstance(value, dict):
                if set(value) == {"section", "index", "name", "argsSha256"}: value["index"] = by_name[value["name"]]
                for key, item in value.items():
                    if key == "scenarioSha256" and item == old: value[key] = "scenario-pending"
                    else: remap(item)
            elif isinstance(value, list):
                for item in value: remap(item)
        for value in (f.state, f.journal, f.wrappers): remap(value)
        for key in ("testExtensionPlan", "testExtensionAttempts"):
            values = list(f.state[key].values())
            f.state[key] = {f'steps:{value["step"]["index"] if key == "testExtensionPlan" else value["evidence"]["step"]["index"]}':value
                            for value in values}
        self.spec = {"schemaVersion": 1}
        for key in ("before", "after"):
            stem = self.results[key+"Save"]["save"]["stem"]
            for ext in ("ess", "skse"):
                path = self.root/(stem+"."+ext)
                self.spec[key+ext.title()] = {"path": path.name, "sha256": sha256(path.read_bytes()).hexdigest()}
        self.save()

    def save(self):
        f = self.fixture
        new_pin = f.pin("scenario.json", f.scenario)
        old = f.state["scenarioHash"]
        def rehash(value):
            if isinstance(value, dict):
                for key, item in value.items():
                    if key == "scenarioSha256" and item in (old, "scenario-pending"): value[key] = new_pin["sha256"]
                    else: rehash(item)
            elif isinstance(value, list):
                for item in value: rehash(item)
        for value in (f.state, f.journal, f.wrappers): rehash(value)
        f.state["scenarioHash"], f.spec["scenario"] = new_pin["sha256"], new_pin
        f.save()
        self.spec["movementManifest"] = {"path": "collect.json", "sha256": sha256((self.root/"collect.json").read_bytes()).hexdigest()}
        for label, result in self.results.items():
            self.spec[label] = {**f.pin(label+".json", result), "stepIndex": attempt.ORDER.index(label)}
        f.pin("attempt.json", self.spec)

    def collect(self): return attempt.collect(self.root/"attempt.json")

    def test_full_original_attempt_is_linked_and_publishes_existing_comparator_capture(self):
        report = self.collect()
        self.assertFalse(report["numericSwimComparisonRun"])
        self.assertEqual(report["capture"]["before"]["player"], self.results["beforePlayer"])
        self.assertEqual(len(report["selectedOriginalToolRows"]), 8)
        self.assertEqual(len(report["originalJournalRows"]), len(self.fixture.journal))
        capture = attempt.publish(report, self.root/"checked-attempt.json", self.root/"capture.json")
        self.assertEqual(set(capture["scenes"]), {"before", "swimStart", "swimEnd", "after"})
        self.assertEqual(capture["movement"]["maximumEligibleSeconds"], 6.)
        self.assertEqual(capture["movement"]["evidenceSha256"], sha256((self.root/"checked-attempt.json").read_bytes()).hexdigest())

    def test_cache_session_incarnation_and_queue_readback_are_checked(self):
        for key, value in (("session", 9), ("incarnation", 10), ("revision", 1), ("pendingReceipts", 1)):
            saved = deepcopy(self.results["afterPlayer"])
            target = self.results["afterPlayer"] if key in ("session", "pendingReceipts") else self.results["afterPlayer"]["cached"]
            target[key] = value
            self.save()
            with self.subTest(key=key), self.assertRaises(ValueError): self.collect()
            self.results["afterPlayer"].clear(); self.results["afterPlayer"].update(saved)

    def test_standalone_reader_is_supported_but_mixed_kinds_and_survival_reads_are_refused(self):
        self.source_steps["beforePlayer"]["args"]["kind"] = "living_physique_actor_v1"
        self.source_steps["afterPlayer"]["args"]["kind"] = "living_physique_actor_v1"
        self.save()
        self.assertEqual(self.collect()["lpReaderKind"], "living_physique_actor_v1")
        self.source_steps["afterPlayer"]["args"]["kind"] = "living_physique_actor"
        self.save()
        with self.assertRaisesRegex(ValueError, "reader kind changed"): self.collect()
        self.source_steps["afterPlayer"]["args"]["kind"] = "living_physique_actor_v1"
        self.source_steps["beforePlayer"]["args"]["readSurvivalGlobals"] = True
        self.save()
        with self.assertRaisesRegex(ValueError, "exact paused-capable"): self.collect()

    def test_wrong_cell_or_calendar_day_cannot_be_spliced_into_the_attempt(self):
        scene = self.results["sceneSwimEnd"]["scene"]
        scene["cell"]["formId"] = "0x00000001"
        self.save()
        with self.assertRaises(ValueError): self.collect()
        scene["cell"]["formId"], scene["daysPassed"] = "0x000032AE", 11.
        self.save()
        with self.assertRaises(ValueError): self.collect()

    def test_native_calendar_and_save_requests_are_required_in_the_original_phase(self):
        original = list(self.fixture.journal)
        for tool in ("game", "inspect"):
            self.fixture.journal = [row for row in original if not (row.get("kind") == "tool" and row.get("tool") == tool and
                                   (tool == "game" or row.get("args") == {"kind": "scene"}))]
            self.save()
            with self.subTest(tool=tool), self.assertRaises(ValueError): self.collect()

    def test_before_cache_phase_outside_outer_bracket_is_refused(self):
        block = self.blocks["beforePlayer"]
        self.fixture.journal = block+[row for row in self.fixture.journal if all(row is not item for item in block)]
        self.save()
        with self.assertRaisesRegex(ValueError, "Journal phases"): self.collect()

    def test_duplicate_matching_tool_or_phase_is_refused(self):
        original = list(self.fixture.journal)
        for kind in ("tool", "phase"):
            row = next(row for row in self.blocks["beforePlayer"] if row["kind"] == kind)
            index = next(index for index, item in enumerate(original) if item is row)
            self.fixture.journal = original[:index]+[deepcopy(row)]+original[index:]
            self.save()
            with self.subTest(kind=kind), self.assertRaises(ValueError): self.collect()

    def test_observe_only_or_uncompleted_check_is_refused(self):
        self.source_steps["beforeSave"]["assert"] = []
        self.save()
        with self.assertRaisesRegex(ValueError, "asserted"): self.collect()

    def test_changed_save_bytes_or_unowned_record_is_refused(self):
        path = self.root/self.spec["afterSkse"]["path"]
        raw = path.read_bytes(); path.write_bytes(raw+b"changed")
        with self.assertRaisesRegex(ValueError, "Changed attempt input"): self.collect()
        path.write_bytes(raw)
        self.fixture.state["ownedSaves"]["lp-swim-after"]["ownedByAttempt"] = False
        self.save()
        with self.assertRaisesRegex(ValueError, "Owned save state"): self.collect()

    def test_mismatched_save_receipt_and_pair_reuse_are_refused(self):
        original = self.results["afterSave"]["save"]["essSha256"]
        self.results["afterSave"]["save"]["essSha256"] = "a"*64
        self.save()
        with self.assertRaises(ValueError): self.collect()
        self.results["afterSave"]["save"]["essSha256"] = original
        self.spec["afterEss"] = self.spec["beforeEss"]
        self.save()
        with self.assertRaises(ValueError): self.collect()

    def test_publication_cannot_replace_sources_or_accept_a_changed_original(self):
        report = self.collect()
        path = self.root/"state.json"
        data = path.read_bytes()
        with self.assertRaises(ValueError): attempt.publish(report, path, self.root/"capture.json")
        self.assertEqual(path.read_bytes(), data)
        path.write_bytes(data+b"\n")
        with self.assertRaisesRegex(ValueError, "changed before"): attempt.publish(report, self.root/"checked.json", self.root/"capture.json")
        self.assertFalse((self.root/"checked.json").exists())


if __name__ == "__main__": unittest.main()
