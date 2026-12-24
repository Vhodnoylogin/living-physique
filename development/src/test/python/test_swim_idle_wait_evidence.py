"""Synthetic journal controls plus exact frozen producer integration; never game."""

from copy import deepcopy
from hashlib import sha256
import importlib
import importlib.util
import json
import os
from pathlib import Path
import sys
import tempfile
import threading
import unittest
from unittest.mock import patch

from scenario_receipts import accepted_response, canonical
from swim_idle_wait_evidence import verify_wait


CELL = "0x00032AE7"
GAME = {"pid": 1234, "birth": 5678, "exe": "C:/synthetic/SkyrimSE.exe"}
PRODUCER_HASHES = {
    "game_wait.py": "bf8948cc27a4ad072b6efb3b7a88263834f4b8759da5a90e3a9d12e3cf9e7127",
    "runner.py": "dea0d215cfc80209b4e3d720919692d5d4d6998234531e13c2f20f272fccc599",
    "scenarios.py": "537c38e105eb3bf999c053f5ac2189f27bbfe3d051ac8cacefa62ee8344e4426",
    "scenario_evidence.py": "671384320e35a2223ff3d606766573b3265eb42120320772b5319e126051b158",
    "readiness_state.py": "1a7ff5814838fc660d436e6731859f706f9fb9b9c307ba95dab7a6daa20b4083",
}


def arguments(action_id="lp-swim-idle-first-day"):
    return {"operation": "input.perform", "request": {"action": "wait_game_hours", "actionId": action_id,
            "hours": 24, "toleranceGameHours": .1}}


def wait_step(action_id="lp-swim-idle-first-day"):
    return {"name": action_id, "tool": "platform", "args": arguments(action_id), "timeout": 75,
            "assert": [{"path": "wait.completed", "equals": True}]}


def scene(day):
    return {"playerLoaded": True, "cell": {"editorId": "QASmoke", "formId": CELL}, "daysPassed": day, "gameHour": 6.0}


def fixture():
    args = arguments()
    action_id = args["request"]["actionId"]
    step = wait_step()
    context = {"receiptId": "b"*32, "section": "steps", "index": 0, "requestAttempt": 1}
    state = {"id": "SYNTHETIC-wait-run", "game": deepcopy(GAME), "ownedWorldGeneration": 7, "port": 31337,
             "scenario": {"schemaVersion": 1, "steps": [step]}, "readinessApi": {"contract": "official-menu-blockedBy"}}
    world = {"runId": state["id"], "game": deepcopy(GAME), "worldGeneration": 7, "port": 31337}
    identity = {"section": "steps", "index": 0, "name": step["name"], "argsSha256": sha256(canonical(args)).hexdigest()}
    command = "scenario-" + sha256(canonical(identity)).hexdigest()
    before = {"daysPassed": 100.25, "gameHour": 6.0, "cellFormId": CELL,
              "requestedAtMonotonic": 1000., "receivedAtMonotonic": 1000.1}
    after = {**before, "daysPassed": 101.25, "requestedAtMonotonic": 1020., "receivedAtMonotonic": 1020.1}
    native = {"completed": True, "hours": 24}
    wait = {"completed": True, "nativeCompleted": True, "requestedGameHours": 24, "elapsedGameHours": 24.,
            "toleranceGameHours": .1, "clockDisagreementGameHours": 0., "before": before, "after": after}
    response = {"wait": wait, "evidence": {**world, "actionId": action_id, "commandId": command}}
    intent = {"commandId": command, "actionId": action_id, "world": world, "phase": "scenario: " + step["name"],
              "request": args["request"], "before": before, "status": "intent"}
    state["gameWaitAttempts"] = {action_id: {**deepcopy(intent), "status": "verified", "receipt": deepcopy(native),
        "observation": deepcopy(wait), "reasonCode": "elapsed-time-observed"}}
    menus = {"messageBoxOpen": False, "openMenus": ["HUD Menu"], "blockedBy": [],
             "menuObservationContract": "official-menu-blockedBy",
             "adapterWarnings": ["includeFlags unavailable in official DevBench; conservative menu names and blockedBy are used"]}
    def tool(name, args, result):
        return {"kind": "tool", "tool": name, "args": args, "result": deepcopy(result)}
    rows = [tool("inspect", {"kind": "scene"}, scene(100.25)), tool("menu", {"action": "list"}, menus),
            {"kind": "game-wait-intent", **deepcopy(intent)}, tool("wait", {"hours": 24}, native),
            tool("inspect", {"kind": "scene"}, scene(101.25)), tool("menu", {"action": "list"}, menus),
            {"kind": "game-wait-outcome", "actionId": action_id, "status": "verified", "reasonCode": "elapsed-time-observed",
             "requestedGameHours": 24, "elapsedGameHours": 24.}, tool("platform", args, response)]
    rows = [(index, {"at": 2000.+index, "scenarioStep": deepcopy(context), **row}) for index, row in enumerate(rows, 1)]
    return rows, state, args, response, context


class SwimIdleWaitEvidenceTests(unittest.TestCase):
    def setUp(self):
        self.inputs = fixture()

    def verify(self, inputs=None):
        return verify_wait(*(inputs or self.inputs), CELL)

    def test_original_evidence_is_accepted_without_changes_and_returns_actual_bounds(self):
        original = deepcopy(self.inputs)
        result = self.verify()
        self.assertEqual((result["startDay"], result["endDay"], result["elapsedGameHours"]), (100.25, 101.25, 24))
        self.assertEqual((result["lines"]["intent"], result["lines"]["native"], result["lines"]["outcome"]), (3, 4, 7))
        self.assertEqual(result["afterReceivedAtMonotonic"], 1020.1)
        self.assertEqual(self.inputs, original)
        self.assertEqual(verify_wait(iter(self.inputs[0]), *self.inputs[1:], CELL), result)

    def test_actual_fractional_elapsed_is_retained_within_the_explicit_tolerance(self):
        end_day = 101.251
        elapsed = (end_day-100.25)*24
        error = abs((elapsed+12) % 24-12)
        def adjust(value):
            if isinstance(value, dict):
                if value.get("daysPassed") == 101.25: value["daysPassed"] = end_day
                if "elapsedGameHours" in value: value["elapsedGameHours"] = elapsed
                if "clockDisagreementGameHours" in value: value["clockDisagreementGameHours"] = error
                for nested in value.values(): adjust(nested)
            elif isinstance(value, (list, tuple)):
                for nested in value: adjust(nested)
        adjust(self.inputs)
        report = self.verify()
        self.assertEqual(report["endDay"], end_day)
        self.assertEqual(report["elapsedGameHours"], elapsed)
        self.assertNotEqual(report["elapsedGameHours"], 24)

    def test_completion_echo_without_original_samples_or_native_call_is_rejected(self):
        for removed in (1, 2, 3, 4, 5, 6, 7, 8):
            data = deepcopy(self.inputs)
            data[0][:] = [(line, row) for line, row in data[0] if line != removed]
            with self.subTest(line=removed), self.assertRaises(ValueError): self.verify(data)

    def test_replayed_failed_native_calls_and_other_mutations_are_rejected(self):
        for extra in ({**deepcopy(self.inputs[0][3][1])},
                      {"kind": "tool-error", "tool": "wait", "args": {"hours": 24}, "error": "timeout"},
                      {"kind": "tool", "tool": "console", "args": {"command": "set gamehour to 6"}, "result": {}}):
            data = deepcopy(self.inputs)
            extra["scenarioStep"] = deepcopy(data[4])
            data[0].append((9, extra))
            if extra["tool"] != "wait":
                # Keep the mutation inside the measured bracket, rather than
                # assigning an unrelated action after this step completed.
                data[0].insert(4, data[0].pop())
                data[0][:] = [(line, row) for line, (_, row) in enumerate(data[0], 1)]
            with self.subTest(extra=extra), self.assertRaises(ValueError): self.verify(data)

    def test_foreign_context_cannot_hide_a_second_native_call_inside_the_bracket(self):
        data = deepcopy(self.inputs)
        extra = deepcopy(data[0][3][1])
        extra["scenarioStep"]["receiptId"] = "a"*32
        data[0].insert(4, (0, extra))
        data[0][:] = [(line, row) for line, (_, row) in enumerate(data[0], 1)]
        with self.assertRaisesRegex(ValueError, "Unexpected tool call"): self.verify(data)

    def test_exact_native_hours_only_payload_and_matching_receipt_are_required(self):
        for field, value in (("args", {"hours": 24, "domain": "se-gameplay"}), ("args", {"hours": 24.}),
                             ("result", {"completed": True, "hours": 24.}), ("result", {"completed": False, "hours": 24})):
            data = deepcopy(self.inputs)
            data[0][3][1][field] = value
            with self.subTest(field=field, value=value), self.assertRaises(ValueError): self.verify(data)

    def test_all_original_rows_must_belong_to_same_receipt_attempt(self):
        for offset in range(8):
            for field, value in (("receiptId", "a"*32), ("index", 1), ("requestAttempt", 2)):
                data = deepcopy(self.inputs)
                data[0][offset][1]["scenarioStep"][field] = value
                with self.subTest(offset=offset, field=field), self.assertRaises(ValueError): self.verify(data)

    def test_reordered_or_duplicate_journal_lines_are_rejected(self):
        for offsets in ((1, 2), (2, 3), (3, 4), (5, 6), (6, 7)):
            data = deepcopy(self.inputs)
            left, right = offsets
            data[0][left], data[0][right] = ((data[0][left][0], data[0][right][1]), (data[0][right][0], data[0][left][1]))
            with self.subTest(offsets=offsets), self.assertRaises(ValueError): self.verify(data)
        data = deepcopy(self.inputs); data[0].append(data[0][-1])
        with self.assertRaises(ValueError): self.verify(data)

    def test_raw_calendar_scene_and_ready_menu_must_match_embedded_samples(self):
        for offset, path, value in ((0, "daysPassed", 99.), (4, "gameHour", 7.), (4, "playerLoaded", False),
                                    (1, "blockedBy", [{"name": "Sleep/Wait Menu"}]), (5, "openMenus", ["InventoryMenu"]),
                                    (5, "messageBoxOpen", True)):
            data = deepcopy(self.inputs)
            data[0][offset][1]["result"][path] = value
            with self.subTest(offset=offset, path=path), self.assertRaises(ValueError): self.verify(data)
        data = deepcopy(self.inputs); data[0][4][1]["result"]["cell"]["formId"] = "0x0000003C"
        with self.assertRaises(ValueError): self.verify(data)

    def test_changed_process_world_command_and_unfinished_saved_attempt_are_rejected(self):
        for field, value in (("game", {**GAME, "pid": 999}), ("ownedWorldGeneration", 8), ("port", 31338), ("id", "foreign")):
            data = deepcopy(self.inputs); data[1][field] = value
            with self.subTest(field=field), self.assertRaises(ValueError): self.verify(data)
        for field, value in (("status", "uncertain"), ("reasonCode", "wait-call-failed"), ("commandId", "foreign")):
            data = deepcopy(self.inputs)
            next(iter(data[1]["gameWaitAttempts"].values()))[field] = value
            with self.subTest(field=field), self.assertRaises(ValueError): self.verify(data)

    def test_clock_and_elapsed_cannot_be_inferred_from_typed_completion(self):
        for key, value in (("elapsedGameHours", 23.), ("clockDisagreementGameHours", .2), ("requestedGameHours", 24.),
                           ("nativeCompleted", False), ("toleranceGameHours", 1.)):
            data = deepcopy(self.inputs); data[3]["wait"][key] = value
            with self.subTest(key=key), self.assertRaises(ValueError): self.verify(data)
        for key, value in (("daysPassed", 100.25), ("gameHour", 10.), ("cellFormId", "0x0000003C"),
                           ("requestedAtMonotonic", 999.), ("receivedAtMonotonic", float("nan"))):
            data = deepcopy(self.inputs); data[3]["wait"]["after"][key] = value
            with self.subTest(key=key), self.assertRaises(ValueError): self.verify(data)

    def test_durable_intent_outcome_and_command_identity_cannot_be_relabelled(self):
        for offset, key, value in ((2, "status", "verified"), (2, "commandId", "operator-other"),
                                   (6, "status", "uncertain"), (6, "requestedGameHours", 48),
                                   (6, "elapsedGameHours", 23.)):
            data = deepcopy(self.inputs); data[0][offset][1][key] = value
            with self.subTest(offset=offset, key=key), self.assertRaises(ValueError): self.verify(data)
        data = deepcopy(self.inputs)
        data[1]["gameWaitAttempts"]["duplicate"] = deepcopy(next(iter(data[1]["gameWaitAttempts"].values())))
        with self.assertRaises(ValueError): self.verify(data)

    def test_nonpolling_exact_24h_main_steps_contract(self):
        for key, value in (("hours", 24.), ("hours", True), ("toleranceGameHours", .2), ("actionId", "Bad ID"),
                           ("domain", "se-gameplay")):
            data = deepcopy(self.inputs); data[2]["request"][key] = value
            with self.subTest(key=key, value=value), self.assertRaises(ValueError): self.verify(data)
        for key, value in (("requestAttempt", 2), ("section", "postSteps"), ("index", True)):
            data = deepcopy(self.inputs); data[4][key] = value
            with self.subTest(key=key), self.assertRaises(ValueError): self.verify(data)

    def test_exact_4b29_producer_runs_full_and_short_waits_with_original_receipts(self):
        configured = os.environ.get("LP_AUTOTEST_WAIT_SOURCE")
        root = Path(configured) if configured else Path(__file__).resolve().parents[6]/"Builds/lp-se-inventory-0401083-4b29fadc-20261122/executor"
        package_root = root/"skyrim_autotest"
        if not package_root.is_dir() and not configured:
            self.skipTest("Optional frozen 4b29 executor is unavailable; set LP_AUTOTEST_WAIT_SOURCE")
        for name, expected in PRODUCER_HASHES.items():
            self.assertEqual(sha256((package_root/name).read_bytes()).hexdigest(), expected, name)
        name = "_lp_swim_wait_frozen_4b29"
        before_modules = set(sys.modules)
        spec = importlib.util.spec_from_file_location(name, package_root/"__init__.py", submodule_search_locations=[str(package_root)])
        module = importlib.util.module_from_spec(spec)
        sys.modules[name] = module
        try:
            spec.loader.exec_module(module)
            runner = importlib.import_module(name+".runner")
            scenarios = importlib.import_module(name+".scenarios")
            game_wait = importlib.import_module(name+".game_wait")
            with tempfile.TemporaryDirectory(prefix="lp-frozen-wait-") as directory:
                class Session:
                    tool, log, phase, save = runner.Session.tool, runner.Session.log, runner.Session.phase, runner.Session.save
                session = Session()
                session.dir, session.lock = Path(directory), threading.RLock()
                session.heartbeat_thread_id = None
                session.heartbeat_failed = threading.Event()
                session.state = {"id": "SYNTHETIC-real-producer-wait", "game": deepcopy(GAME), "ownedWorldGeneration": 7,
                    "port": 31337, "configuration": {"game_edition": "se"}, "testProfile": "SYNTHETIC",
                    "gameplayBootstrap": {"completed": True}, "checks": [],
                    "initialWorldTransition": {"completed": True, "afterGame": deepcopy(GAME), "worldGeneration": 7, "cursor": 0},
                    "readinessApi": {"contract": "official-menu-blockedBy"}}
                short = wait_step("lp-survival-short-wait")
                short["args"]["request"]["hours"] = 4
                scenario = {"schemaVersion": 1, "cell": "QASmoke",
                            "steps": [*(wait_step(f"lp-swim-idle-day-{n}") for n in range(1, 5)), short]}
                hours = [24, 24, 24, 24, 4]
                session.state["scenario"] = scenario
                clock, day, native = [1000.], [100.25], []
                def monotonic():
                    clock[0] += .001
                    return clock[0]
                def request(port, route, body=None, token=None, timeout=12):
                    self.assertEqual(port, 31337)
                    if route == "api/health": return {"pid": GAME["pid"], "port": port, "vr": False}
                    if route == "api/tools": return {"tools": [{"name": "wait", "readOnly": False, "inputSchema": {
                        "type": "object", "properties": {"hours": {"type": "integer", "minimum": 1, "maximum": 100000}}}}]}
                    if route.startswith("api/events?since="): return {"headSeq": 0, "events": []}
                    if route == "api/tool/inspect" and body == {"kind": "scene"}:
                        return {**scene(day[0]), "gameHour": day[0] * 24 % 24}
                    if route == "api/tool/menu" and body == {"action": "list"}:
                        return {"messageBoxOpen": False, "openMenus": ["HUD Menu"], "blockedBy": []}
                    if route == "api/tool/wait":
                        amount = hours[len(native)]
                        self.assertEqual(body, {"hours": amount})
                        saved = json.loads((session.dir/"state.json").read_text(encoding="utf-8"))
                        self.assertEqual(sum(row["status"] == "intent" for row in saved["gameWaitAttempts"].values()), 1)
                        native.append(deepcopy(body)); day[0] += amount / 24; clock[0] += 2.
                        return {"completed": True, "hours": amount}
                    raise AssertionError((route, body))
                with patch.object(runner, "request", side_effect=request), patch.object(runner.native, "alive", return_value=True), \
                        patch.object(game_wait.time, "monotonic", side_effect=monotonic):
                    scenarios.validate(scenario)
                    game_wait.qualify_scenario(session, scenario)
                    scenarios.execute(session, scenario)
                rows = [(index, json.loads(line)) for index, line in enumerate((session.dir/"steps.jsonl").read_text(encoding="utf-8").splitlines(), 1)]
                reports = []
                for index, (step, amount) in enumerate(zip(scenario["steps"], hours, strict=True)):
                    response, context, _, _ = accepted_response(session.dir, session.state, index, lambda path: path.read_bytes())
                    if amount == 24:
                        reports.append(verify_wait(rows, session.state, step["args"], response, context, CELL))
                    else:
                        after_reloads = {**session.state, "ownedWorldGeneration": 9}
                        reports.append(verify_wait(rows, after_reloads, step["args"], response, context, CELL,
                                                   expected_hours=amount, world_generation=7))
                        with self.assertRaisesRegex(ValueError, "another run"):
                            verify_wait(rows, after_reloads, step["args"], response, context, CELL, expected_hours=amount)
                self.assertEqual(native, [{"hours": count} for count in hours])
                self.assertEqual([(row["startDay"], row["endDay"]) for row in reports[:4]],
                                 [(100.25+n, 101.25+n) for n in range(4)])
                self.assertAlmostEqual(reports[-1]["elapsedGameHours"], 4)
                self.assertEqual(len({row["commandId"] for row in reports}), 5)
                self.assertTrue(all(left["afterReceivedAtMonotonic"] < right["beforeRequestedAtMonotonic"]
                                    for left, right in zip(reports, reports[1:])))
        finally:
            for loaded in list(set(sys.modules)-before_modules):
                if loaded == name or loaded.startswith(name+"."): sys.modules.pop(loaded, None)


if __name__ == "__main__":
    unittest.main()
