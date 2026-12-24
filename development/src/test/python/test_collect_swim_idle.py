"""Exercise the complete LP idle collector on a recorded-shape, non-playable attempt."""

from hashlib import sha256
import json
import os
from pathlib import Path
import tempfile
import unittest
from zipfile import ZipFile

from build_checkpoint_steps import PLAYER
from build_swim_idle_steps import WAIT_IDS, build
from collect_swim_idle import collect
from collect_swim_movement import PROVIDER
from scenario_receipts import canonical
from test_swim_idle_wait_evidence import CELL


def write(path, value):
    path.parent.mkdir(parents=True, exist_ok=True)
    raw = value if isinstance(value, bytes) else canonical(value)
    path.write_bytes(raw)
    return sha256(raw).hexdigest()


def tool(name, args, result):
    return {"kind": "tool", "tool": name, "args": args, "result": result}


@unittest.skipUnless(os.environ.get("LP_SWIM_IDLE_ARCHIVE"), "explicit exact 4b29 archive required")
class CollectSwimIdleTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory(prefix="lp-dry-idle-custody-")
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name)
        self.archive = Path(os.environ["LP_SWIM_IDLE_ARCHIVE"])
        self.ess, self.skse = (self.root / ("StaticDry." + ext) for ext in ("ess", "skse"))
        fixture = {"saveStem": "StaticDry", "essSha256": write(self.ess, b"TESV_SAVEGAME marker"),
                   "skseSha256": write(self.skse, b"SKSE marker")}
        self.scenario = build("StaticDryCell", fixture, 100.25)
        self.day = 100.27
        self.cell = {"editorId": self.scenario["cell"], "formId": CELL}
        self.game = {"pid": 1234, "birth": 4321, "path": "C:/test/SkyrimSE.exe"}
        self.world = {"runId": "SYNTHETIC-dry-idle", "game": self.game, "worldGeneration": 1, "port": 8930}
        self.modules, modules, self.observer = {}, {}, self.root / "AutotestSELocomotionObserver.dll"
        self.observer_sha = write(self.observer, b"not a DLL")
        for name in ("devbench.dll", "livingphysique.dll", "livingphysiquereadbackse.dll"):
            path = self.modules[name] = self.root / name
            modules[name] = {"path": str(path), "sha256": write(path, b"source marker"), "fileIdentity": {"size": "13"},
                             "basis": "unique loaded module path and stable disk image"}
        schema = {"type": "object"}
        schema_hash = sha256(canonical(schema)).hexdigest()
        config = {"living_physique_actor_v1": {"inputSchemaSha256": schema_hash,
                   "modules": {name: row["sha256"] for name, row in modules.items()}}}
        admission = {"context": {"game": self.game, "port": 8930, "worldGeneration": 1,
                                 "policySha256": sha256(canonical(config)).hexdigest()},
                     "providers": {"living_physique_actor_v1": {"inputSchemaSha256": schema_hash, "inputSchema": schema}},
                     "modules": modules}
        receipt = {"queued": True, "name": fixture["saveStem"]}
        scene = self.scene()
        transition = {"completed": True, "beforeGame": self.game, "afterGame": self.game, "mode": "fixture",
                      "worldGeneration": 1, "scene": scene, "events": [
                          {"topic": "lifecycle", "data": {"event": name}} for name in ("preLoadGame", "postLoadGame")]}
        intent = {"game": self.game, "fixture": fixture, "requestAttempted": True, "acknowledged": True, "receipt": receipt}
        self.state = {"id": self.world["runId"], "game": self.game, "ownedWorldGeneration": 1, "port": 8930, "gameEdition": "se",
                      "scenario": self.scenario, "fixture": fixture, "configuration": {"inspect_dependencies": config},
                      "initialFixtureLoadIntent": intent, "initialWorldTransition": transition, "gameWaitAttempts": {},
                      "inspectDependencyAdmission": admission, "readinessApi": {"contract": "official-menu-blockedBy"},
                      "gameplayBootstrap": {"completed": True, "loadedFixture": True, "cell": self.cell["editorId"], "scene": scene},
                      "checks": [], "executorHashes": {}, "stagedPlugins": []}
        self.journal = [tool("game", {"action": "load", "name": fixture["saveStem"]}, receipt),
                        {"kind": "gameplay-cell-transition-skipped", "cell": self.cell["editorId"]},
                        {"kind": "initial-world-completed", "transition": transition},
                        {"kind": "inspect-dependencies-admitted", **admission}]
        with ZipFile(self.archive) as package:
            for name in package.namelist():
                if name.startswith("skyrim_autotest/") and name.count("/") == 1 and Path(name).suffix in {".py", ".h", ".json"}:
                    short = Path(name).name
                    self.state["executorHashes"][short] = write(self.root / "executor-source" / short, package.read(name))
        for index, step in enumerate(self.scenario["steps"]):
            self.record(index, step)
        self.save()

    def scene(self):
        return {"playerLoaded": True, "cell": self.cell, "daysPassed": self.day, "gameHour": 6.}

    def record(self, index, step):
        name, kind, args = (step[key] for key in ("name", "tool", "args"))
        identity = {"section": "steps", "index": index, "name": name, "argsSha256": sha256(canonical(args)).hexdigest()}
        receipt = f"{index+1:032x}"
        context = {"receiptId": receipt, "section": "steps", "index": index, "requestAttempt": 1}
        prefix = []
        if kind == "test-extension":
            sample = {"sequence": index + 1, "producerMonotonicNs": (index + 1) * 1_000_000_000, "requestNonce": receipt}
            result = {"protocol": "player-locomotion/1", "runtimeVersion": "1.7.104.0", "available": True, "sample": sample,
                      "process": {"pid": self.game["pid"], "createdFileTime100ns": self.game["birth"]},
                      "player": {"formId": PLAYER["reference"], "baseFormId": PLAYER["base"], "loaded3D": True, "runtimeHandle": 85},
                      "cell": {"formId": CELL, "worldspaceFormId": "0x00000000"},
                      "locomotion": {"moving": False, "swimming": False},
                      "ui": {"paused": False, "blockingMenu": False, "freezeTime": False}}
            evidence = {"provider": {"identifier": PROVIDER, "module": {"sha256": self.observer_sha},
                        "sample": {"game": self.game, "worldGeneration": 1, "epoch": 1,
                                   "sequence": sample["sequence"], "clock": sample["producerMonotonicNs"]}}}
            raw = {"extension": args["extension"], "result": result, "evidence": evidence}
            prefix = [tool("inspect", {"kind": PROVIDER, "requestNonce": receipt}, result),
                      {"kind": "test-extension-returned", "extension": raw["extension"], "evidence": evidence}]
        else:
            if name.startswith("scene"):
                raw = {"scene": self.scene(), "world": {"ready": True}}
                prefix = [tool("inspect", {"kind": "scene"}, raw["scene"])]
            elif name in WAIT_IDS:
                prefix, raw = self.record_wait(index, identity, args)
            elif "-storage-" in name:
                actor = {**PLAYER, "sex": "male", "loaded3D": True}
                value = -.008 if name.startswith("idle") else .004
                incarnation = {"sessionId": "synthetic-observer", "loadGeneration": 1, "runtimeHandle": 85}
                anchor = {"ok": True, "sessionId": incarnation["sessionId"], "loadGeneration": 1,
                          "refs": [{"status": "available", "loaded3D": True, "disabled": False, "deleted": False,
                                    "identity": {"form": PLAYER["reference"], "runtimeHandle": 85, "loadGeneration": 1}}]}
                read = tool("inspect", {"kind": "world_observer", "refs": [PLAYER["reference"]]}, anchor)
                read_morph = tool("papyrus", {"action": "call", "script": "NiOverride", "function": "GetBodyMorph",
                                  "args": [{"form": PLAYER["reference"]}, args["request"]["morph"], "LivingPhysique.Morphs"]},
                                  {"returned": value})
                prefix = [read, read, read_morph, read]
                raw = {"actor": actor, "morph": {"value": value}, "incarnation": incarnation, "providerObservation": anchor}
            else:
                raw = {"phaseMarker": name}
            prefix.append(tool(kind, args, raw))
        self.journal.append({"kind": "phase", "name": "scenario: " + name})
        self.journal.extend({**row, "scenarioStep": context} for row in prefix)
        self.state["checks"].append({"name": name, "result": "passed", "observation": raw})
        response_path = self.root / f"step-{index:03d}.json"
        pins = {"file": response_path.name, "sha256": write(response_path, raw)}
        write(self.root / f"scenario-step-steps-{index:03d}-{receipt}.receipt.json",
              {"receiptId": receipt, "contract": "scenario-step-receipt/1", "schemaVersion": 1, "runId": self.state["id"],
               "step": identity, "stepSha256": sha256(canonical(step)).hexdigest(), "tool": kind,
               "status": "passed", "requestAttempts": 1, "response": pins})

    def record_wait(self, index, identity, args):
        action = args["request"]["actionId"]
        command = "scenario-" + sha256(canonical(identity)).hexdigest()
        before_scene = self.scene()
        self.day += 1.
        after_scene = self.scene()
        before, after = ({"daysPassed": scene["daysPassed"], "gameHour": 6., "cellFormId": CELL,
                          "requestedAtMonotonic": index * 10. + offset, "receivedAtMonotonic": index * 10. + offset + .1}
                         for scene, offset in ((before_scene, 0), (after_scene, 2)))
        completion = {"completed": True, "hours": 24}
        wait = {"completed": True, "nativeCompleted": True, "requestedGameHours": 24, "elapsedGameHours": 24.,
                "toleranceGameHours": .1, "clockDisagreementGameHours": 0., "before": before, "after": after}
        intent = {"commandId": command, "actionId": action, "world": self.world, "phase": "scenario: " + action,
                  "request": args["request"], "before": before, "status": "intent"}
        self.state["gameWaitAttempts"][action] = {**intent, "status": "verified", "reasonCode": "elapsed-time-observed",
                                                 "receipt": completion, "observation": wait}
        menu = tool("menu", {"action": "list"}, {"messageBoxOpen": False, "openMenus": ["HUD Menu"], "blockedBy": [],
                                                "menuObservationContract": "official-menu-blockedBy"})
        rows = [tool("inspect", {"kind": "scene"}, before_scene), menu, {"kind": "game-wait-intent", **intent},
                tool("wait", {"hours": 24}, completion), tool("inspect", {"kind": "scene"}, after_scene), menu,
                {"kind": "game-wait-outcome", "actionId": action, "status": "verified", "reasonCode": "elapsed-time-observed",
                 "requestedGameHours": 24, "elapsedGameHours": 24.}]
        return rows, {"wait": wait, "evidence": {**self.world, "actionId": action, "commandId": command}}

    def save(self):
        write(self.root / "state.json", self.state)
        write(self.root / "steps.jsonl", b"\n".join(canonical(row) for row in self.journal) + b"\n")

    def collect(self):
        return collect(self.root, self.ess, self.skse, self.modules, self.observer, self.archive)

    def test_collects_four_waits_and_six_signed_storage_reads(self):
        capture = self.collect()
        self.assertEqual(len(capture["stepReceipts"]), 39)
        self.assertEqual(list(capture["waitEvidence"]), list(WAIT_IDS))
        self.assertEqual(capture["trainedStorage"]["ArmsFore"]["result"]["morph"]["value"], .004)
        self.assertEqual(capture["idleStorage"]["ArmsFore"]["result"]["morph"]["value"], -.008)

    def test_refuses_console_transfer_after_loaded_fixture(self):
        self.journal.insert(1, tool("console", {"action": "exec", "command": "coc StaticDryCell"}, {}))
        self.save()
        with self.assertRaisesRegex(ValueError, "replaced by a cell transfer"):
            self.collect()
