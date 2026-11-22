"""Synthetic original run artifacts only; no game or provider is executed."""
from copy import deepcopy
from hashlib import sha256
import ast
import hashlib
import json
import ntpath
import os
from pathlib import Path
import stat
import tempfile
import time
from types import SimpleNamespace
import unittest

import collect_swim_movement as movement


GAME = {"pid": 94, "birth": 123456, "path": "C:/synthetic/SkyrimSE.exe"}
NAMES = ("LP locomotion outer before", "LP locomotion workout window", "LP locomotion outer after")


class SwimMovementTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory(prefix="lp-swim-original-synthetic-")
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name)
        self.fixture()

    def pin(self, name, data):
        if not isinstance(data, bytes): data = json.dumps(data, indent=2).encode("utf-8")
        (self.root/name).write_bytes(data)
        return {"path": name, "sha256": sha256(data).hexdigest()}

    def fixture(self, tick=1.):
        dll = b"synthetic native image; never loaded"
        schema = {"type": "object", "additionalProperties": False, "required": ["kind", "action"],
                  "properties": {"kind": {"const": movement.PROVIDER}, "action": {"enum": ["snapshot", "capabilities"]},
                      "timeoutMs": {"type": "integer", "minimum": 100, "maximum": 3000},
                      "requestNonce": {"type": "string", "pattern": "^[0-9a-f]{32}$"}}}
        export = {"kind": "devbench-inspect", "provider": movement.PROVIDER, "providerVersion": "1.0.0",
                  "providerModule": {"basename": "AutotestSELocomotionObserver.dll", "sha256": sha256(dll).hexdigest()},
                  "inputSchema": schema, "inputs": [], "responseContract": "owned-snapshot-v2", "resultTypes": {}}
        self.observer = {"abiVersion": 1, "id": movement.EXTENSION, "version": "1.0.0", "editions": ["se"],
                         "exports": {"player": export}}
        observer_pin = self.pin("observer.json", self.observer)
        self.spec = {"schemaVersion": 1, "maximumProducerGapSeconds": .75,
                     "producer": {"revision": movement.METADATA_BASIS},
                     "producerArchive": self.pin("producer.zip", b"synthetic package; not execution evidence"),
                     "observerManifest": observer_pin, "observerDll": self.pin("Observer.dll", dll),
                     "settings": self.pin("settings.json", {"schema": 1, "tickSeconds": tick})}
        self.scenario = {"schemaVersion": 1, "cell": "SyntheticWater", "steps": []}
        for index, name in enumerate(NAMES):
            args = {"extension": movement.EXTENSION, "version": "1.0.0", "operation": "player", "request": {}}
            if index == 1: args["sampling"] = {"samples": 3, "intervalSeconds": .5}
            self.scenario["steps"].append({"name": name, "tool": "test-extension", "args": args, "timeout": 10,
                                          "assert": [{"path": "result.protocol" if index != 1 else "result.complete",
                                                      "equals": "player-locomotion/1" if index != 1 else True}]})
        self.spec["scenario"] = self.pin("scenario.json", self.scenario)
        self.state = {"id": "synthetic-owned-run", "gameEdition": "se", "game": deepcopy(GAME),
                      "configuration": {"test_extensions": [observer_pin]}, "scenario": self.scenario,
                      "scenarioHash": self.spec["scenario"]["sha256"], "checks": [],
                      "testExtensionPlan": {}, "testExtensionAttempts": {}}
        identity = {"extension": movement.EXTENSION, "version": "1.0.0", "operation": "player", "abiVersion": 1}
        self.wrappers, self.journal = {}, []
        self.raws = []
        sequence = 0

        def observation(clock, x, active):
            nonlocal sequence
            sequence += 1
            raw = {"schemaVersion": 2, "contract": "owned-snapshot-v2", "provider": movement.PROVIDER,
                   "providerVersion": "1.0.0", "ok": True, "available": True, "readOnly": True, "lifecycleEpoch": 7,
                   "process": {"identityAvailable": True, "pid": GAME["pid"], "createdFileTime100ns": GAME["birth"]},
                   "protocol": "player-locomotion/1", "edition": "se", "runtimeVersion": "1.7.104.0",
                   "units": "skyrim_engine_units", "player": {"formId": "0x00000014", "baseFormId": "0x00000007",
                       "runtimeHandle": 85, "loaded3D": True, "position": [x, 0., 0.]},
                   "cell": {"formId": "0x000032AE", "worldspaceFormId": "0x00000000"},
                   "locomotion": {"swimming": True, "moving": active},
                   "ui": {"paused": False, "blockingMenu": False, "freezeTime": False},
                   "sample": {"lifecycleEpoch": 7, "sequence": sequence, "producerMonotonicNs": clock,
                              "clock": "steady_clock", "phase": "skse_main_thread_task", "requestNonce": f"{sequence:032x}"}}
            cursor = {"game": deepcopy(GAME), "session": f'{GAME["pid"]}:{GAME["birth"]}', "worldGeneration": 3,
                      "sequence": sequence, "epoch": 7, "clock": clock, "clockId": "steady_clock"}
            self.raws.append(raw)
            return raw, cursor

        for index, label in enumerate(("outerBefore", "workout", "outerAfter")):
            step = self.scenario["steps"][index]
            step_id = {"section": "steps", "index": index, "name": step["name"], "argsSha256": movement.canonical(step["args"])}
            evidence = {"runId": self.state["id"], "scenarioSha256": self.state["scenarioHash"],
                        "phase": "scenario: "+step["name"], "gameEdition": "se", "game": deepcopy(GAME),
                        "worldGeneration": 3, "step": step_id, "manifestSha256": observer_pin["sha256"]}
            self.journal.append({"at": 1000., "kind": "test-extension-intent", "extension": identity,
                                 "evidence": deepcopy(evidence)})
            provider = {"identifier": movement.PROVIDER, "version": "1.0.0",
                        "module": {"path": "C:/synthetic/AutotestSELocomotionObserver.dll", "sha256": sha256(dll).hexdigest(),
                                   "fileIdentity": {"device": "1", "inode": "2", "size": str(len(dll)), "mtimeNs": "123456"},
                                   "basis": "unique loaded module path and stable disk image"},
                        "inputSchemaSha256": movement.canonical(schema)}
            evidence["provider"] = provider
            times = [(6_000_000_000, 0.), (6_500_000_000, 20.), (7_000_000_000, 40.)] if index == 1 else [
                (5_000_000_000, 0.) if index == 0 else (8_000_000_000, 40.)]
            rows = []
            for ordinal, (clock, x) in enumerate(times, 1):
                raw, cursor = observation(clock, x, index == 1)
                self.journal.append({"at": 1001., "kind": "tool", "tool": "inspect", "args": {
                    "kind": movement.PROVIDER, "action": "snapshot", "timeoutMs": 1000,
                    "requestNonce": raw["sample"]["requestNonce"]}, "result": raw})
                if index == 1:
                    host_start = 100_000_000_000+ordinal*500_000_000
                    row = {"result": raw, "sample": cursor, "requestedAtMonotonicNs": host_start,
                           "receivedAtMonotonicNs": host_start+10_000_000}
                    rows.append(row)
                    self.journal.append({"at": 1002., "kind": "test-extension-series-sample", "runId": self.state["id"],
                        "step": step_id, "provider": movement.PROVIDER, "sampleNumber": ordinal,
                        "requestNonce": raw["sample"]["requestNonce"], "sample": cursor,
                        "requestedAtMonotonicNs": row["requestedAtMonotonicNs"], "receivedAtMonotonicNs": row["receivedAtMonotonicNs"]})
                else:
                    provider["sample"] = cursor
                    result = raw
            if index == 1:
                result = {"samples": rows, "count": len(rows), "complete": True, "producerSpanNs": 1_000_000_000,
                          "maximumProducerGapNs": 500_000_000}
            wrapper = {"extension": identity, "result": result, "evidence": {**evidence, "elapsedMs": 1200 if index == 1 else 20}}
            self.wrappers[label] = wrapper
            self.journal.append({"at": 1003., "kind": "test-extension-returned", "extension": identity, "evidence": wrapper["evidence"]})
            self.state["checks"].append({"name": step["name"], "result": "passed", "observation": wrapper})
            self.state["testExtensionPlan"][f"steps:{index}"] = {**identity, "step": step_id, "manifestSha256": observer_pin["sha256"], "export": export}
            self.state["testExtensionAttempts"][f"steps:{index}"] = {"status": "returned", "extension": identity, "evidence": evidence}
        self.save()

    def save(self):
        for label, wrapper in self.wrappers.items(): self.spec[label] = self.pin(label+".json", wrapper)
        self.spec["runState"] = self.pin("state.json", self.state)
        self.spec["journal"] = self.pin("steps.jsonl", ("\n".join(json.dumps(row) for row in self.journal)+"\n").encode())
        self.pin("collect.json", self.spec)

    def collect(self):
        return movement.collect(self.root/"collect.json")

    def test_valid_raw_custody_and_actual_outer_time_produce_compatible_envelope(self):
        report = self.collect()
        self.assertEqual(report["minimumEligibleSeconds"], 0)
        self.assertEqual(report["outerProducerSeconds"], 3.)
        self.assertEqual(report["maximumEligibleSeconds"], 6.)
        self.assertEqual(len(report["positiveSamplePairs"]), 2)
        self.assertEqual(len(report["originalJournalRows"]), 14)
        self.assertFalse(report["uninterruptedSwimmingProven"])
        self.assertFalse(report["gameQualified"])
        envelope = movement.publish(report, self.root/"checked.json", self.root/"movement.json")
        self.assertEqual(set(envelope), {"evidencePath", "evidenceSha256", "minimumEligibleSeconds", "maximumEligibleSeconds"})
        self.assertEqual(envelope["evidenceSha256"], sha256((self.root/"checked.json").read_bytes()).hexdigest())

    def test_configured_sampler_allowance_does_not_use_nominal_series_duration_or_host_offset(self):
        self.fixture(tick=2.)
        report = self.collect()
        self.assertEqual(report["maximumEligibleSeconds"], 9.)
        self.assertEqual(report["leftEdgeSamplerAllowanceSeconds"], 6.)

    def test_missing_or_duplicated_raw_row_or_acceptance_marker_is_refused(self):
        original = deepcopy(self.journal)
        for kind in ("tool", "test-extension-series-sample"):
            for duplicate in (False, True):
                self.journal = deepcopy(original)
                index = next(i for i, row in enumerate(self.journal) if row["kind"] == kind and
                             (kind != "tool" or row["args"]["requestNonce"] == f"{2:032x}"))
                if duplicate: self.journal.insert(index, deepcopy(self.journal[index]))
                else: self.journal.pop(index)
                self.save()
                with self.subTest(kind=kind, duplicate=duplicate), self.assertRaises(ValueError): self.collect()

    def test_process_world_handle_cell_and_epoch_must_match_all_samples(self):
        for kind in ("process", "world", "handle", "cell", "epoch"):
            self.fixture()
            raw = self.raws[2]
            if kind == "process": raw["process"]["pid"] += 1
            if kind == "world": self.wrappers["workout"]["result"]["samples"][1]["sample"]["worldGeneration"] += 1
            if kind == "handle": raw["player"]["runtimeHandle"] += 1
            if kind == "cell": raw["cell"]["formId"] = "0x00000001"
            if kind == "epoch": raw["sample"]["lifecycleEpoch"] += 1
            self.save()
            with self.subTest(kind=kind), self.assertRaises(ValueError): self.collect()

    def test_stationary_dry_or_unbounded_displacements_do_not_prove_positive_sampled_motion(self):
        for kind in ("stationary", "dry", "not-moving", "teleport", "vertical-teleport"):
            self.fixture()
            for index, raw in enumerate(self.raws[1:4]):
                if kind == "stationary": raw["player"]["position"] = [0., 0., 0.]
                if kind == "dry": raw["locomotion"]["swimming"] = False
                if kind == "not-moving": raw["locomotion"]["moving"] = False
                if kind == "teleport": raw["player"]["position"] = [index*1e6, 0., 0.]
                if kind == "vertical-teleport": raw["player"]["position"][2] = index*1e6
            self.save()
            with self.subTest(kind=kind), self.assertRaisesRegex(ValueError, "No nearby"): self.collect()

    def test_blocked_frozen_paused_unavailable_and_nonfinite_samples_are_refused(self):
        for kind in ("paused", "blockingMenu", "freezeTime", "available", "nan"):
            self.fixture()
            if kind in ("paused", "blockingMenu", "freezeTime"): self.raws[2]["ui"][kind] = True
            elif kind == "available": self.raws[2]["available"] = False
            else: self.raws[2]["player"]["position"][0] = float("nan")
            self.save()
            with self.subTest(kind=kind), self.assertRaises(ValueError): self.collect()

    def test_raw_order_and_json_scalar_types_are_not_coerced(self):
        for kind in ("order", "cursor-bool", "raw-bool"):
            self.fixture()
            if kind == "order":
                rows = [i for i, row in enumerate(self.journal) if row["kind"] == "tool"]
                self.journal[rows[1]], self.journal[rows[2]] = self.journal[rows[2]], self.journal[rows[1]]
            if kind == "cursor-bool": self.wrappers["outerBefore"]["evidence"]["provider"]["sample"]["sequence"] = True
            if kind == "raw-bool":
                row = next(row for row in self.journal if row["kind"] == "tool")
                row["result"] = deepcopy(row["result"])
                row["result"]["available"] = 1
            self.save()
            with self.subTest(kind=kind), self.assertRaises(ValueError): self.collect()

    def test_module_file_identity_size_uses_exact_decimal_string_contract(self):
        for size in ("035", "-1", "NaN", 35, True, "9"*41, "0"):
            self.fixture()
            self.wrappers["workout"]["evidence"]["provider"]["module"]["fileIdentity"]["size"] = size
            self.save()
            with self.subTest(size=size), self.assertRaisesRegex(ValueError, "module or input-schema"): self.collect()

    @unittest.skipUnless(os.environ.get("LP_AUTOTEST_SOURCE"), "explicit pinned Autotest source required")
    def test_exact_archived_module_metadata_emitter_is_accepted(self):
        source = Path(os.environ["LP_AUTOTEST_SOURCE"])/"skyrim_autotest"
        expected = {"native14_live.py": "b11b514586f9854758669516477e7df5a187437a416e9a850a1d9ab82a34008e",
                    "inspect_extension.py": "80be7e86b26f3578352bcd8dee7f2f0a124d9bae236b2097cb87cc53c850fba8"}
        namespace = {"hashlib": hashlib, "os": os, "stat": stat, "time": time, "ntpath": ntpath}
        selections = {"native14_live.py": {"Native14LiveError", "_error", "_remaining", "_stamp", "_hash_image"},
                      "inspect_extension.py": {"_module"}}
        # Execute only the exact pinned emitter/helper bodies. Native loaded-image
        # enumeration is the sole fake; the disk file/stamps/hash are real.
        for filename, names in selections.items():
            raw = (source/filename).read_bytes()
            self.assertEqual(sha256(raw).hexdigest(), expected[filename])
            tree = ast.parse(raw.decode("utf-8"), filename=filename)
            nodes = [node for node in tree.body if isinstance(node, (ast.FunctionDef, ast.ClassDef)) and node.name in names]
            self.assertEqual({node.name for node in nodes}, names)
            exec(compile(ast.Module(body=nodes, type_ignores=[]), filename, "exec"), namespace)
        loaded = self.root/"AutotestSELocomotionObserver.dll"
        loaded.write_bytes((self.root/"Observer.dll").read_bytes())
        namespace["native"] = SimpleNamespace(modules=lambda game: [str(loaded)])
        metadata = namespace["_module"](SimpleNamespace(end=time.monotonic()+10), GAME,
            self.observer["exports"]["player"]["providerModule"])
        self.assertNotIn("bytes", metadata)
        self.assertEqual(metadata["fileIdentity"]["size"], str(loaded.stat().st_size))
        for wrapper in self.wrappers.values(): wrapper["evidence"]["provider"]["module"] = deepcopy(metadata)
        self.save()
        self.assertTrue(self.collect()["pass"])

    def test_incomplete_series_wrong_cadence_gap_and_replayed_cursor_are_refused(self):
        for kind in ("partial", "span", "gap", "replay", "nonce"):
            self.fixture()
            series = self.wrappers["workout"]["result"]
            if kind == "partial": series["complete"] = False
            if kind == "span": series["producerSpanNs"] += 1
            if kind == "gap": self.spec["maximumProducerGapSeconds"] = .3
            if kind == "replay": series["samples"][1]["sample"]["clock"] = series["samples"][0]["sample"]["clock"]
            if kind == "nonce": self.raws[2]["sample"]["requestNonce"] = self.raws[1]["sample"]["requestNonce"]
            self.save()
            with self.subTest(kind=kind), self.assertRaises(ValueError): self.collect()

    def test_wrong_original_step_module_or_failed_checkpoint_is_refused(self):
        for kind in ("step", "module", "check", "attempt"):
            self.fixture()
            if kind == "step": self.wrappers["outerAfter"]["evidence"]["step"]["argsSha256"] = "a"*64
            if kind == "module": self.wrappers["workout"]["evidence"]["provider"]["module"]["sha256"] = "a"*64
            if kind == "check": self.state["checks"][1]["result"] = "observed"
            if kind == "attempt": self.state["testExtensionAttempts"]["steps:1"]["status"] = "failed"
            self.save()
            with self.subTest(kind=kind), self.assertRaises(ValueError): self.collect()

    def test_changed_pin_changed_input_before_publish_and_output_collision_leave_originals_intact(self):
        report = self.collect()
        original = (self.root/"steps.jsonl").read_bytes()
        with self.assertRaises(ValueError): movement.publish(report, self.root/"steps.jsonl", self.root/"movement.json")
        self.assertEqual((self.root/"steps.jsonl").read_bytes(), original)
        (self.root/"steps.jsonl").write_bytes(original+b"\n")
        with self.assertRaisesRegex(ValueError, "Changed pinned"): self.collect()
        with self.assertRaisesRegex(ValueError, "changed before"): movement.publish(report, self.root/"checked.json", self.root/"movement.json")
        self.assertFalse((self.root/"checked.json").exists())


if __name__ == "__main__": unittest.main()
