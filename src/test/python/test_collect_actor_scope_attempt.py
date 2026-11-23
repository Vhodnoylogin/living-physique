from hashlib import sha256
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from actor_scope_guarded_evidence import BASIS, bootstrap_admission, guarded_read, verify_initial_world_progress
from actor_scope_matrix import ROLES, configurations
from actor_scope_workload import receipt_scenario
from collect_actor_scope_attempt import checked_rows, startup_from_log, verify_staged_resources
from scenario_receipts import canonical
from test_compare_actor_scope import FIXTURE, STOCK


def tool(name, args, result, context):
    return {"at": 1., "kind": "tool", "tool": name, "args": args, "result": result, "scenarioStep": context}


class ActorScopeAttemptTests(unittest.TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.expected = {role: {"sex": "male", "response": "ArmsFore", "unchanged": "LegsThigh",
                                "trained": .02, "conditions": [.02] * 6} for role in ROLES}
        self.fixture = {**FIXTURE, "cellEditorId": "SyntheticCell", "fixture": {
            "saveStem": "SyntheticActorScope", "essSha256": "a" * 64, "skseSha256": "b" * 64}}
        self.selected = {"player": False, "companion": True, "npc": False}
        self.scenario = receipt_scenario(self.fixture, "scope-010", self.expected, self.selected)
        self.state = {"id": "SYNTHETIC", "scenario": self.scenario, "checks": []}
        self.journal = []
        for index, step in enumerate(self.scenario["steps"]):
            self.record(index, step)

    def record(self, index, step):
        name, kind, args = (step[key] for key in ("name", "tool", "args"))
        self.journal.append({"kind": "phase", "name": "scenario: " + name})
        receipt = f"{index+1:032x}"
        context = {"receiptId": receipt, "section": "steps", "index": index, "requestAttempt": 1}
        result = {"stage": name}
        if kind == "platform":
            role = name.split("-", 1)[0]
            actor = self.fixture["actors"][role]
            handle = ROLES.index(role) + 1
            incarnation = {"sessionId": "synthetic-session", "loadGeneration": 1, "runtimeHandle": handle}
            anchor = {"ok": True, "sessionId": "synthetic-session", "loadGeneration": 1, "refs": [{
                "status": "available", "loaded3D": True, "disabled": False, "deleted": False,
                "identity": {"form": actor["reference"], "runtimeHandle": handle, "loadGeneration": 1}}]}
            read = tool("inspect", {"kind": "world_observer", "refs": [actor["reference"]]}, anchor, context)
            morph = tool("papyrus", {"action": "call", "script": "NiOverride", "function": "GetBodyMorph",
                         "args": [{"form": actor["reference"]}, args["request"]["morph"], "LivingPhysique.Morphs"]},
                         {"returned": .02}, context)
            self.journal.extend([read, read, morph, read])
            result = {"actor": {**actor, "sex": "male", "loaded3D": True}, "incarnation": incarnation,
                      "providerObservation": anchor, "morph": {"value": .02}}
        self.journal.append(tool(kind, args, result, context))
        self.state["checks"].append({"name": name, "result": "passed", "observation": result})
        reply = self.root / f"step-{index:03d}.json"
        reply.write_bytes(canonical(result))
        path = self.root / f"scenario-step-steps-{index:03d}-{receipt}.receipt.json"
        path.write_bytes(canonical({"contract": "scenario-step-receipt/1", "schemaVersion": 1, "receiptId": receipt,
            "runId": "SYNTHETIC", "tool": kind, "status": "passed", "requestAttempts": 1,
            "step": {"section": "steps", "index": index, "name": name, "argsSha256": sha256(canonical(args)).hexdigest()},
            "stepSha256": sha256(canonical(step)).hexdigest(),
            "response": {"file": reply.name, "sha256": sha256(reply.read_bytes()).hexdigest()}}))

    def collect_rows(self):
        return checked_rows(self.root, self.state, list(enumerate(self.journal, 1)), Path.read_bytes,
                            self.fixture, self.expected)

    def test_receipt_scenarios_keep_all_eight_independent_cases(self):
        for case, _, selected in configurations(STOCK):
            scenario = receipt_scenario(self.fixture, case, self.expected, selected)
            workload = [step for step in scenario["steps"] if step["tool"] == "papyrus"]
            self.assertEqual([step["assert"][-1]["equals"] for step in workload], list(selected.values()))
            self.assertTrue(all(step["args"]["kind"] == "living_physique_actor_v1"
                                for step in scenario["steps"] if step["name"].endswith("-lp")))
            self.assertTrue(all("poll" not in step for step in workload))
        with self.assertRaisesRegex(ValueError, "pinned ESS/SKSE"):
            receipt_scenario({**self.fixture, "fixture": {}}, "scope-010", self.expected, self.selected)

    def test_accepts_original_results_from_all_roles(self):
        rows, receipts, first = self.collect_rows()
        self.assertEqual((len(rows), len(receipts), first), (27, 27, 1))

    def test_rejects_missing_native_npc_storage_read(self):
        self.journal = [row for row in self.journal if not (row.get("args", {}).get("function") == "GetBodyMorph" and
                        row["args"]["args"][0]["form"] == self.fixture["actors"]["npc"]["reference"])]
        with self.assertRaisesRegex(ValueError, "original storage VM read"):
            self.collect_rows()

    def test_rejects_duplicate_activity_even_with_accepted_receipt(self):
        i = next(i for i, row in enumerate(self.journal) if row.get("args", {}).get("function") == "SubmitActivityFor")
        self.journal.insert(i, {**self.journal[i], "result": {"returned": True}})
        with self.assertRaisesRegex(ValueError, "Unexpected Papyrus call"):
            self.collect_rows()

    def test_rejects_changed_settings_and_stale_startup_log(self):
        state = {"stagedPlugins": [{"destination": "C:/overwrite/SKSE/Plugins/LivingPhysique/settings.json", "sha256": "1"}]}
        verify_staged_resources(state, {"settings.json": "1"})
        with self.assertRaisesRegex(ValueError, "Staged LP"):
            verify_staged_resources(state, {"settings.json": "2"})
        evidence = self.root / "evidence"
        evidence.mkdir()
        log = b"[info] Deferred simulation ready: 0 saved actors; player=false, companions=true, otherNPCs=false\n"
        (evidence / "LivingPhysique.log").write_bytes(log)
        manifest = evidence / "manifest.json"
        manifest.write_text(json.dumps([{"name": "LivingPhysique.log", "kind": "skse-log", "fresh": True,
                                        "bytes": len(log), "sha256": sha256(log).hexdigest(), "mtime": 10}]))
        state.update(collectionComplete=True, launchIntents={"game": {"at": 10}},
                     finalCollectionCheckpoint={"manifestSha256": sha256(manifest.read_bytes()).hexdigest()})
        def original(path, limit=None):
            return path.read_bytes()

        self.assertIn("0 saved actors", startup_from_log(self.root, state, original))
        state["launchIntents"]["game"]["at"] = 12
        with self.assertRaisesRegex(ValueError, "stale"):
            startup_from_log(self.root, state, original)


class GuardedActorScopeTests(unittest.TestCase):
    def setUp(self):
        self.game = {"pid": 42, "birth": 100, "path": "C:/Synthetic/SkyrimSE.exe"}
        self.state = {"id": "synthetic-scope", "game": self.game, "port": 8732,
                      "initialWorldTransition": {"cursor": 9}}
        self.context = {"receiptId": "c" * 32, "section": "steps", "index": 3, "requestAttempt": 2}
        self.args = {"kind": "living_physique_actor_v1", "actorFormId": "0x00000014", "readSurvivalGlobals": False}
        self.admission = "a" * 64
        self.guard = {"kind": "platform-current-world-validated", "game": self.game, "port": 8732,
                      "generation": 1, "cursor": 9, "basis": BASIS}
        checkpoint = {"transitionKey": "initialWorldTransition", "game": self.game, "port": 8732,
                      "worldGeneration": 1, "cursor": 9}
        self.phase = []
        for attempt in (1, 2):
            context = {**self.context, "requestAttempt": attempt}
            reply = {"available": attempt == 2}
            wire = {**tool("inspect", self.args, reply, context), "clientRequestId": str(attempt) * 32}
            marker = {"kind": "inspect-dependency-observed", "kindName": self.args["kind"],
                      "admissionSha256": self.admission, "requestSha256": sha256(canonical(self.args)).hexdigest(),
                      "replySha256": sha256(canonical(reply)).hexdigest(), "before": checkpoint, "after": checkpoint}
            self.phase.extend({**row, "scenarioStep": context} for row in (self.guard, wire, self.guard, marker))

    def test_final_poll_uses_two_original_independent_guarded_replies(self):
        ids = set()
        guarded_read(list(enumerate(self.phase, 1)), self.state, self.args, self.context, 6, self.admission, ids)
        self.assertEqual(ids, {"1" * 32, "2" * 32})
        with self.assertRaisesRegex(ValueError, "final guarded poll"):
            guarded_read(list(enumerate(self.phase, 1)), self.state, self.args, self.context, 2, self.admission, set())

    def test_rejects_spliced_marker_and_reused_admission_request(self):
        with self.assertRaisesRegex(ValueError, "original request"):
            guarded_read(list(enumerate(self.phase, 1)), self.state, self.args, self.context, 6,
                         self.admission, {"1" * 32})
        self.phase[7]["replySha256"] = self.phase[3]["replySha256"]
        with self.assertRaisesRegex(ValueError, "original request"):
            guarded_read(list(enumerate(self.phase, 1)), self.state, self.args, self.context, 6, self.admission, set())

    def test_initial_fixture_event_stream_cannot_change_endpoint(self):
        journal = [(1, {"kind": "owned-save-lifecycle-envelope", "port": self.state["port"] + 1})]
        with patch("collect_survival_meal_attempt.verify_fixture", return_value={"initialLifecycleLines": [1]}):
            with self.assertRaisesRegex(ValueError, "fixture event stream changed its native endpoint"):
                bootstrap_admission(Path("."), self.state, journal, 2, {}, (), {}, Path.read_bytes)

    def test_world_guards_reconcile_original_cursor_progress_and_reject_load(self):
        event = {"seq": 9, "topic": "menu", "data": {"name": "HUD Menu", "opening": True}}
        rows = [(1, {"kind": "initial-world-completed", "transition": {"cursor": 8}}),
                (2, {"kind": "owned-save-lifecycle-envelope", "transitionKey": "initialWorldTransition",
                     "runId": "synthetic-scope", "game": self.game, "port": 8732, "loadOrdinal": None,
                     "restartOrdinal": None, "cursorRequested": 8, "envelope": {"events": [event], "headSeq": 9}}),
                (3, self.guard)]
        verify_initial_world_progress(self.state, rows, 3)
        event.update(topic="lifecycle", data={"event": "preLoadGame"})
        with self.assertRaisesRegex(ValueError, "crossed a load"):
            verify_initial_world_progress(self.state, rows, 3)

    def test_world_guards_reject_regressing_producer_head_and_detached_state_cursor(self):
        prefix = {"kind": "owned-save-lifecycle-envelope", "transitionKey": "initialWorldTransition",
                  "runId": self.state["id"], "game": self.game, "port": self.state["port"],
                  "loadOrdinal": None, "restartOrdinal": None, "cursorRequested": 9}
        rows = [(1, {"kind": "initial-world-completed", "transition": {"cursor": 9}}),
                (2, {**prefix, "envelope": {"events": [], "headSeq": 10}}),
                (3, {**prefix, "envelope": {"events": [], "headSeq": 9}}),
                (4, self.guard)]
        with self.assertRaisesRegex(ValueError, "producer event head regressed"):
            verify_initial_world_progress(self.state, rows, 4)
        self.state["initialWorldTransition"]["cursor"] = 10
        with self.assertRaisesRegex(ValueError, "Terminal actor scope cursor"):
            verify_initial_world_progress(self.state, [rows[0], rows[2], rows[3]], 4)


if __name__ == "__main__":
    unittest.main()
