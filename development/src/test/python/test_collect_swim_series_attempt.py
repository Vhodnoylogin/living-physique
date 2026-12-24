"""Synthetic full 4b29-shaped series, including LP save and receipt custody."""

from hashlib import sha256
import json
import unittest

from build_swim_series_steps import build
import collect_swim_attempt as attempt
from build_checkpoint_steps import PLAYER
from scenario_receipts import canonical
from swim_morph_storage import EXERCISE_FAT_MORPH, WITNESSES, storage_request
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

    def test_exercise_fat_builder_opts_into_two_owned_storage_reads(self):
        source = {"saveStem": "STATIC", "essSha256": "1" * 64, "skseSha256": "2" * 64}
        for mode in ("standalone", "survival"):
            with self.subTest(mode=mode):
                prior = build("SyntheticWater", source, mode, extended=True)
                plan = build("SyntheticWater", source, mode, exercise_fat=True)
                self.assertNotIn("exerciseFatWitness", prior)
                self.assertEqual(plan["exerciseFatWitness"], EXERCISE_FAT_MORPH)
                self.assertEqual(len(plan["steps"]), len(prior["steps"]) + 2)
                self.assertEqual(plan["minimumRequiredAdmittedSeconds"], 300)
                steps = {step["name"]: step for step in plan["steps"]}
                names = list(steps)
                for name, earlier, later in (("beforeFat", "beforePlayer", "beforeSave"),
                                             ("afterFat", "afterSave", "afterPlayer")):
                    self.assertEqual(names[names.index(name) - 1:names.index(name) + 2], [earlier, name, later])
                    self.assertEqual(steps[name]["args"], storage_request(EXERCISE_FAT_MORPH))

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

    def test_original_control_reads_are_bound_without_allowing_other_papyrus(self):
        journal = self.fixture.journal
        for record in self.records:
            baseline = next(i for i, row in enumerate(journal) if row.get("args", {}).get("requestNonce") == record["baseline"]["nonce"])
            reads = []
            for script, function, types, kind, arguments, value in (
                    ("Game", "IsMovementControlsEnabled", [], "bool", [], True),
                    ("Input", "GetMappedKey", ["string", "int"], "int", [record["control"], 0], record["downRequest"]["key"])):
                reads.extend([
                    {"kind": "tool", "tool": "papyrus", "args": {"action": "describe", "script": script},
                     "result": {"name": script, "globalFunctions": [{"name": function, "native": True, "returnType": kind,
                                                                   "params": [{"type": value} for value in types]}]}},
                    {"kind": "tool", "tool": "papyrus", "args": {"action": "call", "script": script, "function": function,
                                                                "args": arguments, "timeoutMs": 6000},
                     "result": {"called": True, "returnedType": kind, "returned": value}},
                ])
            journal[baseline:baseline] = reads
        self.write_receipts()
        evidence = self.collect()["movementEvidence"]
        self.assertEqual(len(evidence["movementReadLines"]), 8)
        native_map = next(row for row in journal if row.get("args", {}).get("function") == "GetMappedKey")
        native_map["result"]["returned"] = 255
        self.save()
        with self.assertRaisesRegex(ValueError, "Original control readback differs"):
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

    def add_storage_step(self, label, name, value, *, before=None):
        f = self.fixture
        step = {"name": label, "tool": "platform", "args": storage_request(name), "poll": True,
                "assert": [{"path": "morph.value", "min": .002}]}
        anchor = {"ok": True, "sessionId": "synthetic-native-observer", "loadGeneration": 1,
                  "refs": [{"status": "available", "loaded3D": True, "disabled": False, "deleted": False,
                            "identity": {"form": PLAYER["reference"], "runtimeHandle": 85, "loadGeneration": 1}}]}
        result = {"actor": {**PLAYER, "loaded3D": True, "sex": "male", "weight": 50.}, "morph": {"value": value},
                  "incarnation": {"sessionId": anchor["sessionId"], "loadGeneration": 1, "runtimeHandle": 85},
                  "providerObservation": anchor}
        index = next((i for i, row in enumerate(f.scenario["steps"]) if row["name"] == before), len(f.scenario["steps"]))
        line = next((i for i, row in enumerate(f.journal) if before and row.get("name") == "scenario: " + before),
                    len(f.journal))
        f.scenario["steps"].insert(index, step)
        f.state["checks"].insert(index, {"name": label, "result": "passed", "observation": result})
        anchor_tool = {"kind": "tool", "tool": "inspect",
                       "args": {"kind": "world_observer", "refs": [PLAYER["reference"]]}, "result": anchor}
        f.journal[line:line] = [
            {"kind": "phase", "name": "scenario: " + label},
            {**anchor_tool}, {**anchor_tool},
            {"kind": "tool", "tool": "papyrus", "args": {"action": "call", "script": "NiOverride",
             "function": "GetBodyMorph", "args": [{"form": PLAYER["reference"]}, name, "LivingPhysique.Morphs"]},
             "result": {"returned": value}},
            {**anchor_tool}, {"kind": "tool", "tool": "platform", "args": step["args"], "result": result}]

    def add_storage_steps(self):
        for name in WITNESSES:
            self.add_storage_step("applied-" + name, name, .004)
        self.save()
        self.write_receipts()

    def add_fat_steps(self):
        f = self.fixture
        self.add_storage_steps()
        self.add_storage_step("beforeFat", EXERCISE_FAT_MORPH, .15, before="beforeSave")
        self.add_storage_step("afterFat", EXERCISE_FAT_MORPH, .14, before="afterPlayer")
        f.scenario["exerciseFatWitness"] = EXERCISE_FAT_MORPH
        resources = {name: f.pin("resource-" + name.replace("/", "-"), {"testResource": name})
                     for name in attempt.SWIM_RESOURCE_PATHS}
        self.spec["swimResources"] = resources
        f.state["stagedPlugins"] = [{"destination": "C:/synthetic/SKSE/Plugins/LivingPhysique/" + name, "sha256": pin["sha256"]}
                                    for name, pin in resources.items()]
        indices = {step["name"]: index for index, step in enumerate(f.scenario["steps"])}

        def reindex(value):
            if isinstance(value, dict):
                if set(value) == {"section", "index", "name", "argsSha256"}:
                    value["index"] = indices[value["name"]]
                for item in value.values():
                    reindex(item)
            elif isinstance(value, list):
                for item in value:
                    reindex(item)

        for origin in (f.state, f.journal, f.wrappers):
            reindex(origin)
        for key in ("testExtensionPlan", "testExtensionAttempts"):
            f.state[key] = {f'steps:{item["step"]["index"] if key == "testExtensionPlan" else item["evidence"]["step"]["index"]}': item
                            for item in f.state[key].values()}
        self.save()
        self.write_receipts()

    def test_fat_reads_bracket_the_saved_workload_and_pin_staged_resources(self):
        self.add_fat_steps()
        report = self.collect()
        capture = report["capture"]
        self.assertEqual(capture["exerciseFatWitness"], EXERCISE_FAT_MORPH)
        self.assertEqual([row["result"]["morph"]["value"] for row in capture["fatMorphStorage"].values()], [.15, .14])
        self.assertEqual(set(capture["swimResourceSha256"]), set(attempt.SWIM_RESOURCE_PATHS))
        phases = report["checkpointPositions"]
        self.assertLess(phases["beforePlayer"]["resultLine"], phases["beforeFat"]["resultLine"])
        self.assertLess(phases["beforeFat"]["resultLine"], phases["beforeSave"]["resultLine"])
        self.assertLess(phases["afterSave"]["resultLine"], phases["afterFat"]["resultLine"])
        self.assertLess(phases["afterFat"]["resultLine"], phases["afterPlayer"]["resultLine"])
        self.fixture.state["stagedPlugins"][0]["sha256"] = "0" * 64
        self.save()
        with self.assertRaisesRegex(ValueError, "Staged LP settings or profiles differ"):
            self.collect()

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
