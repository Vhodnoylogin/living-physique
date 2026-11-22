"""Validate recorded Autotest SE move-hold custody for Living Physique."""

import math
import re

from compare_live_meal import number, require


FENCED_REVISION = "17a30fbb8eec605722aefeb9c12588fc66ff89e7"
INPUT = {"name": "devbench.input", "version": {"major": 2, "minor": 0}}
FENCE = {"version": 1, "rejectExpiredPress": True, "releaseGenerationArgument": "expectedGeneration"}
CONTROLS = {"forward": "Forward", "back": "Back", "left": "Strafe Left", "right": "Strafe Right"}


def collect_hold(state, step, record, check_sample, match, *, same, integer):
    """Return original input and hold rows using the movement collector's shared validators."""
    world = {"game": state["game"], "worldGeneration": state["ownedWorldGeneration"],
             "runId": state["id"], "port": state["port"]}
    request = step["args"]["request"]
    action_id = request["actionId"]
    duration = request["durationSeconds"]
    require(step.get("tool") == "platform" and step["args"].get("operation") == "input.perform" and
            request.get("domain") == "se-gameplay" and request.get("action") == "move-hold" and
            request.get("locomotion") == record.get("locomotion") == "swimming" and
            request.get("direction") in CONTROLS and CONTROLS[request["direction"]] == record.get("control") and
            number(duration, 2, 50) and number(request.get("minimumTravelGameUnits"), 1e-6, 1e6) and
            same(duration, record.get("requestedDurationSeconds")) and record.get("actionId") == action_id and
            record.get("status") == "completed" and record.get("keyboardNeutral") is True and
            same(record.get("world"), world) and same(state["seMotionAttempts"].get(action_id), record),
            "The original fenced swimming hold is missing, unfinished or belongs to another world")
    capability = state["seMotionCapability"]
    policy = state["configuration"]["se_motion"]
    require(same(capability.get("world"), world) and same(capability.get("fencedHold"), FENCE) and
            capability.get("maximumMaxHoldMs") == 60000 and
            capability["devbenchModule"]["basis"] == "unique loaded module path and stable disk image" and
            capability["devbenchModule"]["sha256"] == policy["devbenchSha256"] and
            capability["observer"]["module"]["sha256"] == policy["locomotionSha256"],
            "The held workout lacks original fenced input and observer admission")

    def edge(action):
        wire, receipt = record[action + "Request"], record[action + "Receipt"]
        require(wire.get("action") == receipt.get("action") == action and
                same(receipt.get("contract"), INPUT) and receipt.get("device") == "keyboard" and
                integer(wire.get("key")) and 1 <= wire["key"] <= 255 and same(wire["key"], receipt.get("scancode")) and
                type(wire.get("owner")) is str and re.fullmatch(r"autotest-motion-[0-9a-f]{32}", wire["owner"]) and
                wire["owner"] == receipt.get("owner") and integer(receipt.get("generation")) and
                integer(receipt.get("frame"), 0) and receipt.get("accepted") is True and receipt.get("pending") is False and
                receipt.get("alreadyHeld", False) is False and receipt.get("released") is (action == "up"),
                "Fenced keyboard acknowledgement differs from its original request")
        line, _ = match(lambda row: tool(row, "input", wire, receipt), "keyboard " + action)
        return line, wire, receipt

    def tool(row, name, args, result):
        return row.get("kind") == "tool" and row.get("tool") == name and same(row.get("args"), args) and same(row.get("result"), result)

    def status(row):
        result = row.get("result", {})
        return (row.get("kind") == "tool" and row.get("tool") == "input" and same(row.get("args"), {"action": "status"}) and
                type(result) is dict and same(result.get("contract"), INPUT) and result.get("device") == "keyboard" and
                result.get("ready") is True and type(result.get("held")) is list)

    completed, _ = match(lambda row: tool(row, "platform", step["args"], record), "fenced workout result")
    down_at, down, press = edge("down")
    up_at, up, release = edge("up")
    generation = press["generation"]
    require(same(up.get("expectedGeneration"), generation) and same(release["generation"], generation) and
            down["owner"] == up["owner"] and down["key"] == up["key"] and
            integer(down.get("maxHoldMs")) and down["maxHoldMs"] == math.ceil((duration + 10)*1000) and
            all(integer(record.get(key)) for key in ("downIntentHostNs", "downAcknowledgedHostNs", "upIntentHostNs")) and
            record["downIntentHostNs"] <= record["downAcknowledgedHostNs"] < record["upIntentHostNs"] and down_at < up_at < completed,
            "Keyboard release did not fence the same original owner, key and generation")

    def sample(summary):
        nonce = summary.get("nonce")
        line, uncooked = match(lambda row: row.get("kind") == "tool" and row.get("tool") == "inspect" and
                              row.get("args", {}).get("requestNonce") == nonce, "nonce-bound fenced sample")
        raw = uncooked["result"]
        player, cell, motion, native = raw["player"], raw["cell"], raw["locomotion"], raw["sample"]
        shape = {"player": player["formId"], "base": player["baseFormId"], "handle": player["runtimeHandle"],
                 "cell": cell["formId"], "worldspace": cell["worldspaceFormId"], "position": player["position"],
                 "moving": motion["moving"], "swimming": motion["swimming"], "producerNs": native["producerMonotonicNs"],
                 "sequence": native["sequence"], "epoch": native["lifecycleEpoch"], "nonce": native["requestNonce"]}
        require(all(same(value, summary.get(key)) for key, value in shape.items()) and motion["swimming"] is True,
                "Fenced motion ledger differs from the original native swimming sample")
        cursor = {"game": world["game"], "worldGeneration": world["worldGeneration"], "session": capability["observer"]["session"],
                  "sequence": native["sequence"], "epoch": native["lifecycleEpoch"], "clock": native["producerMonotonicNs"],
                  "clockId": native["clock"]}
        check_sample(raw, cursor, uncooked["args"], line)
        return line, {"result": raw, "sample": cursor}

    held, settled = record["heldSamples"], record["settled"]
    require(type(held) is list and 3 <= len(held) <= 120 and type(settled) is list and len(settled) == 2,
            "Fenced swim needs original held samples and two post-release observations")
    previous_line, _ = sample(record["baseline"])
    require(record["baseline"].get("moving") is False and previous_line < down_at, "Missing stationary afloat baseline before key down")
    previous_line = down_at
    previous_host = record["downAcknowledgedHostNs"]
    series = []

    def lease(row, remaining):
        if not status(row) or len(row["result"]["held"]) != 1:
            return False
        slot = row["result"]["held"][0]
        return (type(slot) is dict and slot.get("owner") == down["owner"] and same(slot.get("scancode"), down["key"]) and
                same(slot.get("generation"), generation) and same(slot.get("remainingMs"), remaining))

    for observation in held:
        raw_line, item = sample(observation)
        marker_line, _ = match(lambda row: row.get("kind") == "se-motion-held-sample" and row.get("actionId") == action_id and
                               same(row.get("sample"), observation), "fenced held-sample acceptance")
        started, finished = observation["hostRequestedNs"], observation["hostReceivedNs"]
        before, after = observation["leaseBeforeRemainingMs"], observation["leaseAfterRemainingMs"]
        require(same(observation.get("leaseGeneration"), generation) and integer(before) and integer(after) and
                after <= before <= down["maxHoldMs"] and integer(started) and integer(finished) and
                previous_host <= started <= finished <= record["upIntentHostNs"] and previous_line < raw_line < marker_line < up_at,
                "Held samples were not observed in the ordered native key lease")
        match(lambda row: lease(row, before), "native lease before sample", start=previous_line, stop=raw_line)
        match(lambda row: lease(row, after), "native lease after sample", start=raw_line, stop=marker_line)
        series.append({**item, "requestedAtMonotonicNs": started, "receivedAtMonotonicNs": finished})
        previous_line, previous_host = marker_line, finished

    movement_line, _ = match(lambda row: row.get("kind") == "se-motion-completed" and row.get("actionId") == action_id and
                             same(row.get("movement"), record.get("movement")), "completed movement summary")
    neutral_line, _ = match(lambda row: status(row) and row["result"]["held"] == [],
                            "post-release neutral keyboard", start=up_at, stop=movement_line)
    previous_line = neutral_line
    for observation in settled:
        raw_line, _ = sample(observation)
        require(observation.get("moving") is False and previous_line < raw_line < movement_line,
                "Fenced swim lacks ordered stationary samples after key release")
        previous_line = raw_line
    require(math.dist(settled[0]["position"][:2], settled[1]["position"][:2]) <= 3 and movement_line < completed,
            "Post-release swimming position did not settle")
    claims = record["movement"]
    bound = {item["producerNs"]: index for index, item in enumerate(held)}
    begin, end = bound.get(claims.get("firstProducerNs")), bound.get(claims.get("lastProducerNs"))
    require(begin is not None and end is not None and end - begin >= 2, "Reported streak is absent from the original held samples")
    streak = held[begin:end+1]
    gaps = [right["producerNs"] - left["producerNs"] for left, right in zip(streak, streak[1:])]
    distance = math.dist(streak[0]["position"][:2], streak[-1]["position"][:2])
    require(all(item["moving"] for item in streak) and max(gaps) <= 1_500_000_000 and
            all(math.dist(left["position"][:2], right["position"][:2]) > .05 for left, right in zip(streak, streak[1:])) and
            same(claims.get("qualifiedSampleCount"), len(streak)) and same(claims.get("sampleSpanNs"), sum(gaps)) and
            same(claims.get("maximumGapNs"), max(gaps)) and number(claims.get("distanceGameUnits"), request["minimumTravelGameUnits"], 1e9) and
            math.isclose(distance, claims["distanceGameUnits"], rel_tol=1e-12, abs_tol=1e-9),
            "Recorded displacement or streak differs from the original native object positions")
    return series, completed
