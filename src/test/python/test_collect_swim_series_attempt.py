"""Synthetic full 4b29-shaped series, including LP save and receipt custody."""

from hashlib import sha256
import json
import unittest

import collect_swim_attempt as attempt
from scenario_receipts import canonical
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
