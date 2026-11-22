"""Check the original native capture and input behind one matched SE hit."""

from hashlib import sha256
import re

from build_checkpoint_steps import PLAYER
from collect_swim_idle import unique
from collect_swim_movement import integer, same
from compare_live_meal import require
from scenario_receipts import canonical
from swim_fenced_hold import INPUT
from swim_morph_storage import anchor_identity


HIT_FLAGS = ("powerAttack", "sneakAttack", "bashAttack", "blocked")
CONTROL = "Right Attack/Block"


def phase_tool(rows, context, tool, args, result, label):
    return unique(rows, lambda row: row.get("kind") == "tool" and row.get("tool") == tool and
                  same(row.get("scenarioStep"), context) and same(row.get("args"), args) and
                  same(row.get("result"), result), label)[0]


def verify_capture(rows, state, step, context, world, target, weapon, host, accepted_line, response):
    args = step["args"]
    require(context["requestAttempt"] == 1 and args["request"].get("requireEngineHit") is True and
            args["request"].get("action") == "attack", "Expected one ordinary matched attack")
    identity = {"section": "steps", "index": context["index"], "name": step["name"],
                "argsSha256": sha256(canonical(args)).hexdigest()}
    command = "scenario-" + sha256(canonical(identity)).hexdigest()
    attempts = state["engineHitAttempts"]
    require(set(attempts) == {command}, "Expected one original engine hit capture")
    capture = attempts[command]
    capture_id = capture["captureId"]
    require(re.fullmatch(r"[0-9a-f]{32}", capture_id) and capture.get("status") == "verified" and
            capture.get("commandId") == command and capture.get("target") == target and
            capture.get("expectedWeapon") == weapon and same(capture.get("world"), world) and
            same(capture.get("module"), host), "Engine hit capture differs from the pinned world, target, weapon or module")
    arm, finish = capture["arm"], capture["finish"]
    for action, receipt in (("arm", arm), ("finish", finish)):
        require(receipt.get("contract") == "devbench-engine-hit/1" and receipt.get("action") == action and
                type(receipt.get("pid")) is int and receipt["pid"] == world["game"]["pid"] and
                type(receipt.get("processCreatedFileTime100ns")) is int and
                receipt["processCreatedFileTime100ns"] == world["game"]["birth"] and receipt.get("captureId") == capture_id,
                "Engine hit receipt belongs to another process or capture")
    require(all(same(arm.get(key), finish.get(key)) for key in
                ("worldEpoch", "player", "target", "armedQpc", "deadlineQpc", "qpcFrequency")) and
            integer(arm["worldEpoch"], 0) and arm["player"]["form"] == PLAYER["reference"] and arm["target"]["form"] == target and
            all(integer(receipt["handle"]) and receipt["handle"] == capture[role + "Incarnation"]["runtimeHandle"]
                for role, receipt in (("player", arm["player"]), ("target", arm["target"]))) and
            all(capture["playerIncarnation"][key] == capture["targetIncarnation"][key] for key in ("sessionId", "loadGeneration")),
            "Native arm and finish observed different actors or epochs")
    armed, deadline, frequency, pulse, closed, returned = (arm["armedQpc"], arm["deadlineQpc"], arm["qpcFrequency"],
        capture["pulseStartQpc"], finish["closedQpc"], capture["finishReturnedQpc"])
    require(all(integer(value) for value in (armed, deadline, frequency, pulse, closed, returned)) and
            armed <= pulse <= closed <= min(deadline, returned) and finish.get("expired") is False and
            type(finish.get("lossCount")) is int and finish["lossCount"] == 0, "Invalid or lossy native hit capture interval")
    records = finish["records"]
    require(isinstance(records, list) and 0 < len(records) <= 32, "Expected a bounded original native event list")
    tick = armed
    for seq, record in enumerate(records, 1):
        require(integer(record.get("sequence")) and record["sequence"] == seq and integer(record.get("qpcTicks")) and
                tick <= record["qpcTicks"] <= closed and record.get("causeForm") == PLAYER["reference"] and
                record.get("targetForm") == target and integer(record.get("flags"), 0) and record["flags"] <= 255 and
                all(isinstance(record.get(key), str) and re.fullmatch(r"0x[0-9A-F]{8}", record[key])
                    for key in ("sourceForm", "projectileForm")), "Original native hit stream is invalid or out of order")
        tick = record["qpcTicks"]
    matching = [row for row in records if row["qpcTicks"] >= pulse and row["sourceForm"] == weapon]
    require(len(matching) == 1 and matching[0]["flags"] == 0 and matching[0]["projectileForm"] == "0x00000000",
            "Expected exactly one normal melee hit in the native pulse interval")
    event = {**matching[0], **dict.fromkeys(HIT_FLAGS, False)}
    observed = response["combat"]["engineHit"]
    require(same(capture["event"], event) and same(observed["event"], event) and
            all(same(observed.get(key), value) for key, value in {"captureId": capture_id, "worldEpoch": arm["worldEpoch"],
                "pulseStartQpc": pulse, "closedQpc": closed, "qpcFrequency": frequency}.items()),
            "The accepted hit is not the original normal melee event")

    def native_calls(tool, actions):
        return [(line, row) for line, row in rows if row.get("kind") in ("tool", "tool-error") and
                row.get("tool") == tool and row.get("args", {}).get("action") in actions]

    edges = native_calls("engine_hits", {"arm", "finish"})
    taps = [(line, row) for line, row in rows if row.get("kind") in ("tool", "tool-error") and
            row.get("tool") == "input" and row.get("args", {}).get("action") not in ("status", "capabilities")]
    require(len(edges) == 2 and len(taps) == 1, "Expected one arm, one attack input and one finish in the entire phase")
    arm_line, arm_row = edges[0]
    finish_line = phase_tool(edges, context, "engine_hits", {"action": "finish", "captureId": capture_id}, finish, "hit finish")
    window = arm_row["args"].get("maximumMs")
    require(integer(window, 100) and window <= 5000 and 0 < deadline - armed <= window * frequency // 1000 + 1 and
            phase_tool(edges, context, "engine_hits", {"action": "arm", "captureId": capture_id, "targetRef": target,
                       "maximumMs": window}, arm, "hit arm") == arm_line, "Invalid original hit arm request")
    tap_line, tap = taps[0]
    key, receipt = tap["args"].get("key"), response["inputReceipt"]
    owner = "autotest-" + state["id"]
    tap_args = {"device": "keyboard", "action": "tap", "key": key, "owner": owner,
                "durationMs": round(args["request"]["durationSeconds"] * 1000)}
    require(integer(key) and key <= 258 and same(capture["inputReceipt"], receipt) and
            phase_tool(taps, context, "input", tap_args, receipt, "attack input") == tap_line and
            same(receipt.get("contract"), INPUT) and receipt.get("action") == "tap" and
            same(receipt.get("scancode"), key) and receipt.get("stalled", False) is False,
            "Original attack input differs from its accepted keyboard pulse")
    down, up = receipt["down"], receipt["up"]
    require(all(edge.get("owner") == owner and integer(edge.get("generation")) and
                same(edge.get("scancode"), key) and edge.get("accepted") is True and edge.get("pending") is False
                for edge in (down, up)) and down["generation"] == up["generation"] and up.get("released") is True,
            "Original attack input lacks matching acknowledged press and release")
    mapped = [(line, row) for line, row in rows if row.get("tool") == "papyrus" and row.get("kind") == "tool" and
              row["args"].get("script") == "Input" and row["args"].get("function") == "GetMappedKey" and
              row["args"].get("args") == [CONTROL, int(key >= 256)] and row["result"].get("called") is True and
              same(row["result"].get("returned"), key) and same(row.get("scenarioStep"), context)]
    require(len(mapped) == 1 and mapped[0][0] < arm_line, "Attack key lacks its original control mapping")
    verified, proof = unique(rows, lambda row: row.get("kind") == "engine-hit-verified", "verified engine hit record")
    require(same(proof.get("scenarioStep"), context) and all(same(proof.get(k), v) for k, v in capture.items()) and
            arm_line < tap_line < finish_line < verified < accepted_line, "Engine capture or original journal order changed")
    for role, ref in (("player", PLAYER["reference"]), ("target", target)):
        incarnation = capture[role + "Incarnation"]
        anchors = [line for line, row in rows if row.get("kind") == "tool" and row.get("tool") == "inspect" and
                   row.get("args") == {"kind": "world_observer", "refs": [ref]} and same(row.get("scenarioStep"), context) and
                   same(anchor_identity(row["result"], incarnation["runtimeHandle"], {"reference": ref}), incarnation)]
        require(any(line < arm_line for line in anchors) and any(finish_line < line < verified for line in anchors),
                "Original actor observer anchors do not bracket the native capture")
    return {"commandId": command, "captureId": capture_id, "arm": arm_line, "input": tap_line, "finish": finish_line,
            "verified": verified, "accepted": accepted_line}
