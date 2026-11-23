"""Build or collect an owned short swimming-route probe for a surveyed corridor."""

import argparse
from hashlib import sha256
import json
import math
from pathlib import Path
from statistics import median

from build_checkpoint_steps import PLAYER, equals
from build_swim_series_steps import hold, outer, step
from collect_swim_attempt import reject_extra_actions
from collect_swim_idle import unique, verify_bootstrap, verify_executor
from collect_swim_movement import collect as collect_movement, decode, integer, same
from compare_live_meal import number, require
from compare_save_checkpoint import digest
from scenario_receipts import accepted_response
from swim_fenced_hold import RECEIPT_REVISION


HOLD_SECONDS = 2
GEOMETRY_INSET = 32
START_HALF_WIDTH = 16
POSITION_ROUNDING = .01
HEADING_POSITION_TOLERANCE = 3.
REFS = {"kind": "refs", "formId": PLAYER["reference"]}


def corridor(geometry, index):
    candidates = geometry["terrainAndNavmeshCorridorCandidates"]
    require(integer(index, 0) and index < len(candidates), "Select a corridor from the terrain survey")
    candidate = candidates[index]
    source = geometry["target"]
    start, end = candidate["startXY"], candidate["endXY"]
    limits = candidate["terrainRectangle"]
    require(candidate["fiveParallelLinesWaterNavmeshCovered"] is True and candidate["minimumTerrainDepth"] > 0
            and candidate["screenedWidth"] > 2 * GEOMETRY_INSET and len(limits) == 4
            and all(len(point) == 2 and all(number(value, -1e8, 1e8) for value in point) for point in (start, end))
            and all(number(value, -1e8, 1e8) for value in limits),
            "The corridor must have the original terrain bounds and five surveyed water lines")
    axes = [i for i in range(2) if start[i] != end[i]]
    require(len(axes) == 1 and all(start[i] <= end[i] for i in range(2)),
            "Only a surveyed axis-aligned water segment is supported")
    along = axes[0]
    across = 1 - along
    require(limits[along] == start[along] and limits[along + 2] == end[along] and
            end[along] - start[along] == candidate["length"] and
            limits[across + 2] - limits[across] == candidate["screenedWidth"] and
            (limits[across] + limits[across + 2]) / 2 == start[across],
            "The centerline does not match the surveyed terrain rectangle")
    cell = geometry["cellBounds"]
    require(all(cell["minimumXY"][i] < limits[i] < limits[i + 2] < cell["maximumXY"][i] for i in range(2)),
            "Surveyed water rectangle touches or crosses the original cell boundary")
    inset = GEOMETRY_INSET + POSITION_ROUNDING
    bounds = [[limits[i] + inset, limits[i + 2] - inset] for i in range(2)]
    center = [(a + b) / 2 for a, b in zip(start, end, strict=True)]
    start_window = [[value - START_HALF_WIDTH, value + START_HALF_WIDTH] for value in center]
    require(all(lo < begin < end < hi for (lo, hi), (begin, end) in zip(bounds, start_window, strict=True)),
            "The survey cannot contain the selected centered starting window")
    return {"cell": source["editorId"], "cellFormId": source["form"], "worldspaceFormId": source["world"],
            "axis": along, "surveyedRectangle": limits, "insetBounds": bounds, "startWindow": start_window,
            "minimumSurveyedDepth": candidate["minimumTerrainDepth"]}


def position_checks(path, limits):
    return [(f"{path}.{i}", operation, bound) for i, pair in enumerate(limits)
            for operation, bound in zip(("min", "max"), pair, strict=True)]


def build(geometry, geometry_hash, index, fixture):
    route = corridor(geometry, index)
    require(type(fixture) is dict and set(fixture) == {"saveStem", "essSha256", "skseSha256"} and
            type(fixture["saveStem"]) is str and fixture["saveStem"] and Path(fixture["saveStem"]).name == fixture["saveStem"] and
            all(type(fixture[key]) is str and len(fixture[key]) == 64 and
                all(character in "0123456789abcdef" for character in fixture[key]) for key in ("essSha256", "skseSha256")),
            "Use an exact owned afloat fixture pair")

    def outer_check(label, bounds):
        result = outer(label)
        extra = equals({"result.cell.formId": route["cellFormId"], "result.cell.worldspaceFormId": route["worldspaceFormId"]})
        extra += position_checks("result.player.position", bounds)
        result["assert"] += [{"path": path, operation: value} for path, operation, value in extra]
        return result

    def heading(label, bounds):
        checks = equals({"count": 1, "refs.0.formId": PLAYER["reference"], "refs.0.base.formId": PLAYER["base"],
                         "refs.0.cell.formId": route["cellFormId"], "refs.0.actor.loaded3D": True})
        checks += [("refs.0.rotation.2", "type", "number")]
        return step(label, "inspect", REFS, checks + position_checks("refs.0.position", bounds))

    workouts = []
    for ordinal in (1, 2):
        leg = hold(ordinal, HOLD_SECONDS)
        checks = position_checks("settled.1.position", route["insetBounds"])
        leg["assert"] += [{"path": path, operation: value} for path, operation, value in checks]
        workouts.append(leg)
    return {"schemaVersion": 1, "name": "LP short owned swimming route probe", "cell": route["cell"],
            "fixture": dict(fixture), "swimRouteProbe": {"geometrySha256": geometry_hash, "corridorIndex": index},
            "steps": [outer_check("outerBefore", route["startWindow"]), heading("headingForward", route["startWindow"]),
                      workouts[0], heading("headingBack", route["insetBounds"]), workouts[1],
                      outer_check("outerAfter", route["insetBounds"])]}


def xy_position(sample):
    result = sample["position"]
    require(type(result) is list and len(result) == 3 and all(number(value, -1e8, 1e8) for value in result),
            "Expected an original finite three-dimensional player position")
    return result[:2]


def inside(position, bounds):
    return all(lo <= value <= hi for value, (lo, hi) in zip(position, bounds, strict=True))


def difference(left, right):
    return [b - a for a, b in zip(left, right, strict=True)]


def summarize(movement, route, headings):
    """Use validated original samples. Budgets describe geometry, never a proven longer route."""
    require(len(movement["artifacts"]["workouts"]) == len(movement["postReleaseSamples"]) == len(headings) == 2,
            "Water pilot needs both opposite original holds and release traces")
    legs, offset = [], 0
    axis = route["axis"]
    cross = 1 - axis
    first = xy_position(movement["artifacts"]["outerBefore"]["result"]["player"])
    last = xy_position(movement["artifacts"]["outerAfter"]["result"]["player"])
    require(inside(first, route["startWindow"]) and inside(last, route["insetBounds"]),
            "Original outer player samples do not fit the surveyed start and end bounds")
    for index, (hold_result, post, actor) in enumerate(
            zip(movement["artifacts"]["workouts"], movement["postReleaseSamples"], headings, strict=True), 1):
        holding = hold_result["heldSamples"]
        require(post[-2:] and [row["nonce"] for row in post[-2:]] ==
                [row["nonce"] for row in hold_result["settled"]], "Original release trace lacks both settled observations")
        base = xy_position(hold_result["baseline"])
        observed = xy_position(actor)
        require(math.dist(base, observed) <= HEADING_POSITION_TOLERANCE and
                (index != 1 or inside(base, route["startWindow"])),
                "Heading and initial held baseline were sampled at different positions")
        all_points = [base, *(xy_position(row) for row in holding), *(xy_position(row) for row in post)]
        require(all(inside(point, route["insetBounds"]) for point in all_points),
                "Original swimming or release sample left the surveyed inset")

        samples = []
        for pair in movement["positiveSamplePairs"]:
            if pair["segmentNumber"] != index:
                continue
            a, b = (holding[number - offset - 1] for number in pair["sampleNumbers"])
            delta = difference(xy_position(a), xy_position(b))
            seconds = pair["elapsedProducerSeconds"]
            samples.append((seconds, delta, math.hypot(*delta) / seconds))
        require(samples, "Each requested direction needs an original moving swimming pair")
        elapsed = sum(item[0] for item in samples)
        net = difference(base, all_points[-1])
        held_along = sum(delta[axis] for _, delta, _ in samples)
        held_lateral = sum(delta[cross] for _, delta, _ in samples)
        require(abs(held_along) >= 20 and abs(held_along) > abs(held_lateral) and held_along * net[axis] > 0,
                "The held native samples did not establish travel along the surveyed water axis")
        lo, hi = route["insetBounds"][axis]
        room = hi - base[axis] if held_along > 0 else base[axis] - lo
        held_last, post_first = xy_position(holding[-1]), xy_position(post[0])
        drift = math.dist(xy_position(post[-2]), xy_position(post[-1]))
        yaw = actor["rotation"][2]
        legs.append({"inputDirection": "forward" if index == 1 else "back",
                     "actorYawRadiansBefore": yaw, "sampledActorFacingXY": [math.sin(yaw), math.cos(yaw)],
                     "baselineXY": base, "settledXY": all_points[-1], "netXY": net,
                     "sampledHeldAlongDisplacement": held_along, "sampledHeldLateralDisplacement": held_lateral,
                     "movingPairCount": len(samples), "movingPairSeconds": elapsed,
                     "medianSampleSpeed": median(item[2] for item in samples),
                     "timeWeightedHorizontalSpeed": sum(duration * speed for duration, _, speed in samples) / elapsed,
                     "timeWeightedAlongSpeed": held_along / elapsed,
                     "peakSampledAbsoluteLateralSpeed": max(abs(delta[cross]) / duration for duration, delta, _ in samples),
                     "postReleaseSampleCount": len(post),
                     "postReleaseSampledPathLength": sum(math.dist(xy_position(left), xy_position(right))
                         for left, right in zip(post, post[1:])),
                     "lastHeldToFirstPostReleaseDisplacement": math.dist(held_last, post_first),
                     "settledDrift": drift, "measuredAvailableAxisDistanceFromBaseline": room,
                     "axisOnlyAverageLimitsByRequestedSeconds": {str(seconds): room / seconds for seconds in (30, 40)}})
        offset += len(holding)
    require(legs[0]["sampledHeldAlongDisplacement"] * legs[1]["sampledHeldAlongDisplacement"] < 0,
            "Forward and Back did not produce opposing measured water directions")
    return {"corridor": route, "legs": legs, "outerReturnOffsetXY": difference(first, last),
            "betweenHoldsDriftXY": difference(legs[0]["settledXY"], legs[1]["baselineXY"]),
            "heldPlusReleasedReturnOffsetXY": difference(legs[0]["baselineXY"], legs[1]["settledXY"]),
            "longerRouteQualified": False, "gameQualified": False,
            "scope": "Discrete verified samples. Axis-only distance budgets ignore unsampled motion, lateral drift, "
                     "collision, current, release latency and cumulative displacement in future holds."}


def collect(manifest, geometry_path, ess, skse):
    movement = collect_movement(manifest)
    require(movement["producerRevision"] == RECEIPT_REVISION and movement["workoutMode"] == "fenced-series",
            "Route probe requires the reviewed modern fenced executor")
    inputs = dict(movement["inputs"])

    def original(path, limit=4 * 1024 * 1024):
        require(path.is_file() and 0 < path.stat().st_size <= limit, "Missing or oversized route input: " + path.name)
        raw = path.read_bytes()
        pin = sha256(raw).hexdigest()
        require(inputs.setdefault(str(path), pin) == pin, "A route input changed during collection")
        return raw

    spec = decode(original(manifest, 65536))
    run = (manifest.parent / spec["runState"]["path"]).resolve().parent
    journal_path = (manifest.parent / spec["journal"]["path"]).resolve()
    require(journal_path == run / "steps.jsonl" and (manifest.parent / spec["runState"]["path"]).resolve() == run / "state.json",
            "Route probe requires the original attempt directory")
    archive = (manifest.parent / spec["producerArchive"]["path"]).resolve()
    state = decode(original(run / "state.json", 32 * 1024 * 1024))
    verify_executor(run, state, archive, original)
    scenario = state["scenario"]
    raw_geometry = original(geometry_path)
    geometry = decode(raw_geometry)
    index = scenario["swimRouteProbe"]["corridorIndex"]
    require(same(scenario, build(geometry, sha256(raw_geometry).hexdigest(), index, scenario["fixture"])),
            "Original route declaration differs from the exact surveyed probe")
    route = corridor(geometry, index)
    require(same(movement["cell"], {"formId": route["cellFormId"], "worldspaceFormId": route["worldspaceFormId"]}),
            "Original player locomotion came from a different cell or worldspace")

    journal = [(line, decode(raw)) for line, raw in enumerate(original(journal_path, 64 * 1024 * 1024).splitlines(), 1)]
    phases = [(line, row) for line, row in journal if row.get("kind") == "phase"]
    starts = [unique(phases, lambda row: row.get("name") == "scenario: " + item["name"], item["name"] + " phase")[0]
              for item in scenario["steps"]]
    require(starts == sorted(set(starts)), "Original route steps are out of order")
    for path in (ess, skse):
        pin = digest(path)
        require(inputs.setdefault(str(path), pin) == pin, "Original fixture conflicts with a pinned route input")
    require(verify_bootstrap(state, journal[:starts[0] - 1], ess, skse) == route["cellFormId"],
            "Original afloat save loaded outside the surveyed route")
    expected_movement = {row["stepIndex"]: row["resultLine"] for row in movement["checkpointPositions"]["workouts"]}
    for label in ("outerBefore", "outerAfter"):
        info = movement["checkpointPositions"][label]
        expected_movement[info["stepIndex"]] = info["resultLine"]
    headings, edges, receipts = [], set(), {}
    for index, item in enumerate(scenario["steps"]):
        response, context, receipt, reply = accepted_response(run, state, index, original)
        receipts[item["name"]] = {"receipt": str(receipt), "response": str(reply)}
        start = starts[index]
        stop = next((line for line, _ in phases if line > start), len(journal) + 1)
        phase = [(line, row) for line, row in journal[start:stop - 1] if same(row.get("scenarioStep"), context)]
        if item["tool"] == "inspect":
            unique(phase, lambda row: row.get("kind") == "tool" and row.get("tool") == "inspect" and
                   same(row.get("args"), REFS) and same(row.get("result"), response), "owned heading read")
            actor, = response["refs"]
            require(actor["formId"] == PLAYER["reference"] and actor["base"]["formId"] == PLAYER["base"] and
                    actor["cell"]["formId"] == route["cellFormId"] and actor["actor"]["loaded3D"] is True and
                    number(actor["rotation"][2], -2 * math.tau, 2 * math.tau), "Missing original same-cell actor heading")
            headings.append(actor)
            continue
        accepted = expected_movement[index]
        row = journal[accepted - 1][1]
        require(any(line == accepted for line, _ in phase), "Movement reply escaped the accepted route receipt context")
        if item["tool"] == "test-extension":
            require(same(response, movement["artifacts"][item["name"]]) and row.get("kind") == "test-extension-returned",
                    "Outer receipt differs from the original locomotive observation")
        else:
            require(same(row.get("result"), response), "Accepted hold differs from its original tool reply")
            for action in ("down", "up"):
                line, _ = unique(phase, lambda row: row.get("kind") == "tool" and row.get("tool") == "input"
                                 and same(row.get("args"), response[action + "Request"])
                                 and same(row.get("result"), response[action + "Receipt"]), "original key " + action)
                edges.add(line)
    end = expected_movement[len(scenario["steps"]) - 1]
    motion_reads = movement.get("movementReadLines", ())
    require(len(motion_reads) == 8, "Both route holds require their original movement-control and keyboard mapping reads")
    reject_extra_actions(journal[starts[0]:end], edges, set(), motion_reads=motion_reads)
    report = summarize(movement, route, headings)
    require(all(digest(Path(path)) == value for path, value in inputs.items()), "A route input changed after verification")
    return {"runId": state["id"], "game": movement["game"], "worldGeneration": movement["worldGeneration"],
            "receipts": receipts, "inputs": inputs, **report}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    stage = commands.add_parser("build")
    verify = commands.add_parser("collect")
    for command in (stage, verify):
        for name in ("geometry", "output"):
            command.add_argument("--" + name, type=Path, required=True)
    stage.add_argument("--corridor-index", type=int, required=True)
    stage.add_argument("--fixture", type=Path, required=True)
    for name in ("movement", "fixture-ess", "fixture-skse"):
        verify.add_argument("--" + name, type=Path, required=True)
    args = parser.parse_args()
    if args.command == "build":
        raw = args.geometry.read_bytes()
        fixture = decode(args.fixture.read_bytes())
        result = build(decode(raw), sha256(raw).hexdigest(), args.corridor_index, fixture)
    else:
        result = collect(*(path.resolve() for path in (args.movement, args.geometry, args.fixture_ess, args.fixture_skse)))
    with args.output.open("x", encoding="utf-8") as output:
        output.write(json.dumps(result, indent=2, allow_nan=False) + "\n")


if __name__ == "__main__":
    main()
