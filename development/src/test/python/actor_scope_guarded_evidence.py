"""Read the original guarded actor-scope evidence from the reviewed SE executor."""

from hashlib import sha256
import re

from collect_swim_movement import decode
from compare_live_meal import require
from inventory_readback_admissions import GUARD, PROVIDER, verify_admissions
from scenario_receipts import canonical


TRANSITION = "initialWorldTransition"
BASIS = TRANSITION + " and contiguous native lifecycle; old probe remains invalid"
OBSERVED = "inspect-dependency-observed"
ENVELOPE = "owned-save-lifecycle-envelope"


def same(left, right):
    return canonical(left) == canonical(right)


def read_guard(state, row):
    require(row.get("kind") == GUARD and same(row.get("game"), state["game"]) and
            type(row.get("port")) is int and row["port"] == state["port"] and
            type(row.get("generation")) is int and row["generation"] == 1 and row.get("basis") == BASIS and
            type(row.get("cursor")) is int and row["cursor"] >= 0,
            "Actor scope read lost its original initial-world guard")
    return {"transitionKey": TRANSITION, "game": state["game"], "port": state["port"],
            "worldGeneration": 1, "cursor": row["cursor"]}


def guarded_read(phase, state, args, context, accepted_line, admission_hash, request_ids):
    """Corroborate every poll of the pinned LP provider against its original two guards."""
    groups = {}
    for line, row in phase:
        scope = row.get("scenarioStep", {})
        candidate = row.get("kind") in {GUARD, OBSERVED} or (
            row.get("tool") == "inspect" and (row.get("args") or {}).get("kind") == PROVIDER)
        if not candidate:
            continue
        attempt = scope.get("requestAttempt")
        require(type(attempt) is int and 1 <= attempt <= context["requestAttempt"] and
                same(scope, {**context, "requestAttempt": attempt}),
                "Original guarded actor read has a foreign step or attempt")
        groups.setdefault(attempt, []).append((line, row))
    require(list(groups) == list(range(1, context["requestAttempt"] + 1)),
            "Original actor scope read is missing an ordered guarded poll")
    previous = 0
    for records in groups.values():
        require(len(records) == 4, "Actor scope poll needs two guards, one raw reply and one observation")
        (before_line, before), (line, wire), (_, after), (end, observed) = records
        first, last = read_guard(state, before), read_guard(state, after)
        request_id, reply = wire.get("clientRequestId"), wire.get("result")
        require(previous < before_line and first["cursor"] <= last["cursor"] and
                wire.get("kind") == "tool" and wire.get("tool") == "inspect" and same(wire.get("args"), args) and
                type(request_id) is str and re.fullmatch(r"[0-9a-f]{32}", request_id) and request_id not in request_ids and
                type(reply) is dict and not reply.get("error") and not reply.get("isError") and
                observed.get("kind") == OBSERVED and observed.get("kindName") == PROVIDER and
                observed.get("admissionSha256") == admission_hash and
                observed.get("requestSha256") == sha256(canonical(args)).hexdigest() and
                observed.get("replySha256") == sha256(canonical(reply)).hexdigest() and
                same(observed.get("before"), first) and same(observed.get("after"), last),
                "Actor scope guarded read does not match its original request, reply or cursor")
        previous = end
        request_ids.add(request_id)
    require(line == accepted_line, "Actor scope accepted read is detached from its final guarded poll")


def bootstrap_admission(run, state, journal, first_line, fixture, pair, expected_modules, original):
    # This LP helper verifies the same tagged, held save-pair route for the meal scenarios.
    from collect_survival_meal_attempt import verify_fixture

    bootstrap = [(line, row) for line, row in journal if line < first_line]
    proof = verify_fixture(state, bootstrap, pair, tagged=True)
    require(all(type(journal[line - 1][1].get("port")) is int and
                journal[line - 1][1]["port"] == state["port"] for line in proof["initialLifecycleLines"]),
            "Original actor scope fixture event stream changed its native endpoint")
    result = decode(original(run / "result.json", 32 * 1024 * 1024))
    require(state.get("done") is True and state.get("restored") is True and result.get("restored") is True and
            state.get("scenarioResult") == result.get("scenarioResult") == "passed" and
            state.get("ownedWorldGeneration") == 1 and
            proof["cell"] == {"editorId": fixture["cellEditorId"], "formId": fixture["cell"]} and
            not any(state.get(key) for key in ("ownedLoadHistory", "ownedLoadTransition", "gameRestartHistory",
                                               "gameRestartTransition", "probeFixtureTransition")),
            "Actor scope attempt did not stay in the original first fixture world")
    admission = verify_admissions(state, result, journal,
                                  {1: (proof["readyLine"], first_line, None)}, expected_modules, load_tags=())
    world, = admission["worlds"]
    starts = [(line, row) for line, row in bootstrap if row.get("kind") == "inspect-dependency-admission-started"]
    require(len(starts) == 1 and world["guardLines"][0] < starts[0][0] < world["registryLine"] and
            "scenarioStep" not in starts[0][1] and
            same(starts[0][1].get("context"), state["inspectDependencyAdmission"]["context"]),
            "Missing original guarded actor scope admission start")
    for line in world["guardLines"]:
        read_guard(state, journal[line - 1][1])
    ids = {journal[line - 1][1]["clientRequestId"] for line in (world["registryLine"], world["probeLine"])}
    return {"fixture": proof, "reader": admission}, ids


def verify_initial_world_progress(state, journal, through):
    completion, = [(line, row) for line, row in journal if row.get("kind") == "initial-world-completed"]
    start, recorded = completion
    cursor = head = recorded["transition"]["cursor"]
    for line, row in journal:
        if not start < line <= through:
            continue
        if row.get("kind") == GUARD:
            require(read_guard(state, row)["cursor"] == cursor == head,
                    "Actor scope world guard did not reconcile its original event head")
        if row.get("kind") != ENVELOPE or row.get("transitionKey") != TRANSITION:
            continue
        require(row.get("runId") == state["id"] and same(row.get("game"), state["game"]) and
                type(row.get("port")) is int and row["port"] == state["port"] and
                row.get("loadOrdinal") is None and row.get("restartOrdinal") is None and
                type(row.get("cursorRequested")) is int and row["cursorRequested"] == cursor,
                "Original actor scope world event stream has a gap or changed ownership")
        envelope = row["envelope"]
        events, next_head = envelope["events"], envelope["headSeq"]
        require(type(events) is list and type(next_head) is int and next_head >= max(head, cursor + len(events)),
                "Actor scope producer event head regressed or omitted events")
        head = next_head
        for seq, event in enumerate(events, cursor + 1):
            topic, data = event.get("topic"), event.get("data")
            require(type(event.get("seq")) is int and event["seq"] == seq and type(topic) is str and bool(topic),
                    "Original actor scope event sequence or topic is malformed")
            require(topic != "scene.cellLoaded" and (topic != "lifecycle" or type(data) is dict and
                    data.get("event", data.get("type")) not in {"preLoadGame", "postLoadGame", "newGame"}),
                    "Actor scope world event stream crossed a load or cell transition")
        cursor += len(events)
    require(cursor == head == state[TRANSITION]["cursor"] and not state[TRANSITION].get("worldInvalidated"),
            "Terminal actor scope cursor differs from the original guarded world evidence")
