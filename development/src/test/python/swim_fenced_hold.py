"""Validate recorded Autotest SE move-hold custody for Living Physique."""

import math
import re

from compare_live_meal import number, require


FENCED_REVISION = "17a30fbb8eec605722aefeb9c12588fc66ff89e7"
RECEIPT_REVISION = "4b29fadce26c6846a37d877cc6e32ebb9dd61567"
INPUT = {"name": "devbench.input", "version": {"major": 2, "minor": 0}}
FENCE = {"version": 1, "rejectExpiredPress": True, "releaseGenerationArgument": "expectedGeneration"}
CONTROLS = {"forward": "Forward", "back": "Back", "left": "Strafe Left", "right": "Strafe Right"}


def movement_read_lines(rows, context, baseline_line, record, *, same, integer):
    """Allow only the exact typed read-only controls used by the fenced producer."""
    reads = [(line, row) for line, row in rows if row.get("tool") == "papyrus"]
    if not reads:
        return []
    require(len(reads) == 4 and all(line < baseline_line and row.get("kind") == "tool" and
                                  same(row.get("scenarioStep"), context) for line, row in reads),
            "Unexpected Papyrus calls in the original fenced hold phase")
    exact = (("Game", "IsMovementControlsEnabled", [], "bool", [], True),
             ("Input", "GetMappedKey", ["string", "int"], "int", [record["control"], 0], record["downRequest"]["key"]))
    for (_, described), (_, called), (script, function, parameters, kind, values, expected) in zip(
            reads[::2], reads[1::2], exact, strict=True):
        metadata = described["result"]
        entries = metadata.get("globalFunctions")
        require(isinstance(entries, list), "Original fenced hold is missing native function metadata")
        matches = [entry for entry in entries if isinstance(entry, dict) and
                   str(entry.get("name", "")).casefold() == function.casefold()]
        require(described["args"] == {"action": "describe", "script": script} and
                str(metadata.get("name", "")).casefold() == script.casefold() and len(matches) == 1 and
                matches[0].get("native") is True and str(matches[0].get("returnType", "")).casefold() == kind and
                isinstance(matches[0].get("params"), list) and
                [str(field.get("type", "")).casefold() for field in matches[0]["params"] if isinstance(field, dict)]
                == parameters and len(matches[0]["params"]) == len(parameters),
                "Original fenced hold lacks the exact native control metadata")
        request, result = called["args"], called["result"]
        timeout = request.get("timeoutMs")
        require(integer(timeout) and timeout <= 6000 and
                same(request, {"action": "call", "script": script, "function": function, "args": values,
                               "timeoutMs": timeout}) and result.get("called") is True and
                result.get("returnedType", "").casefold() == kind and same(result.get("returned"), expected),
                "Original control readback differs from the accepted fenced input")
    return [line for line, _ in reads]


def collect_hold(state, step, record, check_sample, match, *, same, integer,
                 producer_revision=FENCED_REVISION, details=None, release_rows=None):
    """Return original input and hold rows using the movement collector's shared validators."""
    require(producer_revision in (FENCED_REVISION, RECEIPT_REVISION), "Unreviewed fenced motion producer")
    modern = producer_revision == RECEIPT_REVISION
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
            number(step.get("timeout"), duration + 18, 86400) and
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

    completed, completed_row = match(lambda row: tool(row, "platform", step["args"], record), "fenced workout result")
    down_at, down, press = edge("down")
    up_at, up, release = edge("up")
    generation = press["generation"]
    require(same(up.get("expectedGeneration"), generation) and same(release["generation"], generation) and
            down["owner"] == up["owner"] and down["key"] == up["key"] and
            integer(down.get("maxHoldMs")) and down["maxHoldMs"] == math.ceil((duration + 10)*1000) and
            all(integer(record.get(key)) for key in ("downIntentHostNs", "downAcknowledgedHostNs", "upIntentHostNs")) and
            record["downIntentHostNs"] <= record["downAcknowledgedHostNs"] < record["upIntentHostNs"] and down_at < up_at < completed,
            "Keyboard release did not fence the same original owner, key and generation")

    def native_sample(line, uncooked):
        raw = uncooked["result"]
        player, cell, motion, native = raw["player"], raw["cell"], raw["locomotion"], raw["sample"]
        shape = {"player": player["formId"], "base": player["baseFormId"], "handle": player["runtimeHandle"],
                 "cell": cell["formId"], "worldspace": cell["worldspaceFormId"], "position": player["position"],
                 "moving": motion["moving"], "swimming": motion["swimming"], "producerNs": native["producerMonotonicNs"],
                 "sequence": native["sequence"], "epoch": native["lifecycleEpoch"], "nonce": native["requestNonce"]}
        require(motion["swimming"] is True, "Fenced motion ledger differs from the original native swimming sample")
        cursor = {"game": world["game"], "worldGeneration": world["worldGeneration"], "session": capability["observer"]["session"],
                  "sequence": native["sequence"], "epoch": native["lifecycleEpoch"], "clock": native["producerMonotonicNs"],
                  "clockId": native["clock"]}
        check_sample(raw, cursor, uncooked["args"], line)
        return shape, {"result": raw, "sample": cursor}

    def sample(summary):
        nonce = summary.get("nonce")
        line, uncooked = match(lambda row: row.get("kind") == "tool" and row.get("tool") == "inspect" and
                              row.get("args", {}).get("requestNonce") == nonce, "nonce-bound fenced sample")
        shape, item = native_sample(line, uncooked)
        require(all(same(value, summary.get(key)) for key, value in shape.items()),
                "Fenced motion ledger differs from the original native swimming sample")
        return line, item

    held, settled = record["heldSamples"], record["settled"]
    require(type(held) is list and 3 <= len(held) <= 120 and type(settled) is list and len(settled) == 2,
            "Fenced swim needs original held samples and two post-release observations")
    baseline_line, _ = sample(record["baseline"])
    require(record["baseline"].get("moving") is False and baseline_line < down_at, "Missing stationary afloat baseline before key down")
    if modern:
        require(type(record.get("evidenceVersion")) is int and record["evidenceVersion"] == 1 and
                type(record.get("commandId")) is str and record["commandId"] and
                not any(key in record for key in ("incompleteSample", "recoveryLeaseStatus", "holdError", "releaseError", "error")),
                "Modern hold is incomplete or lacks its original evidence version")
        match(lambda row: status(row) and row["result"]["held"] == [] and
              same(row["result"], record.get("baselineKeyboardStatus")),
              "original neutral baseline keyboard status", stop=baseline_line)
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
        match(lambda row: lease(row, before) and (not modern or same(row["result"], observation.get("leaseBeforeStatus"))),
              "native lease before sample", start=previous_line, stop=raw_line)
        match(lambda row: lease(row, after) and (not modern or same(row["result"], observation.get("leaseAfterStatus"))),
              "native lease after sample", start=raw_line, stop=marker_line)
        series.append({**item, "requestedAtMonotonicNs": started, "receivedAtMonotonicNs": finished})
        previous_line, previous_host = marker_line, finished

    movement_line, _ = match(lambda row: row.get("kind") == "se-motion-completed" and row.get("actionId") == action_id and
                             same(row.get("movement"), record.get("movement")), "completed movement summary")
    neutral_line, _ = match(lambda row: status(row) and row["result"]["held"] == [] and
                            (not modern or same(row["result"], record.get("releaseKeyboardStatus"))),
                            "post-release neutral keyboard", start=up_at, stop=movement_line)
    previous_line = neutral_line
    if release_rows is None:
        for observation in settled:
            raw_line, _ = sample(observation)
            require(observation.get("moving") is False and previous_line < raw_line < movement_line,
                    "Fenced swim lacks ordered stationary samples after key release")
            previous_line = raw_line
    else:
        context = completed_row.get("scenarioStep")
        require(modern and details is not None and type(context) is dict and context.get("section") == "steps" and
                type(context.get("receiptId")) is str and re.fullmatch(r"[0-9a-f]{32}", context["receiptId"]) and
                integer(context.get("index"), 0) and integer(context.get("requestAttempt")),
                "Post-release route evidence requires the exact accepted movement step context")
        observations, evidence = [], []
        for raw_line, raw_row in release_rows(up_at, completed):
            require(raw_row.get("kind") == "tool", "Post-release route sampling contains a failed native transport")
            require(previous_line < raw_line < movement_line and same(raw_row.get("scenarioStep"), context),
                    "Original post-release route sample crossed its neutral keyboard or movement receipt scope")
            observation, _ = native_sample(raw_line, raw_row)
            observations.append(observation)
            evidence.append({"line": raw_line, **{key: observation[key] for key in
                             ("position", "producerNs", "sequence", "epoch", "nonce", "moving", "swimming")}})
            previous_line = raw_line
        require(same(observations[-2:], settled), "The final raw post-release route samples differ from the settled pair")
        details.update(neutralLine=neutral_line, movementCompletionLine=movement_line, postReleaseSamples=evidence)
    require(all(observation.get("moving") is False for observation in settled) and
            math.dist(settled[0]["position"][:2], settled[1]["position"][:2]) <= 3 and movement_line < completed,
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
    if details is not None:
        span = (settled[-1]["producerNs"]-record["baseline"]["producerNs"])/1e9
        require(number(span, math.nextafter(0., math.inf), step["timeout"]),
                "Fenced producer observation span exceeds its original step timeout")
        details.update(baselineLine=baseline_line, settledLine=previous_line, downLine=down_at, upLine=up_at,
                       firstProducerNs=record["baseline"]["producerNs"], lastProducerNs=settled[-1]["producerNs"],
                       owner=down["owner"], key=down["key"], generation=generation, actionId=action_id,
                       downIntentHostNs=record["downIntentHostNs"], upIntentHostNs=record["upIntentHostNs"])
    return series, completed
