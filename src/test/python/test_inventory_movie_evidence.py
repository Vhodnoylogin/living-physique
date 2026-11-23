"""Use the frozen Autotest logger and movie verifier with synthetic UI replies."""

from copy import deepcopy
from hashlib import sha256
import json
import os
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
from threading import RLock
import unittest
from zipfile import ZipFile

from collect_inventory_attempt import collect
from inventory_movie_evidence import ARCHIVE_SHA, ROUTE
from test_collect_inventory_attempt import InventoryFixture, SCENARIO_SHA, declaration, digest, write


SWF = "9225ed93e1589e69f6d5305299e8e6847aaaea1323a3c39ba88360803c3d49a6"
CELL = "0x00032AE7"


def movie(sample, opened, observation=None):
    result = deepcopy(observation or {"menu": {}})
    asset = {"status": "available", "resourcePath": "Interface/InventoryMenu.swf",
             "source": "bethesda-resource-stream", "sha256": SWF, "bytes": 70488,
             "movieUrl": "Interface/InventoryMenu.swf" if opened else None}
    result["providerObservation"] = {
        "contract": "devbench.inventory_menu", "schemaVersion": 1, "phase": "skse_ui_task", "sampleId": sample,
        "worldPaused": opened, "worldCellFormId": CELL, "inventory": {"open": opened, "inputBlocked": False},
        "assetIdentity": asset,
    }
    result["menu"].update(open=opened, worldPaused=opened, sampleId=sample,
                          assetIdentity={"sampleId": sample, "open": opened, **asset})
    return result


def emit(archive, scenario, output):
    if digest(archive) != ARCHIVE_SHA or digest(scenario) != SCENARIO_SHA:
        raise ValueError("Expected exact frozen movie-enabled executor and standalone scenario")
    sys.path.insert(0, str(archive))
    from skyrim_autotest import runner, scenarios
    from skyrim_autotest.inventory_movie import input_action
    from skyrim_autotest.restart_budget import step_identity
    from skyrim_autotest.scenario_evidence import StepReceipt

    class MovieAttempt(InventoryFixture):
        def __init__(self):
            self.sample = 1
            super().__init__(output, declaration(), self.produce)

        def observed(self, opened, original=None):
            self.sample += 1
            return movie(self.sample, opened, original)

        def response(self, step):
            reply = super().response(step)
            action = input_action(step)
            if action is None:
                return reply
            reply["gameplay"]["action"] = action
            reply["beforeObservation"] = self.observed(action != ROUTE[0], reply.get("beforeObservation"))
            if action == ROUTE[1]:
                reply["inputSteps"] = [{"beforeDispatchObservation": self.observed(True),
                                        "after": self.observed(True), "receipt": self.input_receipt}]
            reply["afterObservation"] = self.observed(action != ROUTE[3], reply.get("afterObservation"))
            if action != ROUTE[1]:
                reply["inputReceipt"] = self.input_receipt
            return reply

        def seed(self, log):
            self.state["configuration"] = {"game_edition": "se", "inventory_movie": {"sha256": SWF}}
            self.state["game"], self.state["port"] = self.game, 8930
            self.state["initialWorldTransition"] = {"worldGeneration": 3, "completed": True,
                                                    "afterGame": self.game, "scene": {"cell": {"formId": CELL}}}
            initial = movie(1, False)
            admission = {"runId": self.state["id"], "stage": "before-scenario", "outcome": "schema-compatible",
                         "game": self.game, "port": self.state["port"], "worldGeneration": 3,
                         "assetObservation": initial["providerObservation"], "inventoryMovie": initial["menu"]["assetIdentity"]}
            self.state["inventoryEquipmentCapability"] = admission
            write(output / "result.json", {"id": self.state["id"], "inventoryEquipmentCapability": admission})
            log("tool", tool="inventory_menu", args={"assetIdentity": True}, result=admission["assetObservation"])
            log("inventory-equipment-capability", **admission)

            sources = output / "executor-source"
            sources.mkdir()
            hashes = self.state["executorHashes"] = {}
            with ZipFile(archive) as zipped:
                for member in zipped.namelist():
                    source = Path(member)
                    if source.parent.as_posix() == "skyrim_autotest" and source.suffix in (".py", ".h", ".json"):
                        data = zipped.read(member)
                        (sources / source.name).write_bytes(data)
                        hashes[source.name] = sha256(data).hexdigest()

        def produce(self, fixture, index, step, reply, extras):
            session = type("SyntheticSession", (), {})()
            session.dir, session.state, session.lock = self.root, self.state, RLock()

            def log(kind, **row):
                runner.Session.log(session, kind, **row)

            def raw(observation):
                log("tool", tool="inventory_menu", args={"assetIdentity": True},
                    result=observation["providerObservation"])

            def tap():
                log("tool", tool="input", args=self.input, result=self.input_receipt)

            if index == 0:
                self.seed(log)
            with StepReceipt(session, step_identity("steps", index, step), step) as receipt:
                receipt.attempt = 1
                action = input_action(step)
                if action:
                    raw(reply["beforeObservation"])
                    if action == ROUTE[1]:
                        for move in reply["inputSteps"]:
                            raw(move["beforeDispatchObservation"])
                            tap()
                            raw(move["after"])
                    else:
                        tap()
                    raw(reply["afterObservation"])
                else:
                    for row in extras:
                        log(row["kind"], **{key: value for key, value in row.items() if key != "kind"})
                if not all(scenarios.check(reply, rule) for rule in step.get("assert", [])):
                    raise ValueError("Synthetic reply does not satisfy its declaration: " + step["name"])
                log("tool", tool=step["tool"], args=step["args"], result=reply)
                receipt.received(reply)
                receipt.complete(reply, bool(step.get("assert")))
                self.receipts[step["name"]] = self.root / (receipt.name + ".receipt.json")
            self.state["checks"].append({"name": step["name"], "result": "passed" if step.get("assert") else "observed",
                                         "observation": deepcopy(reply)})

    fixture = MovieAttempt()
    # Use the actual original scenario bytes and hash, including its formatting.
    fixture.scenario_path.write_bytes(scenario.read_bytes())
    fixture.state["scenarioHash"] = SCENARIO_SHA
    fixture.save()
    report = collect(output, fixture.scenario_path, fixture.pairs, executor_archive=archive)
    write(output / "synthetic-report.json", {"synthetic": True, "actualGame": False, "evidence": report})


@unittest.skipUnless(os.environ.get("LP_INVENTORY_MOVIE_ARCHIVE") and os.environ.get("LP_INVENTORY_MOVIE_SCENARIO"),
                     "set the exact reviewed portable archive and standalone scenario")
class InventoryMovieEvidenceTests(unittest.TestCase):
    def test_exact_producer_and_verifier_refuse_unbound_inputs(self):
        archive = Path(os.environ["LP_INVENTORY_MOVIE_ARCHIVE"]).resolve()
        scenario = Path(os.environ["LP_INVENTORY_MOVIE_SCENARIO"]).resolve()
        root = Path(self.enterContext(TemporaryDirectory())) / "run"
        emitted = subprocess.run([sys.executable, "-B", "-X", "utf8", str(Path(__file__).resolve()), "--emit",
                                  str(archive), str(scenario), str(root)], timeout=50, capture_output=True, text=True,
                                 encoding="utf-8")
        self.assertEqual(emitted.returncode, 0, emitted.stdout + emitted.stderr)
        proof = json.loads((root / "synthetic-report.json").read_bytes())["evidence"]["inventoryMovieEvidence"]
        self.assertEqual([a["action"] for a in proof["actions"]], list(ROUTE))
        self.assertEqual([len(a["nativeLines"]) for a in proof["actions"]], [2, 4, 2, 2])
        self.assertEqual([p["sampleId"] for p in proof["pausedNativeSamples"][0]], list(range(3, 11)))
        self.assertEqual(proof["admission"]["sha256"], SWF)
        pairs = {tag: tuple(next(root.glob("*_" + tag + suffix)) for suffix in (".ess", ".skse"))
                 for tag in ("baseline", "fed")}
        journal = root / "steps.jsonl"
        preserved = journal.read_bytes()
        source = root / "executor-source/inventory_movie.py"
        source_bytes = source.read_bytes()
        with self.assertRaisesRegex(ValueError, "require the reviewed portable"):
            collect(root, root / "scenario.json", pairs)
        source.write_bytes(source_bytes + b"\n")
        with self.assertRaisesRegex(ValueError, "Retained executor member differs"):
            collect(root, root / "scenario.json", pairs, executor_archive=archive)
        source.write_bytes(source_bytes)
        for defect in ("admission", "native-before", "tap-before-native", "interrupted-pause"):
            with self.subTest(defect=defect):
                rows = [json.loads(line) for line in preserved.splitlines()]
                meal = proof["actions"][2]
                if defect == "admission":
                    row = rows.pop(proof["admissionLine"] - 1)
                    rows.insert(meal["acceptedLine"] - 1, row)
                elif defect == "native-before":
                    rows[meal["nativeLines"][0] - 1]["scenarioStep"]["requestAttempt"] += 1
                elif defect == "tap-before-native":
                    row = rows.pop(meal["inputLines"][0] - 1)
                    rows.insert(meal["nativeLines"][0] - 1, row)
                else:
                    row = deepcopy(rows[meal["nativeLines"][0] - 1])
                    row["result"]["worldPaused"] = False
                    rows.insert(meal["inputLines"][0], row)
                journal.write_text("".join(json.dumps(row) + "\n" for row in rows), encoding="utf-8")
                with self.assertRaisesRegex(ValueError, "admission must precede|original native Inventory movie result|"
                                                       "input is not between|contradicts the paused action interval"):
                    collect(root, root / "scenario.json", pairs, executor_archive=archive)


if __name__ == "__main__":
    if len(sys.argv) == 5 and sys.argv[1] == "--emit":
        emit(*(Path(value).resolve() for value in sys.argv[2:]))
    else:
        unittest.main()
