"""Replay exact current Autotest LP readback receipts with modeled game I/O."""

from copy import deepcopy
from hashlib import sha256
import json
import os
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
from threading import Event, RLock
import time
import unittest
from unittest.mock import patch

from inventory_readback_admissions import INPUT_SCHEMA_SHA256, MODULES, PROBE_ARGS, PROBE_FIELDS, PROVIDER
from scenario_receipts import canonical, collect_accepted_steps
from test_inventory_readback_admissions import read, read_journal


CURRENT_ARCHIVE_SHA = "fb2add624ab930e9556bc2e2f10059728ef556738e926fe7275592b53d5b73c1"
ENDPOINT_VERSION = "inspectDependencyEndpointEvidenceVersion"
MODULE_VERSION = "inspectDependencyModuleEvidenceVersion"
ARCHIVE_ENV = "LP_INVENTORY_FENCED_ARCHIVE"
GUARD = "platform-current-world-validated"
OBSERVED = "inspect-dependency-observed"


def emit(archive, output, *, survival=False):
    if sha256(archive.read_bytes()).hexdigest() != CURRENT_ARCHIVE_SHA:
        raise ValueError("Expected the exact modeled current Autotest portable")
    sys.path.insert(0, str(archive))
    from skyrim_autotest import inspect_dependencies, platform, runner, scenarios
    from skyrim_autotest.restart_budget import step_identity
    from skyrim_autotest.scenario_evidence import StepReceipt, journal_context

    schema = {"type": "object", "required": ["kind", "actorFormId"], "additionalProperties": False,
              "properties": {"actorFormId": {"type": "string"}, "kind": {"const": PROVIDER},
                             "readSurvivalGlobals": {"type": "boolean"}}}
    if sha256(canonical(schema)).hexdigest() != INPUT_SCHEMA_SHA256:
        raise ValueError("Modeled registry does not declare the pinned LP schema")
    output.mkdir()
    files = [output / name for name in sorted(MODULES)]
    for image in files:
        image.write_bytes(("modeled module bytes " + image.name).encode("utf-8"))
    pins = {image.name: sha256(image.read_bytes()).hexdigest() for image in files}
    game = {"pid": 42, "birth": 134400000012345678, "path": str(output / "SkyrimSE.exe")}
    policy = {PROVIDER: {"inputSchemaSha256": INPUT_SCHEMA_SHA256, "modules": pins,
                         "probe": {"args": PROBE_ARGS, "equals": PROBE_FIELDS}}}
    read_args = {"kind": PROVIDER, **PROBE_ARGS, "readSurvivalGlobals": survival}

    def readback(name):
        return {"name": name, "tool": "inspect", "args": read_args, "poll": True,
                "assert": [{"path": "pendingReceipts", "equals": 0}]}

    tags = ("survival-after",) if survival else ("baseline", "fed")
    declarations = [readback("initial-lp")]
    for tag in tags:
        declarations.extend([
            {"name": tag + "-loaded-lifecycle", "tool": "platform", "args": {
                "operation": "world.read", "request": {"observation": "lifecycle.state", "afterSaveTag": tag}}},
            readback(tag + "-lp"),
        ])
    state = {"id": "modeled-c56b28a-lp-readback", "game": game, "port": 8920, "testProfile": "modeled-profile",
             "configuration": {"game_edition": "se", "inspect_dependencies": policy},
             "initialWorldTransition": {"completed": True, "afterGame": game, "worldGeneration": 6, "cursor": 17},
             "gameplayBootstrap": {"completed": True}, "ownedWorldGeneration": 6,
             "checks": [], "windowsFault": None, "scenario": {"schemaVersion": 1, "steps": declarations}}

    class Session:
        log = runner.Session.log
        phase = runner.Session.phase
        tool = runner.Session.tool
        report = runner.Session.report

        def __init__(self):
            self.dir, self.state, self.lock = output, state, RLock()
            self.heartbeat_failed = Event()

        def save(self):
            runner.atomic_json(self.dir / "state.json", self.state)

    session = Session()

    def native_read(port, route, args=None, timeout=None):
        if port != state["port"]:
            raise AssertionError(f"Unexpected modeled listener: {port}")
        if route == "api/health":
            return {"pid": game["pid"]}
        if route.startswith("api/events?since="):
            return {"headSeq": int(route.split("=")[-1]), "events": []}
        if route == "api/tool/inspect" and args == {"kind": "extensions"}:
            return {"extensions": [{"kind": PROVIDER, "descriptor": {"readOnly": True, "inputSchema": schema}}]}
        if route == "api/tool/inspect" and args == {"kind": PROVIDER, **PROBE_ARGS}:
            return dict(PROBE_FIELDS)
        if route == "api/tool/inspect" and args == read_args:
            context = journal_context(session)
            reply = {**PROBE_FIELDS, "pendingReceipts": int(context["requestAttempt"] == 1)}
            if survival:
                reply["officialSurvivalGlobals"] = {"enabled": True, "hunger": 110, "maximum": 1000, "stage1": 80}
            return reply
        raise AssertionError(f"Unexpected modeled tool request {route} {args}")

    def lifecycle_read(session, args, deadline):
        if args.get("operation") != "world.read":
            raise AssertionError(f"Unexpected modeled platform request {args}")
        return {"lifecycle": {"worldGeneration": session.state["ownedWorldGeneration"]}}

    checkpoints = {}
    with (patch.object(runner, "request", side_effect=native_read),
          patch.object(runner.native, "alive", return_value=True),
          patch.object(runner.native, "modules", return_value=[str(path) for path in files]),
          patch.object(platform, "execute", side_effect=lifecycle_read)):
        for index, step in enumerate(declarations):
            lifecycle_step = step["tool"] == "platform"
            if lifecycle_step:
                world = state["ownedWorldGeneration"] = state["ownedWorldGeneration"] + 1
                state["ownedLoadTransition"] = {"afterGame": game, "completed": True,
                                                "worldGeneration": world, "cursor": world + 11}
            if index == 0 or lifecycle_step:
                world = state["ownedWorldGeneration"]
                session.log("modeled-world-boundary", worldGeneration=world)
                lower = read_journal(output)[-1][0]
            if index == 0:
                session.phase("qualify-inspect-dependencies")
                inspect_dependencies.ensure(session, time.monotonic() + 20)
                checkpoints[world] = (lower, read_journal(output)[-1][0] + 1, None)

            identity = state["activeScenarioStep"] = step_identity("steps", index, step)
            with StepReceipt(session, identity, step) as receipt:
                scenarios._execute_step(session, step, receipt)
                context = journal_context(session)
            if lifecycle_step:
                checkpoints[world] = (lower, read_journal(output)[-1][0], context)

    session.report()
    runner.atomic_json(output / "fixture.json", {"modeledOnly": True, "archiveSha256": CURRENT_ARCHIVE_SHA,
                                                 "checkpoints": checkpoints, "modulePins": pins, "loadTags": tags})


class CurrentInventoryReadbackTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        configured = os.environ.get(ARCHIVE_ENV)
        if not configured:
            raise unittest.SkipTest("set " + ARCHIVE_ENV + " to the exact c56b28a portable")
        archive = Path(configured).resolve()
        if not archive.is_file() or sha256(archive.read_bytes()).hexdigest() != CURRENT_ARCHIVE_SHA:
            raise unittest.SkipTest("the configured archive does not contain the c56b28a producer")
        cls.portable = archive.read_bytes()
        root = Path(cls.enterClassContext(TemporaryDirectory()))
        cls.fixtures = {}
        for mode in ("standalone", "survival"):
            directory = root / mode
            command = [sys.executable, "-B", "-X", "utf8", str(Path(__file__).resolve()),
                       "--emit", str(archive), str(directory)]
            if mode == "survival":
                command.append("--survival")
            checked = subprocess.run(command, capture_output=True, encoding="utf-8", timeout=45)
            if checked.returncode:
                raise AssertionError(checked.stdout + checked.stderr)
            cls.fixtures[mode] = directory

    def fixture(self, mode="standalone"):
        directory = self.fixtures[mode]
        state, result = (read(directory / filename) for filename in ("state.json", "result.json"))
        fixture = read(directory / "fixture.json")
        journal = read_journal(directory)
        checkpoints = {int(world): bounds for world, bounds in fixture["checkpoints"].items()}
        steps = state["scenario"]["steps"]
        observations, _, scopes, contexts = collect_accepted_steps(directory, state, steps, journal, Path.read_bytes)
        return state, result, journal, checkpoints, fixture, steps, observations, scopes, contexts

    def verify_admission(self, data):
        from inventory_readback_admissions import verify_admissions

        state, result, journal, checkpoints, fixture = data[:5]
        return verify_admissions(state, result, journal, checkpoints, fixture["modulePins"],
                                 load_tags=fixture["loadTags"], require_current_fences=True)

    def verify_reads(self, data):
        from inventory_readback_admissions import verify_observations

        admission = self.verify_admission(data)
        state, _, _, _, _, steps, observations, scopes, contexts = data
        return verify_observations(state, steps, observations, scopes, contexts, admission, executor_archive=self.portable)

    def test_exact_producer_fences_startup_and_reloads_for_both_callers(self):
        for mode, epochs in (("standalone", (6, 7, 8)), ("survival", (6, 7))):
            with self.subTest(mode=mode):
                data = self.fixture(mode)
                self.assertEqual(self.verify_admission(data)["worlds"][-1]["worldGeneration"], epochs[-1])
                self.verify_reads(data)
                self.assertEqual({key: data[0][key] for key in (ENDPOINT_VERSION, MODULE_VERSION)},
                                 {ENDPOINT_VERSION: 1, MODULE_VERSION: 1})
                self.assertNotIn(ENDPOINT_VERSION, data[1])
                self.assertNotIn(MODULE_VERSION, data[1])
                self.assertEqual(data[-1]["initial-lp"]["requestAttempt"], 2)

    def test_exact_producer_requires_both_numeric_state_markers(self):
        source = self.fixture()
        for marker in (ENDPOINT_VERSION, MODULE_VERSION):
            for defect in ("missing", "boolean"):
                with self.subTest(marker=marker, defect=defect):
                    data = deepcopy(source)
                    if defect == "missing":
                        del data[0][marker]
                    else:
                        data[0][marker] = True
                    with self.assertRaises(ValueError):
                        self.verify_admission(data)

    def test_original_admission_rejects_wrong_guard_and_missing_wire_port(self):
        for target in ("guardLines", "registryLine"):
            with self.subTest(target=target):
                data = self.fixture()
                found = self.verify_admission(data)["worlds"][0][target]
                line = found[0] if target == "guardLines" else found
                row = data[2][line - 1][1]
                if target == "guardLines":
                    row["port"] += 1
                else:
                    del row["port"]
                with self.assertRaises(ValueError):
                    self.verify_admission(data)

    def test_guarded_reply_rejects_changes_in_either_poll_attempt(self):
        for attempt in (1, 2):
            for defect in ("wire-port", "guard-after", "module-missing", "module-identity"):
                with self.subTest(attempt=attempt, defect=defect):
                    data = self.fixture()
                    scopes = data[-2]
                    rows = scopes["baseline-lp"]
                    attempt_rows = [(line, row) for line, row in rows if row["scenarioStep"]["requestAttempt"] == attempt]
                    observed = next(row for _, row in attempt_rows if row["kind"] == OBSERVED)
                    if defect == "wire-port":
                        del next(row for _, row in attempt_rows if row.get("tool") == "inspect")["port"]
                    elif defect == "guard-after":
                        line = [line for line, row in attempt_rows if row["kind"] == GUARD][-1]
                        scopes["baseline-lp"] = [(number, row) for number, row in rows if number != line]
                    elif defect == "module-missing":
                        del observed["modulesAfter"]
                    else:
                        image = observed["modulesBefore"]["devbench.dll"]
                        identity = image["fileIdentity"]
                        identity["inode"] = str(int(identity["inode"]) + 1)
                    with self.assertRaises(ValueError):
                        self.verify_reads(data)

    def test_earlier_success_and_regressed_cursors_cannot_be_relabelled(self):
        data = self.fixture()
        rows = [row for _, row in data[-2]["baseline-lp"] if row.get("tool") == "inspect"]
        first = next(row for _, row in data[-2]["baseline-lp"]
                     if row["kind"] == OBSERVED and row["scenarioStep"]["requestAttempt"] == 1)
        rows[0]["result"] = deepcopy(rows[1]["result"])
        first["replySha256"] = sha256(canonical(rows[0]["result"])).hexdigest()
        with self.assertRaisesRegex(ValueError, "assertion outcome"):
            self.verify_reads(data)

        data = self.fixture()
        second = [row for _, row in data[-2]["baseline-lp"] if row["scenarioStep"]["requestAttempt"] == 2]
        for row in second:
            if row["kind"] == GUARD:
                row["cursor"] -= 1
            if row["kind"] == OBSERVED:
                row["before"]["cursor"] -= 1
                row["after"]["cursor"] -= 1
        with self.assertRaisesRegex(ValueError, "ordering"):
            self.verify_reads(data)


if __name__ == "__main__":
    if len(sys.argv) in (4, 5) and sys.argv[1] == "--emit":
        emit(*(Path(arg).resolve() for arg in sys.argv[2:4]), survival=sys.argv[4:] == ["--survival"])
    else:
        unittest.main()
