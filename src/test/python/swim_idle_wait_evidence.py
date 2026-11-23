"""Bind one ordinary wait to its original scenario journal.

The caller pins the run files and verifies the accepted StepReceipt. This helper
checks its request-attempt context against the producer's durable intent,
native call, independent scene/menu samples, outcome and saved attempt. It does
not qualify a safe waiting place, Survival state, idle movement or LP results.
"""

from hashlib import sha256
import math
import re

from compare_live_meal import number, require
from scenario_receipts import canonical


PRODUCER_REVISION = "4b29fadce26c6846a37d877cc6e32ebb9dd61567"
HOURS = 24
TOLERANCE_GAME_HOURS = .1
MAX_NATIVE_FLOAT = 3.4028234663852886e38
MAX_MONOTONIC = math.nextafter(float(2**63), 0.)
BENIGN_MENUS = frozenset({"HUD Menu", "Cursor Menu", "Fader Menu", "Mist Menu"})


def same(left, right):
    return canonical(left) == canonical(right)


def _ready(scene, menus):
    """Exact frozen producer readiness rules, including its official adapter."""
    if type(scene) is not dict or type(scene.get("cell")) is not dict:
        return False
    cell = scene["cell"].get("editorId")
    if (scene.get("playerLoaded") is not True or type(cell) is not str or
            re.fullmatch(r"[A-Za-z0-9_]+", cell) is None or cell == "VRPlayroom01" or
            type(menus) is not dict or menus.get("messageBoxOpen") is not False):
        return False
    names = menus.get("openMenus")
    if type(names) is not list or any(type(name) is not str for name in names) or len(set(names)) != len(names):
        return False
    if menus.get("menuObservationContract") == "official-menu-blockedBy":
        blockers = menus.get("blockedBy", [])
        return (type(blockers) is list and not blockers and all(name in BENIGN_MENUS for name in names))
    states = menus.get("menuStates")
    if (type(states) is not list or len(states) != len(names) or
            any(type(row) is not dict or type(row.get("name")) is not str for row in states) or
            {row["name"] for row in states} != set(names)):
        return False
    for row in states:
        fields = ("alwaysOpen", "pausesGame", "modal", "usesCursor", "usesMenuContext", "freezeFramePause")
        if (row.get("available") is not True or any(type(row.get(key)) is not bool for key in fields) or
                row["name"] == "Console" or row["pausesGame"] or row["modal"] or row["freezeFramePause"] or
                not row["alwaysOpen"] and (row["usesCursor"] or row["usesMenuContext"])):
            return False
    return True


def verify_wait(rows, state, args, response, context, expected_cell, *, expected_hours=HOURS, world_generation=None):
    """Return measured calendar/monotonic bounds for one original accepted wait.

    ``rows`` contains (one-based line, original row) pairs; ``context`` is the
    final StepReceipt request context from scenario_receipts.accepted_response.
    The caller independently pins the reviewed producer and requested duration.
    """
    rows = list(rows)
    require(rows and all(type(line) is int and line > 0 and type(row) is dict for line, row in rows) and
            [line for line, _ in rows] == sorted({line for line, _ in rows}), "Invalid original wait journal lines")
    require(type(context) is dict and set(context) == {"receiptId", "section", "index", "requestAttempt"} and
            type(context.get("receiptId")) is str and re.fullmatch(r"[0-9a-f]{32}", context["receiptId"]) and
            context.get("section") == "steps" and type(context.get("index")) is int and context["index"] >= 0 and
            type(context.get("requestAttempt")) is int and context["requestAttempt"] == 1,
            "Wait requires one original main-scenario receipt attempt")
    index = context["index"]
    steps = state["scenario"]["steps"]
    require(index < len(steps), "Wait receipt index is outside the original scenario")
    step = steps[index]
    require(step.get("tool") == "platform" and same(step.get("args"), args) and step.get("poll") in (None, False) and
            type(step.get("assert")) is list and step["assert"], "Wait differs from the asserted nonpolling original step")
    request = args.get("request", {})
    require(type(expected_hours) is int and 1 <= expected_hours <= 100_000, "Expected an explicit valid native wait duration")
    require(set(args) == {"operation", "request"} and args.get("operation") == "input.perform" and
            type(request) is dict and set(request) == {"action", "actionId", "hours", "toleranceGameHours"} and
            request.get("action") == "wait_game_hours" and type(request.get("actionId")) is str and
            re.fullmatch(r"[a-z][a-z0-9-]{0,63}", request["actionId"]) and type(request.get("hours")) is int and
            request["hours"] == expected_hours and number(request.get("toleranceGameHours"), TOLERANCE_GAME_HOURS, TOLERANCE_GAME_HOURS),
            f"Expected the exact ordinary {expected_hours}-hour wait request")
    require(type(expected_cell) is str and re.fullmatch(r"0x[0-9A-F]{8}", expected_cell) and int(expected_cell, 16) != 0,
            "Expected a canonical nonzero waiting cell")
    action_id = request["actionId"]
    identity = {"section": "steps", "index": index, "name": step["name"],
                "argsSha256": sha256(canonical(args)).hexdigest()}
    command_id = "scenario-" + sha256(canonical(identity)).hexdigest()
    final_generation = state["ownedWorldGeneration"]
    generation = final_generation if world_generation is None else world_generation
    require(type(final_generation) is int and type(generation) is int and 1 <= generation <= final_generation,
            "Expected an owned waiting world in the original run")
    world = {"runId": state["id"], "game": state["game"], "worldGeneration": generation, "port": state["port"]}
    require(type(world["runId"]) is str and world["runId"] and type(world["game"]) is dict and
            type(world["game"].get("pid")) is int and world["game"]["pid"] > 0 and
            type(world["worldGeneration"]) is int and world["worldGeneration"] > 0 and
            type(world["port"]) is int and 0 < world["port"] <= 65535 and
            same(response.get("evidence"), {**world, "actionId": action_id, "commandId": command_id}),
            "Wait belongs to another run, owned game, world, endpoint or command")
    wait = response["wait"]
    require(wait.get("completed") is True and wait.get("nativeCompleted") is True and
            type(wait.get("requestedGameHours")) is int and wait["requestedGameHours"] == expected_hours and
            same(wait.get("toleranceGameHours"), request["toleranceGameHours"]), "Incomplete native wait completion")
    before, after = wait["before"], wait["after"]
    for sample in (before, after):
        require(type(sample) is dict and set(sample) == {"daysPassed", "gameHour", "cellFormId", "requestedAtMonotonic", "receivedAtMonotonic"} and
                number(sample.get("daysPassed"), 0, MAX_NATIVE_FLOAT) and number(sample.get("gameHour"), 0, 24) and
                number(sample.get("requestedAtMonotonic"), 0, MAX_MONOTONIC) and
                number(sample.get("receivedAtMonotonic"), sample["requestedAtMonotonic"], MAX_MONOTONIC) and
                sample.get("cellFormId") == expected_cell, "Invalid independent wait calendar sample or changed cell")
    elapsed = (after["daysPassed"] - before["daysPassed"]) * 24
    error = abs((elapsed - (after["gameHour"] - before["gameHour"]) + 12) % 24 - 12)
    require(before["receivedAtMonotonic"] <= after["requestedAtMonotonic"] and elapsed > 0 and
            abs(elapsed - expected_hours) <= TOLERANCE_GAME_HOURS and error <= TOLERANCE_GAME_HOURS and
            number(wait.get("elapsedGameHours"), 0, 2 * expected_hours) and abs(wait["elapsedGameHours"]-elapsed) <= 1e-9 and
            number(wait.get("clockDisagreementGameHours"), 0, 12) and abs(wait["clockDisagreementGameHours"]-error) <= 1e-9,
            "Wait elapsed days, hour clock or monotonic brackets disagree")
    entry = state["gameWaitAttempts"][action_id]
    receipt = entry.get("receipt")
    require(type(receipt) is dict and receipt.get("completed") is True and type(receipt.get("hours")) is int
            and receipt["hours"] == expected_hours,
            "Missing original native completion receipt")
    intent = {"commandId": command_id, "actionId": action_id, "world": world,
              "phase": "scenario: " + step["name"], "request": request, "before": before, "status": "intent"}
    expected_entry = {**intent, "status": "verified", "receipt": receipt,
                      "observation": wait, "reasonCode": "elapsed-time-observed"}
    require(same(entry, expected_entry) and
            sum(row.get("commandId") == command_id for row in state["gameWaitAttempts"].values()) == 1,
            "Saved wait attempt is unfinished, replayed or differs from original evidence")
    scoped = [(line, row) for line, row in rows if same(row.get("scenarioStep"), context)]

    def unique(predicate, label, *, global_rows=False):
        found = [(line, row) for line, row in (rows if global_rows else scoped) if predicate(row)]
        require(len(found) == 1, "Expected one original " + label)
        line, row = found[0]
        require(same(row.get("scenarioStep"), context), "Foreign scenario receipt context for " + label)
        return line, row

    def tool(row, name, wire, result):
        return row.get("kind") == "tool" and row.get("tool") == name and same(row.get("args"), wire) and same(row.get("result"), result)

    intent_line, intent_row = unique(lambda row: row.get("kind") == "game-wait-intent" and row.get("actionId") == action_id,
                                     "durable wait intent", global_rows=True)
    require(all(same(intent_row.get(key), value) for key, value in intent.items()), "Durable wait intent differs from saved command")
    native_line, _ = unique(lambda row: row.get("kind") in {"tool", "tool-error"} and row.get("tool") == "wait", "native wait call")
    require(any(line == native_line and tool(row, "wait", {"hours": expected_hours}, receipt) for line, row in scoped),
            "Native wait call differs from its exact hours-only completion")
    outcome_line, outcome = unique(lambda row: row.get("kind") == "game-wait-outcome" and row.get("actionId") == action_id,
                                   "durable wait outcome", global_rows=True)
    require(outcome.get("status") == "verified" and outcome.get("reasonCode") == "elapsed-time-observed" and
            type(outcome.get("requestedGameHours")) is int and outcome["requestedGameHours"] == expected_hours and
            same(outcome.get("elapsedGameHours"), wait["elapsedGameHours"]), "Durable wait outcome differs from measured passage")
    platform_line, _ = unique(lambda row: tool(row, "platform", args, response), "accepted wait platform result")
    scenes = [(line, row) for line, row in scoped if row.get("kind") == "tool" and row.get("tool") == "inspect" and
              same(row.get("args"), {"kind": "scene"})]
    menus = [(line, row) for line, row in scoped if row.get("kind") == "tool" and row.get("tool") == "menu"]
    require(len(scenes) == len(menus) == 2, "Wait needs exactly two original native scene/menu pairs")
    sample_lines = []
    for sample, (scene_line, scene_row), (menu_line, menu_row) in zip((before, after), scenes, menus, strict=True):
        scene, menu = scene_row["result"], menu_row["result"]
        official = state.get("readinessApi", {}).get("contract") == "official-menu-blockedBy"
        menu_args = {"action": "list"} if official else {"action": "list", "includeFlags": True}
        require(same(menu_row.get("args"), menu_args) and
                (not official or menu.get("menuObservationContract") == "official-menu-blockedBy") and _ready(scene, menu) and
                all(same(scene.get(key), sample[key]) for key in ("daysPassed", "gameHour")) and
                type(scene["cell"].get("formId")) is str and
                re.fullmatch(r"0x[0-9A-Fa-f]{1,8}", scene["cell"]["formId"]) and
                f"0x{int(scene['cell']['formId'], 16):08X}" == expected_cell and scene_line < menu_line,
                "Raw wait scene/menu pair is blocked, foreign or differs from embedded calendar")
        sample_lines.extend((scene_line, menu_line))
    before_scene, before_menu, after_scene, after_menu = sample_lines
    require(before_scene < before_menu < intent_line < native_line < after_scene < after_menu < outcome_line < platform_line,
            "Wait original intent, native call and independent samples are out of order")
    allowed_tools = {before_scene, before_menu, native_line, after_scene, after_menu, platform_line}
    require(all(row.get("kind") not in {"tool", "tool-error"} or
                line in allowed_tools and same(row.get("scenarioStep"), context)
                for line, row in rows if before_scene <= line <= platform_line),
            "Unexpected tool call or failed/repeated native request inside the wait receipt")
    return {"actionId": action_id, "commandId": command_id, "world": world, "cellFormId": expected_cell,
            "startDay": before["daysPassed"], "endDay": after["daysPassed"], "elapsedGameHours": elapsed,
            "beforeRequestedAtMonotonic": before["requestedAtMonotonic"],
            "beforeReceivedAtMonotonic": before["receivedAtMonotonic"],
            "afterRequestedAtMonotonic": after["requestedAtMonotonic"],
            "afterReceivedAtMonotonic": after["receivedAtMonotonic"],
            "lines": {"beforeScene": before_scene, "beforeMenu": before_menu, "intent": intent_line,
                      "native": native_line, "afterScene": after_scene, "afterMenu": after_menu,
                      "outcome": outcome_line, "platform": platform_line}}
