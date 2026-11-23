"""Synthetic full 4b29-shaped series, including LP save and receipt custody."""

from hashlib import sha256
import json
import unittest

import collect_swim_attempt as attempt
from build_checkpoint_steps import PLAYER
from scenario_receipts import canonical
from swim_morph_storage import WITNESSES, storage_request
from swim_save_evidence import CELL_SAVE_BASIS
import test_collect_fenced_swim as fenced_fixtures


class SwimSeriesAttemptTests(unittest.TestCase):
    def setUp(self):
        self.case = fenced_fixtures.FencedSwimTests()
        self.case.setUp()
        self.addCleanup(self.case.doCleanups)
        self.records = fenced_fixtures.make_fenced_series(self.case)
        self.fixture = f = self.case.fixture
        self.root = f.root
        self.spec = self.case.attempt.spec
        cell = {"editorId": "SyntheticWater", "formId": "0x000032AE"}
        for label, result in self.case.attempt.results.items():
            if label.startswith("scene"):
                result["scene"]["cell"].update(cell)
        for label in ("before", "after"):
            self.case.attempt.source_steps[label + "Player"]["args"]["kind"] = "living_physique_actor_v1"
            save = self.case.attempt.results[label + "Save"]["save"]
            save.update(cell=cell, basis=CELL_SAVE_BASIS)
            record = f.state["ownedSaves"]["lp-swim-" + label]
            record.update(cell=cell, sourceGame=f.state["game"], sourceWorldGeneration=3, completionBasis=CELL_SAVE_BASIS)
            for extension in ("ess", "skse"):
                record["files"][extension]["bytes"] = (f.root / (save["stem"] + "." + extension)).stat().st_size
        self.spec["lpDll"] = f.pin("LivingPhysique.dll", b"Synthetic LP image")
        self.spec["lpReaderDll"] = f.pin("LivingPhysiqueReadbackSE.dll", b"Synthetic reader image")
        files = {"devbench.dll": f.spec["devbenchDll"], "livingphysique.dll": self.spec["lpDll"],
                 "livingphysiquereadbackse.dll": self.spec["lpReaderDll"]}
        schema = {"type": "object", "properties": {"kind": {"const": "living_physique_actor_v1"}}}
        schema_sha = sha256(canonical(schema)).hexdigest()
        dependencies = {"living_physique_actor_v1": {"inputSchemaSha256": schema_sha,
                        "modules": {name: file["sha256"] for name, file in files.items()}}}
        f.state["configuration"]["inspect_dependencies"] = dependencies
        f.state["inspectDependencyAdmission"] = admission = {
            "context": {"game": f.state["game"], "port": f.state["port"], "worldGeneration": 3,
                        "policySha256": sha256(canonical(dependencies)).hexdigest()},
            "providers": {"living_physique_actor_v1": {"inputSchema": schema, "inputSchemaSha256": schema_sha}},
            "modules": {name: {"sha256": file["sha256"], "path": "C:/synthetic/" + name,
                               "fileIdentity": {"size": str((self.root / file["path"]).stat().st_size)},
                               "basis": "unique loaded module path and stable disk image"} for name, file in files.items()}}
        f.journal.insert(0, {"kind": "inspect-dependencies-admitted", **admission})
        self.spec["minimumRequiredAdmittedSeconds"] = 3.
        self.receipts = {}
        self.save()
        self.write_receipts()

    def save(self):
        f = self.fixture
        self.case.save_series()
        by_name = {step["name"]: i for i, step in enumerate(f.scenario["steps"])}
        for label in self.case.attempt.results:
            self.spec[label]["stepIndex"] = by_name[label]
        f.pin("attempt.json", self.spec)

    def write_receipts(self):
        f = self.fixture
        contexts = {}
        for index, (step, check) in enumerate(zip(f.scenario["steps"], f.state["checks"], strict=True)):
            name = step["name"]
            receipt = f"{index+1:032x}"
            context = {"receiptId": receipt, "section": "steps", "index": index, "requestAttempt": 1}
            contexts[name] = context
            response = f.pin(f"step-{index:03d}.json", check["observation"])
            self.receipts[name] = f.pin(f"scenario-step-steps-{index:03d}-{receipt}.receipt.json", {
                "schemaVersion": 1, "contract": "scenario-step-receipt/1", "receiptId": receipt,
                "runId": f.state["id"], "status": "passed", "requestAttempts": 1, "tool": step["tool"],
                "step": {"section": "steps", "index": index, "name": name,
                         "argsSha256": sha256(canonical(step["args"])).hexdigest()},
                "stepSha256": sha256(canonical(step)).hexdigest(),
                "response": {"file": response["path"], "sha256": response["sha256"]}})
        context = None
        for row in f.journal:
            if row.get("kind") == "phase":
                name = row["name"].removeprefix("scenario: ")
                context = contexts.get(name)
                if context:
                    row["scenarioStep"] = {**context, "requestAttempt": 0}
            elif row.get("kind") != "inspect-dependencies-admitted" and context:
                row["scenarioStep"] = dict(context)
        self.save()

    def collect(self):
        return attempt.collect(self.root / "attempt.json")

    def test_series_binds_each_hold_to_original_receipt_and_keeps_floor_separate(self):
        report = self.collect()
        self.assertEqual(len(report["acceptedStepReceipts"]), 12)
        self.assertEqual(report["capture"]["minimumRequiredAdmittedSeconds"], 3.)
        self.assertEqual(report["movementEvidence"]["minimumEligibleSeconds"], 0)
        self.assertAlmostEqual(report["movementEvidence"]["maximumEligibleSeconds"], 9.8)
        self.assertLess(report["checkpointPositions"]["workout1"]["resultLine"],
                        report["checkpointPositions"]["workout2"]["phaseLine"])

    def test_declared_admission_floor_cannot_be_lowered_after_capture(self):
        self.fixture.scenario["minimumRequiredAdmittedSeconds"] = 4
        self.save()
        with self.assertRaisesRegex(ValueError, "floor differs from the original swim declaration"):
            self.collect()
        self.spec["minimumRequiredAdmittedSeconds"] = 4.
        self.write_receipts()
        self.assertEqual(self.collect()["capture"]["minimumRequiredAdmittedSeconds"], 4)

    def test_final_response_must_equal_original_receipt_bytes(self):
        hold_name = self.fixture.scenario["steps"][self.case.workout_index + 1]["name"]
        path = self.root / self.receipts[hold_name]["path"]
        receipt = json.loads(path.read_bytes())
        receipt["response"]["sha256"] = "f" * 64
        path.write_text(json.dumps(receipt), encoding="utf-8")
        with self.assertRaisesRegex(ValueError, "Response digest"):
            self.collect()

    def test_a_valid_hidden_input_from_another_attempt_cannot_satisfy_hold(self):
        edge = next(row for row in self.case.series_blocks[1] if row.get("tool") == "input" and row["args"]["action"] == "down")
        edge["scenarioStep"]["requestAttempt"] = 2
        self.save()
        with self.assertRaisesRegex(ValueError, "witness belongs to another scenario request attempt"):
            self.collect()

    def test_explicitly_retained_game_load_between_workouts_is_rejected(self):
        boundary = next(i for i, row in enumerate(self.fixture.journal) if row is self.case.series_blocks[1][0])
        self.fixture.journal.insert(boundary, {"kind": "tool", "tool": "game", "args": {"action": "load"}, "result": {"queued": True}})
        self.save()
        with self.assertRaisesRegex(ValueError, "Unlisted native game operation"):
            self.collect()

    def test_wrong_image_admission_even_with_same_step_receipts_is_rejected(self):
        self.fixture.state["inspectDependencyAdmission"]["modules"]["livingphysique.dll"]["sha256"] = "c" * 64
        self.save()
        with self.assertRaisesRegex(ValueError, "does not match the original module pin"):
            self.collect()

    def switch_to_survival(self):
        self.fixture.scenario["nutritionMode"] = "survival"
        for label, hunger in (("beforePlayer", 110.), ("afterPlayer", 140.)):
            self.case.attempt.source_steps[label]["args"]["readSurvivalGlobals"] = True
            result = self.case.attempt.results[label]
            result.update(nutritionMode=2, officialSurvivalGlobals={
                "providerLoaded": True, "enabled": 1., "hunger": hunger, "maximum": 1000., "stage1": 80.})
            result["cached"]["nutritionSource"] = 2
        self.save()
        self.write_receipts()

    def test_survival_series_keeps_two_original_official_hunger_readbacks(self):
        self.switch_to_survival()
        capture = self.collect()["capture"]
        self.assertEqual(capture["nutritionMode"], "survival")
        self.assertEqual(capture["before"]["player"]["officialSurvivalGlobals"]["hunger"], 110.)
        self.assertEqual(capture["after"]["player"]["officialSurvivalGlobals"]["hunger"], 140.)

    def test_survival_series_refuses_official_calibration_change(self):
        self.switch_to_survival()
        self.case.attempt.results["afterPlayer"]["officialSurvivalGlobals"]["stage1"] = 90.
        self.save()
        self.write_receipts()
        with self.assertRaisesRegex(ValueError, "Survival calibration changed"):
            self.collect()

    def add_storage_steps(self):
        f = self.fixture
        for name in WITNESSES:
            step = {"name": "applied-" + name, "tool": "platform", "args": storage_request(name), "poll": True,
                    "assert": [{"path": "morph.value", "min": .002}]}
            anchor = {"ok": True, "sessionId": "synthetic-native-observer", "loadGeneration": 1,
                      "refs": [{"status": "available", "loaded3D": True, "disabled": False, "deleted": False,
                                "identity": {"form": PLAYER["reference"], "runtimeHandle": 85, "loadGeneration": 1}}]}
            result = {"actor": {**PLAYER, "loaded3D": True, "sex": "male"}, "morph": {"value": .004},
                      "incarnation": {"sessionId": anchor["sessionId"], "loadGeneration": 1, "runtimeHandle": 85},
                      "providerObservation": anchor}
            f.scenario["steps"].append(step)
            f.state["checks"].append({"name": step["name"], "result": "passed", "observation": result})
            f.journal.append({"kind": "phase", "name": "scenario: " + step["name"]})
            anchor_tool = {"kind": "tool", "tool": "inspect",
                           "args": {"kind": "world_observer", "refs": [PLAYER["reference"]]}, "result": anchor}
            f.journal.extend([{**anchor_tool}, {**anchor_tool},
                              {"kind": "tool", "tool": "papyrus", "args": {"action": "call", "script": "NiOverride",
                               "function": "GetBodyMorph", "args": [{"form": PLAYER["reference"]}, name,
                                                                  "LivingPhysique.Morphs"]}, "result": {"returned": .004}},
                              {**anchor_tool},
                              {"kind": "tool", "tool": "platform", "args": step["args"], "result": result}])
        self.save()
        self.write_receipts()

    def test_retains_actual_post_workout_racemenu_values_and_request_attempts(self):
        self.add_storage_steps()
        report = self.collect()
        self.assertEqual(len(report["acceptedStepReceipts"]), 15)
        self.assertEqual(set(report["capture"]["appliedMorphStorage"]), set(WITNESSES))
        self.assertTrue(all(row["result"]["morph"]["value"] == .004 for row in report["capture"]["appliedMorphStorage"].values()))

    def test_refuses_storage_value_with_native_response_from_an_earlier_poll(self):
        self.add_storage_steps()
        vm = next(row for row in self.fixture.journal if row.get("tool") == "papyrus")
        vm["scenarioStep"]["requestAttempt"] = 0
        self.save()
        with self.assertRaisesRegex(ValueError, "Missing original storage VM read"):
            self.collect()

    def test_refuses_native_morph_setter_during_any_storage_poll(self):
        self.add_storage_steps()
        index = next(i for i, row in enumerate(self.fixture.journal) if row.get("tool") == "papyrus")
        self.fixture.journal.insert(index, {"kind": "tool", "tool": "papyrus", "args": {
            "action": "call", "script": "NiOverride", "function": "SetBodyMorph"}})
        self.save()
        with self.assertRaisesRegex(ValueError, "Unlisted Papyrus operation"):
            self.collect()
