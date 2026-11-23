"""Exercise the reviewed inspect admission producers with synthetic transport."""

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

from inventory_movie_evidence import (EFFECT_ARCHIVE_SHA, JOURNAL_EXECUTORS, LOAD_PROVENANCE_ARCHIVE_SHA,
                                      PROBE_JOURNAL_ARCHIVE_SHA)
from inventory_readback_admissions import INPUT_SCHEMA_SHA256, MODULES, PROBE_ARGS, PROBE_FIELDS, PROVIDER
from inventory_readback_admissions import verify_admissions
from scenario_receipts import canonical


def read(path):
    return json.loads(path.read_bytes())


def read_journal(root):
    return list(enumerate(map(json.loads, (root / "steps.jsonl").read_bytes().splitlines()), start=1))


def emit(archive, output, *, survival=False):
    """Run original receipt, admission, journal and reporting code off-game."""
    archive_sha = sha256(archive.read_bytes()).hexdigest()
    if archive_sha not in (EFFECT_ARCHIVE_SHA, PROBE_JOURNAL_ARCHIVE_SHA, LOAD_PROVENANCE_ARCHIVE_SHA):
        raise ValueError("Expected an exact reviewed LP readback portable")
    revision = JOURNAL_EXECUTORS[archive_sha]
    sys.path.insert(0, str(archive))
    from skyrim_autotest import inspect_dependencies, platform, runner, scenarios
    from skyrim_autotest.restart_budget import step_identity
    from skyrim_autotest.scenario_evidence import StepReceipt, journal_context

    schema = {"type": "object", "required": ["kind", "actorFormId"], "additionalProperties": False,
              "properties": {"actorFormId": {"type": "string"}, "kind": {"const": PROVIDER},
                             "readSurvivalGlobals": {"type": "boolean"}}}
    if sha256(canonical(schema)).hexdigest() != INPUT_SCHEMA_SHA256:
        raise ValueError("Synthetic registry does not declare the actual LP schema")

    output.mkdir()
    files = [output / name for name in sorted(MODULES)]
    for image in files:
        image.write_bytes(("synthetic module image " + image.name).encode("utf-8"))
    pins = {path.name: sha256(path.read_bytes()).hexdigest() for path in files}
    game = {"pid": 42, "birth": 134400000012345678, "path": str(output / "SkyrimSE.exe")}
    policy = {PROVIDER: {"inputSchemaSha256": INPUT_SCHEMA_SHA256, "modules": pins,
                         "probe": {"args": PROBE_ARGS, "equals": PROBE_FIELDS}}}
    state = {"id": f"synthetic-{revision[:7]}-lp-readback", "testProfile": "synthetic-profile", "game": game, "port": 8920,
             "configuration": {"game_edition": "se", "inspect_dependencies": policy},
             "initialWorldTransition": {"completed": True, "afterGame": game, "worldGeneration": 6, "cursor": 17},
             "gameplayBootstrap": {"completed": True}, "checks": [], "windowsFault": None}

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

    def native_read(port, route, args=None, timeout=None):
        if port != state["port"]:
            raise AssertionError(f"Unexpected fixture port: {port}")
        if route == "api/health":
            return {"pid": game["pid"]}
        if route.startswith("api/events?since="):
            return {"headSeq": int(route.split("=")[-1]), "events": []}
        if route == "api/tool/inspect" and args == {"kind": "extensions"}:
            return {"extensions": [{"kind": PROVIDER, "descriptor": {"readOnly": True, "inputSchema": schema}}]}
        if route == "api/tool/inspect" and args == {"kind": PROVIDER, **PROBE_ARGS}:
            return dict(PROBE_FIELDS)
        raise AssertionError(f"Unexpected fixture tool request: {route} {args}")

    def lifecycle_read(session, args, deadline):
        if args.get("operation") != "world.read":
            raise AssertionError(f"Unexpected fixture platform request: {args}")
        return {"lifecycle": {"worldGeneration": session.state["ownedWorldGeneration"]}}

    session = Session()
    checkpoints = {}
    tags = ("survival-after",) if survival else ("baseline", "fed")
    phases = ("qualify-inspect-dependencies", *(f"scenario: {tag}-loaded-lifecycle" for tag in tags))
    step_indices = (0, 21) if survival else (0, 21, 27)
    with (patch.object(runner, "request", side_effect=native_read),
          patch.object(runner.native, "alive", return_value=True),
          patch.object(runner.native, "modules", return_value=[str(path) for path in files]),
          patch.object(platform, "execute", side_effect=lifecycle_read)):
        for index, (phase, step_index) in enumerate(zip(phases, step_indices, strict=True)):
            world = state["ownedWorldGeneration"] = 6 + index
            if index:
                state["ownedLoadTransition"] = {"afterGame": game, "completed": True,
                                                "worldGeneration": world, "cursor": 17 + index}
            session.log("synthetic-world-boundary", worldGeneration=world)
            lower = read_journal(output)[-1][0]
            if not index:
                session.phase(phase)
                inspect_dependencies.ensure(session, time.monotonic() + 20)
            step = {"name": phase.removeprefix("scenario: ") if index else "verify-male-fixture",
                    "tool": "platform", "args": {"operation": "world.read", "request": {
                        "observation": "lifecycle.state" if index else "initial.state"}}}
            identity = state["activeScenarioStep"] = step_identity("steps", step_index, step)
            with StepReceipt(session, identity, step) as receipt:
                scenarios._execute_step(session, step, receipt)
                context = journal_context(session) if index else None
            checkpoints[world] = (lower, read_journal(output)[-1][0], context)
    session.report()
    runner.atomic_json(output / "fixture.json", {"synthetic": True, "actualGame": False, "executorRevision": revision,
                                                 "archiveSha256": archive_sha, "checkpoints": checkpoints, "modulePins": pins})


@unittest.skipUnless(os.environ.get("LP_INVENTORY_CURRENT_ARCHIVE"), "set one of the reviewed Autotest portables")
class InventoryReadbackAdmissionTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.root = Path(cls.enterClassContext(TemporaryDirectory()))
        cls.archive = Path(os.environ["LP_INVENTORY_CURRENT_ARCHIVE"]).resolve()
        cls.state, cls.result, cls.journal, cls.checkpoints, cls.pins = cls.generate_fixture()
        cls.proof = verify_admissions(cls.state, cls.result, cls.journal, cls.checkpoints, cls.pins)

    @classmethod
    def generate_fixture(cls, *, survival=False):
        root = cls.root / ("survival" if survival else "standalone")
        command = [sys.executable, "-B", "-X", "utf8", str(Path(__file__).resolve()), "--emit", str(cls.archive), str(root)]
        if survival:
            command.append("--survival")
        run = subprocess.run(command, capture_output=True, text=True, encoding="utf-8", timeout=30)
        if run.returncode:
            raise AssertionError(run.stdout + run.stderr)
        state, result = (read(root / file) for file in ("state.json", "result.json"))
        fixture = read(root / "fixture.json")
        checkpoints = {int(world): bounds for world, bounds in fixture["checkpoints"].items()}
        return state, result, read_journal(root), checkpoints, fixture["modulePins"]

    def test_pinned_producer_binds_unscoped_bootstrap_and_two_attempt_zero_admissions(self):
        worlds = self.proof["worlds"]
        self.assertEqual([entry["worldGeneration"] for entry in worlds], [6, 7, 8])
        self.assertEqual([entry["scenarioStep"] for entry in worlds],
                         [None, *[{**self.checkpoints[world][2], "requestAttempt": 0} for world in (7, 8)]])
        self.assertEqual({name: image["sha256"] for name, image in self.proof["modules"].items()}, self.pins)
        for entry in worlds:
            before, after = entry["guardLines"]
            self.assertLess(before, entry["registryLine"])
            self.assertLess(entry["registryLine"], entry["probeLine"])
            self.assertLess(entry["probeLine"], after)
            self.assertLess(after, entry["admissionLine"])

    def test_pinned_producer_binds_only_the_declared_survival_reload(self):
        fixture = self.generate_fixture(survival=True)
        proof = verify_admissions(*fixture, load_tags=("survival-after",))
        self.assertEqual([entry["worldGeneration"] for entry in proof["worlds"]], [6, 7])
        reload = proof["worlds"][-1]
        self.assertEqual(reload["scenarioStep"]["requestAttempt"], 0)
        phase = fixture[2][reload["phaseLine"] - 1][1]
        self.assertEqual(phase["name"], "scenario: survival-after-loaded-lifecycle")
        with self.assertRaisesRegex(ValueError, "Expected 3 readback worlds"):
            verify_admissions(*fixture)
        with self.assertRaisesRegex(ValueError, "outside the original pre-request phase scope"):
            verify_admissions(*fixture, load_tags=("baseline",))

    def test_refuses_readback_evidence_from_wrong_scope_module_registry_or_result(self):
        startup, baseline, fed = self.proof["worlds"]
        for defect, diagnostic in (("scope", "scoped LP readback"),
                                   ("fingerprint", "fingerprints changed"),
                                   ("registry", "registration is missing or ambiguous"),
                                   ("probe", "pinned player and readback contract"),
                                   ("guard", "guard changed process, world, scope or event cursor"),
                                   ("result", "differs across original state, result and journal")):
            with self.subTest(defect=defect):
                journal, result = deepcopy(self.journal), deepcopy(self.result)
                if defect == "scope":
                    journal[baseline["probeLine"] - 1][1]["scenarioStep"]["requestAttempt"] = 1
                elif defect == "fingerprint":
                    image = journal[baseline["admissionLine"] - 1][1]["modules"]["devbench.dll"]["fileIdentity"]
                    image["inode"] = str(int(image["inode"]) + 1)
                elif defect == "registry":
                    journal[startup["registryLine"] - 1][1]["result"]["extensions"] *= 2
                elif defect == "probe":
                    journal[fed["probeLine"] - 1][1]["result"]["schemaVersion"] = True
                elif defect == "guard":
                    journal[fed["guardLines"][1] - 1][1]["cursor"] -= 1
                else:
                    result["inspectDependencyAdmission"]["context"]["port"] += 1
                with self.assertRaisesRegex(ValueError, diagnostic):
                    verify_admissions(self.state, result, journal, self.checkpoints, self.pins)


if __name__ == "__main__":
    if len(sys.argv) in (4, 5) and sys.argv[1] == "--emit":
        emit(*(Path(arg).resolve() for arg in sys.argv[2:4]), survival=sys.argv[4:] == ["--survival"])
    else:
        unittest.main()
