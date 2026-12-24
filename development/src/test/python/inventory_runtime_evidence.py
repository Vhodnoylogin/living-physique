"""Bind an archived SE Inventory run to its declared profile and fresh New Game."""

import json
import ntpath
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory

from compare_live_meal import require
from scenario_receipts import canonical


QASMOKE = {"editorId": "QASmoke", "formId": "0x00032AE7"}
MODULES = {"devbench.dll", "livingphysique.dll", "livingphysiquereadbackse.dll"}


# The reviewed archive supplies its pure configuration normalization and the
# native New Game checks. No launcher or client is called by this interpreter.
VERIFY = """
import json
from pathlib import Path
import sys

sys.path.insert(0, sys.argv[1])
from skyrim_autotest.config import configure, P
from skyrim_autotest.qualification_run import _world
from skyrim_autotest.readiness_state import gameplay_ready
from skyrim_autotest.scenarios import json_equal
from skyrim_autotest.startup_ui import invocation_packet, selection

data = json.load(sys.stdin)
configure(data['expectedConfiguration'], base=Path(data['configurationDirectory']))
if not json_equal(P.snapshot(), data['observedConfiguration']):
    raise ValueError('Recorded run configuration differs from the supplied deployment configuration')
state = data['world']
scenario = data['scenario']
_world(state, scenario, 'se')
ready = data['ready']
if not gameplay_ready(ready['scene'], ready['menus'], scenario['cell']):
    raise ValueError('Original ready-world observation is not playable')
if not json_equal(selection(data['startupMenu'], 'Main'), state['newGameStarted']['selection']):
    raise ValueError('Native startup menu selected a different entry')
for record in data['nativeCalls']:
    if not json_equal(record['args'], invocation_packet(record['operation'])):
        raise ValueError('Original native startup request does not match its announced operation')
"""


def same(left, right):
    return canonical(left) == canonical(right)


def one(rows, kind):
    matching = [(line, row) for line, row in rows if row.get("kind") == kind]
    require(len(matching) == 1, f"Expected one original {kind} row")
    return matching[0]


def frozen_initial(state, rows, *, mode="new-game"):
    line, logged = one(rows, "initial-world-completed")
    frozen, current = logged["transition"], state["initialWorldTransition"]
    game = state["game"]
    require("scenarioStep" not in logged and same(game, frozen["beforeGame"]) and same(game, frozen["afterGame"])
            and type(game.get("pid")) is int and game["pid"] > 0 and type(game.get("birth")) is int and game["birth"] > 0
            and ntpath.basename(game["path"]).casefold() == "skyrimse.exe"
            and type(frozen.get("worldGeneration")) is int and frozen["worldGeneration"] == 1
            and frozen.get("mode") == mode and frozen.get("completed") is True,
            "Original initial-world completion does not identify the owned SE process and first world")
    cursor, start, events = frozen["cursor"], frozen["cursorBefore"], frozen["events"]
    require(type(cursor) is int and type(start) is int and 0 <= start < cursor
            and len(events) == cursor - start and all(type(event.get("seq")) is int and event["seq"] == seq
                for seq, event in enumerate(events, start + 1)), "Original initial-world completion has a broken event sequence")
    require(all(same(value, current.get(key)) for key, value in frozen.items() if key not in ("cursor", "events"))
            and type(current.get("cursor")) is int and current["cursor"] >= cursor
            and same(events, current["events"][:len(events)]),
            "Retained initial-world state differs from its original completion")
    return line, frozen


def original_lifecycle(state, rows, until, frozen, *, tagged):
    cursor, observed, lines = frozen["cursorBefore"], [], []
    expected_key = "initialWorldTransition" if tagged else None
    for line, row in rows:
        if line >= until:
            break
        if row.get("kind") != "owned-save-lifecycle-envelope" or row.get("transitionKey") != expected_key:
            continue
        require(row.get("runId") == state["id"] and same(row.get("game"), state["game"])
                and row.get("loadOrdinal") is None and row.get("restartOrdinal") is None
                and "scenarioStep" not in row, "Initial-world lifecycle envelope refers to another run, process or transition")
        envelope = row["envelope"]
        events = envelope["events"]
        head = envelope["headSeq"]
        require(type(row.get("cursorRequested")) is int and row["cursorRequested"] == cursor and type(head) is int
                and head >= cursor and type(events) is list and all(type(event.get("seq")) is int and event["seq"] == seq
                    for seq, event in enumerate(events, cursor + 1)), "Original initial-world lifecycle journal contains a cursor gap")
        cursor += len(events)
        require(cursor <= head, "Original initial-world lifecycle envelope exceeds its producer head")
        lines.append(line)
        observed.extend(events)
    require(lines and cursor == frozen["cursor"] and same(observed, frozen["events"]),
            "Native lifecycle envelopes do not corroborate the original initial-world completion")
    return lines


def native_startup_calls(rows, request_line):
    calls = []
    for operation in ("select-new", "confirm-new"):
        intended = [(line, row) for line, row in rows if row.get("kind") == "startup-ui-intent" and row.get("operation") == operation]
        completed = [(line, row) for line, row in rows if row.get("kind") == "startup-ui-invocation" and row.get("operation") == operation]
        require(len(intended) == len(completed) == 1, "Expected one original native New Game invocation per action")
        (start, intent), (end, marker) = intended[0], completed[0]
        require(start < end and (end < request_line if operation == "select-new" else request_line < start)
                and marker.get("acceptedAsWorldReadiness") is False and marker.get("transport") == "devbench-gfx-main-menu/1",
                "Original New Game invocation order or transport changed")
        messages = [(line, row) for line, row in rows if start < line < end and row.get("tool") == "gfx"
                    and same(row.get("args"), intent.get("arguments"))]
        require(len(messages) == 1 and messages[0][1].get("kind") == "tool" and intent.get("tool") == "gfx"
                and marker.get("receipt", {}).get("ok") is True and same(messages[0][1].get("result"), marker["receipt"]),
                "Original native New Game call and invocation receipt differ")
        calls.append({"operation": operation, "args": intent["arguments"], "line": messages[0][0]})
    return calls


def fixture_route(state, bootstrap, started_line, initial_line):
    source_line, source = one(bootstrap, "gameplay-new-game-initial-world-ready")
    world = source.get("scene", {})
    cell = world.get("cell", {}).get("editorId")
    require(started_line < source_line < initial_line and source.get("subjectStarted") is False
            and world.get("playerLoaded") is True and type(cell) is str and cell and source.get("requestedFixtureCell") == "QASmoke",
            "Original post-New-Game fixture starting cell is unavailable")
    between = [(line, row) for line, row in bootstrap if source_line < line < initial_line]
    console = [(line, row) for line, row in between if row.get("tool") == "console" and row.get("args", {}).get("action") == "exec"]
    if cell == "QASmoke":
        line, skipped = one(between, "gameplay-cell-transition-skipped")
        require(skipped.get("cell") == "QASmoke" and world["cell"].get("formId") == QASMOKE["formId"] and not console,
                "Original QASmoke startup should have skipped the fixture transfer")
        return {"transport": "already-in-fixture", "line": line}
    line, request = one(between, "gameplay-fixture-cell-requested")
    require(request.get("cell") == "QASmoke" and request.get("afterInitialNewGameWorld") is True
            and request.get("subjectStarted") is False, "Original QASmoke fixture transfer does not belong to this New Game")
    if state["configuration"].get("se_fixture_transition") is None:
        require(len(console) == 1 and console[0][0] < line and console[0][1].get("kind") == "tool"
                and console[0][1]["args"].get("command") == "coc QASmoke",
                "Original configured console transfer to QASmoke is unavailable")
        return {"transport": "console-fixture-transfer", "line": console[0][0]}
    arrived_line, arrived = one(between, "fixture-transition-arrival-verified")
    native = arrived["snapshot"]
    require(not console and line < arrived_line and request.get("transport") == "native-marker-moveto"
            and same(native, state.get("fixtureTransition")) and native.get("recipe") == "qasmoke-marker-moveto-v1"
            and native.get("status") == "arrived" and native.get("runId") == state["id"] and same(native.get("game"), state["game"])
            and all(native.get(key) is True for key in ("nativeCallAttempted", "nativeCallbackReturned", "cellReadinessVerified"))
            and native.get("subjectStarted") is False and all(native.get("destinationScene", {}).get("cell", {}).get(key) == value
                    for key, value in QASMOKE.items()), "Original native marker transfer or QASmoke arrival differs")
    return {"transport": "native-marker-moveto", "line": line, "arrivalLine": arrived_line}


def verify_runtime_startup(state, scenario, rows, first_step_line, approved_config, approved_profile, archive_bytes, *, tagged):
    bootstrap = [(line, row) for line, row in rows if line < first_step_line]
    require(scenario.get("startMode") == "new-game" and scenario.get("cell") == QASMOKE["editorId"] and not scenario.get("fixture")
            and state.get("configuration", {}).get("se_new_game_ui") is True,
            "Runtime Inventory evidence requires the declared native New Game and standalone QASmoke fixture")
    initial_line, frozen = frozen_initial(state, bootstrap)
    lifecycle_lines = original_lifecycle(state, bootstrap, initial_line, frozen, tagged=tagged)
    menu_line, menu = one(bootstrap, "new-game-native-menu")
    request_line, request = one(bootstrap, "new-game-request")
    started_line, started = one(bootstrap, "gameplay-new-game-started")
    ready_line, ready = one(bootstrap, "gameplay-ready")
    new = state["newGameStarted"]
    health = request["before"]
    loaded = [event for event in new["events"] if event["topic"] == "scene.cellLoaded"
              and isinstance(event.get("data", {}).get("cell"), str) and event["data"]["cell"] not in ("", "VRPlayroom01")]
    require(menu_line < request_line < started_line < initial_line < ready_line and menu.get("papyrusUsed") is False
            and request.get("transport") == "devbench-gfx-main-menu/1" and health.get("ok") is True
            and health.get("pid") == state["game"]["pid"] and health.get("port") == state["port"]
            and health.get("exe") == "SkyrimSE.exe" and health.get("vr") is False
            and type(request.get("afterSeq")) is int and same(request.get("selection"), new["selection"])
            and all(event["seq"] > request["afterSeq"] for event in new["events"])
            and same(started.get("events"), loaded),
            "Original New Game request, process and observed world are not bound")
    calls = native_startup_calls(bootstrap, request_line)
    require(menu_line < calls[0]["line"] and calls[1]["line"] < started_line,
            "Original New Game confirmation occurred outside the startup window")
    route = fixture_route(state, bootstrap, started_line, initial_line)
    scene = ready["scene"]
    initial_cell = frozen["scene"]["cell"]
    current = state["gameplayBootstrap"]
    require(all(scene["cell"].get(key) == value == initial_cell.get(key) for key, value in QASMOKE.items())
            and current.get("startMode") == "new-game" and current.get("startupSelection") == "platform"
            and current.get("loadedFixture") is False, "Original ready world is outside the declared QASmoke startup")
    ping_line, ping = one(bootstrap, "mo2-ping")
    active = ping["result"]
    config = state["configuration"]
    require(ping_line < menu_line and state["preflight"].get("profile") == approved_profile
            and state["preflight"].get("gameEdition") == "se" and state.get("testProfileName") == "Autotest-" + state["id"]
            and active.get("profile") == state["testProfileName"] and active.get("ok") is True and active.get("game") == "SkyrimSE"
            and all(ntpath.normcase(ntpath.normpath(active.get(field, ""))) == ntpath.normcase(ntpath.normpath(config[path_key]))
                    for field, path_key in (("modsPath", "mods"), ("overwrite", "overwrite"))),
            "Original MO2 session differs from the supplied source profile or configured instance")
    data = {"expectedConfiguration": approved_config["configuration"], "configurationDirectory": str(approved_config["directory"]),
            "observedConfiguration": config, "scenario": scenario, "ready": ready, "startupMenu": menu["snapshot"],
            "nativeCalls": calls, "world": {**{key: state[key] for key in ("game", "newGameStarted", "ownedWorldGeneration")},
                                           "initialWorldTransition": frozen}}
    with TemporaryDirectory(prefix="lp-inventory-runtime-") as temporary:
        archive = Path(temporary) / "executor.zip"
        archive.write_bytes(archive_bytes)
        result = subprocess.run([sys.executable, "-I", "-B", "-X", "utf8", "-c", VERIFY, str(archive)],
                                input=json.dumps(data, allow_nan=False), capture_output=True, encoding="utf-8", timeout=20)
    require(result.returncode == 0, "Reviewed executor refused the original New Game or configuration evidence: "
            + (result.stderr.strip().splitlines() or ["no diagnostic"])[-1])
    admission = config["inspect_dependencies"]["living_physique_actor_v1"]
    modules = {name.casefold(): checksum for name, checksum in admission["modules"].items()}
    require(modules.keys() == MODULES, "Recorded LP configuration must pin the core, sidecar and DevBench modules")
    return {"initialWorldLine": initial_line, "readyLine": ready_line, "worldGeneration": frozen["worldGeneration"],
            "mo2Line": ping_line, "sourceProfile": approved_profile, "testProfile": state["testProfileName"],
            "nativeCalls": calls, "fixtureRoute": route, "originalLifecycleLines": lifecycle_lines, "cell": QASMOKE,
            "expectedModules": modules}


def verify_runtime_saves(state, observations, pairs, hashes, generation):
    records = state.get("ownedSaves")
    require(type(records) is dict and set(records) == {"baseline", "fed"},
            "Expected both original save records from the Inventory attempt")
    result = {}
    for tag, load in zip(("baseline", "fed"), state["ownedLoadHistory"], strict=True):
        record = records[tag]
        save = observations[f"{tag}-owned-pair"]["response"]["save"]
        loaded = observations[f"{tag}-loaded-lifecycle"]["response"]["lifecycle"]
        require(record.get("completed") is True and record.get("ownedByAttempt") is True and record.get("stem") == save["stem"]
                and same(record.get("sourceGame"), state["game"]) and type(record.get("sourceWorldGeneration")) is int
                and record["sourceWorldGeneration"] == generation and same(record.get("cell"), QASMOKE)
                and same(save.get("cell"), QASMOKE) and same(load.get("destinationCell"), QASMOKE)
                and same(loaded.get("destinationCell"), QASMOKE)
                and all(load.get("scene", {}).get("cell", {}).get(key) == value for key, value in QASMOKE.items()),
                "Original Inventory save or reload changed its process, starting world or QASmoke cell")
        files = record.get("files", {})
        require(set(files) == {"ess", "skse"} and all(same(files[ext], {"sha256": hashes[tag][ext + "Sha256"],
                    "bytes": path.stat().st_size}) for ext, path in zip(("ess", "skse"), pairs[tag], strict=True)),
                "Original Inventory saved file record differs from the verified pair")
        result[tag] = {"stem": save["stem"], "sourceWorldGeneration": generation,
                       "loadedWorldGeneration": loaded["worldGeneration"], "cell": QASMOKE, "files": files}
    return result
