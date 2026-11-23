"""Exercise ordered, physical final-evidence custody for a synthetic Inventory run."""

from copy import deepcopy
from hashlib import sha256
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from inventory_run_finish import LOG_NAME, verify_finish
from scenario_receipts import canonical


LOG = (
    "[2026-11-23 12:00:00.000] [LivingPhysique] [info] [Plugin.cpp:135] "
    "Living Physique 0.2.0 loaded for runtime 1-7-104-0\n"
    + "".join(f"[2026-11-23 12:00:0{line}.000] [LivingPhysique] [info] [Runtime.cpp:606] "
              f"Deferred simulation ready: {count} saved actors; player=true, companions=false, otherNPCs=false\n"
              for line, count in enumerate((0, 1, 1), 1))
).encode("utf-8")


class InventoryFinishTests(unittest.TestCase):
    def setUp(self):
        temporary = TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.run = Path(temporary.name)
        self.evidence = self.run / "evidence"
        self.evidence.mkdir()
        game = {"pid": 42, "birth": 123, "path": r"C:\Skyrim\SkyrimSE.exe"}
        loader = {"pid": 41, "birth": 122, "path": r"C:\Skyrim\skse64_loader.exe"}
        operation = {"callerRunId": "synthetic", "operationId": "autotest-operation",
                     "operationRecordId": "boot:operation"}
        key = "boot:p1"
        proof = {"game": game, "loader": loader, "key": key}
        termination = {"kind": "normal_close", "game": game, "exitCode": 0, "exitCodeAvailable": True,
                       "identityVerified": True, "ownQuitRequest": True, "forcedGameStop": False}
        self.result = {"id": "synthetic", "result": "passed", "scenarioResult": "passed", "restored": True,
                       "restoreErrors": [], "collectionComplete": True, "collectionErrors": [],
                       "gameTermination": termination, "outcomes": {"runId": "synthetic", "collection": "complete",
                           "restoration": "restored", "subject": {"status": "completed", "verdict": "passed"},
                           "game": {"status": "normal_close", "code": 0, "faultEvidence": []}}}
        self.state = {**{key: deepcopy(value) for key, value in self.result.items() if key != "outcomes"},
                      "done": True, "game": game, "snapshots": [{"path": "restored.file"}],
                      "configuration": {"skse_logs": r"C:\Skyrim\SKSE"},
                      "seSkseDispatch": {"at": 100, "outcome": "response-observed",
                                         "correlation": {key: operation[key] for key in ("callerRunId", "operationId")}},
                      "launchLineage": {"runId": "synthetic", "status": "admitted",
                                        "intent": {"at": 100, "directory": r"C:\Skyrim"}, "key": key,
                                        "loader": loader, "operation": deepcopy(operation),
                                        "certificate": {"proof": proof, "noRestartOrReplay": True}}}
        self.journal = [
            {"at": 101, "kind": "mo2-launch", "result": {**operation, "key": key, "started": True,
                                                       "applied": True, "processHandleOwned": True}},
            {"at": 102, "kind": "launch-lineage-admitted", "proof": deepcopy(proof), "noLaunchReplay": True},
            {"at": 105, "kind": "tool", "scenarioStep": {"section": "steps"}},
            {"at": 110, "kind": "game-termination-summary", "termination": deepcopy(termination),
             "subjectChecksUnchanged": True},
            {"at": 111, "kind": "evidence-collected", "segment": None, "complete": True, "errors": []},
            {"at": 112, "kind": "restored", "files": 1},
        ]
        self.copy_log()

    def copy_log(self, raw=LOG, mtime=109):
        (self.evidence / LOG_NAME).write_bytes(raw)
        size, checksum = len(raw), sha256(raw).hexdigest()
        manifest = [{"name": LOG_NAME, "source": r"C:\Skyrim\SKSE\LivingPhysique.log", "kind": "skse-log",
                     "mtime": mtime, "fresh": True, "bytes": size, "sha256": checksum, "snapshot": {
                         "mode": "two-pass-verified-prefix", "byteStart": 0, "byteEndExclusive": size,
                         "sourceSizeAtOpen": size, "sourceSizeAfterVerification": size, "sourceSizeAtPathRecheck": size,
                         "prefixSha256": checksum, "tailOutsideSnapshot": False, "fileIdentity": {"device": 1, "inode": 2},
                         "atomicSnapshot": False, "completeRecordBoundaryProven": False}}]
        data = canonical(manifest)
        self.journal[4]["artifacts"] = deepcopy(manifest)
        self.state["finalCollectionCheckpoint"] = {"manifestSha256": sha256(data).hexdigest(),
                                                   "collectionComplete": True, "collectionErrors": []}
        (self.evidence / "manifest.json").write_bytes(data)

    def verify(self):
        (self.run / "state.json").write_bytes(canonical(self.state))
        (self.run / "result.json").write_bytes(canonical(self.result))
        (self.run / "steps.jsonl").write_bytes(b"".join(canonical(row) + b"\n" for row in self.journal))
        return verify_finish(self.run, self.state, self.result, list(enumerate(self.journal, 1)), Path.read_bytes)

    def test_binds_pre_rollback_originals_and_three_ready_rows(self):
        result = self.verify()
        self.assertEqual(result["runId"], "synthetic")
        self.assertEqual((result["terminationLine"], result["collectionLine"], result["restorationLine"]), (4, 5, 6))
        self.assertEqual([row["savedActors"] for row in result["livingPhysiqueLog"]["ready"]], [0, 1, 1])
        self.assertEqual(result["livingPhysiqueLog"]["sha256"], sha256(LOG).hexdigest())

    def test_stale_log_even_when_copy_and_manifest_agree(self):
        self.copy_log(mtime=98)
        with self.assertRaisesRegex(ValueError, "log is stale"):
            self.verify()

    def test_changed_manifest_even_when_its_json_is_equivalent(self):
        with (self.evidence / "manifest.json").open("ab") as output:
            output.write(b"\n")
        with self.assertRaisesRegex(ValueError, "manifest does not match"):
            self.verify()

    def test_unbound_dispatch_receipt(self):
        self.journal[0]["result"]["operationId"] = "unrelated-operation"
        with self.assertRaisesRegex(ValueError, "receipt does not identify"):
            self.verify()

    def test_changed_copy_even_when_manifest_and_journal_agree(self):
        (self.evidence / LOG_NAME).write_bytes(LOG.replace(b"0.2.0", b"0.3.0"))
        with self.assertRaisesRegex(ValueError, "artifact hash differs"):
            self.verify()

    def test_post_rollback_collection_is_rejected(self):
        self.journal[-2], self.journal[-1] = self.journal[-1], self.journal[-2]
        with self.assertRaisesRegex(ValueError, "owned rollback marker"):
            self.verify()

    def test_missing_lp_reload_marker_is_rejected(self):
        self.copy_log(b"\n".join(LOG.splitlines()[:-1]) + b"\n")
        with self.assertRaisesRegex(ValueError, "baseline and fed"):
            self.verify()


if __name__ == "__main__":
    unittest.main()
