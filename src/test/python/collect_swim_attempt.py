"""Bind original LP cache/save/calendar checkpoints to one checked swim opportunity.

Outputs feed compare_swimming_capture.py unchanged. Recorded custody does not
qualify ordinary input, an actual water fixture, deployment or visible geometry.
"""
import argparse
from copy import deepcopy
from hashlib import sha256
import json
import math
from pathlib import Path
import re

from collect_swim_movement import collect as collect_movement, decode, integer, same
from compare_live_meal import require
from compare_observed_activity import checkpoint
from compare_save_checkpoint import digest, verify_pair
from compare_swimming_capture import continuous_scene_days


SCENES = {"before": "sceneBefore", "swimStart": "sceneSwimStart", "swimEnd": "sceneSwimEnd", "after": "sceneAfter"}
ORDER = ("outerBefore", "sceneBefore", "beforePlayer", "beforeSave", "sceneSwimStart", "workout",
         "sceneSwimEnd", "afterSave", "afterPlayer", "sceneAfter", "outerAfter")
SAVE_BASIS = "SKSE save event + stable exclusive-readable owned ESS/SKSE pair"
PLAYER_ARGS = {"kind": "living_physique_actor", "actorFormId": "0x00000014", "readSurvivalGlobals": False}
PLAYER_KINDS = ("living_physique_actor", "living_physique_actor_v1")


def collect(manifest_path):
    manifest_path = Path(manifest_path).resolve()
    require(manifest_path.is_file() and 0 < manifest_path.stat().st_size <= 65536, "Missing or oversized attempt manifest")
    data = manifest_path.read_bytes()
    spec, root = decode(data), manifest_path.parent
    require(type(spec.get("schemaVersion")) is int and spec["schemaVersion"] == 1, "Unsupported swim attempt manifest")
    inputs = {str(manifest_path): sha256(data).hexdigest()}
    paths = {}

    def pinned(label, structured=True, limit=32*1024*1024):
        pin = spec[label]
        require(type(pin) is dict and type(pin.get("path")) is str and type(pin.get("sha256")) is str and
                re.fullmatch(r"[0-9a-f]{64}", pin["sha256"]), "Missing exact attempt input pin: " + label)
        path = (root/pin["path"]).resolve()
        require(path.is_file() and 0 < path.stat().st_size <= limit, "Missing or oversized attempt input: " + label)
        require(digest(path) == pin["sha256"], "Changed attempt input: " + label)
        inputs[str(path)], paths[label] = pin["sha256"], path
        return decode(path.read_bytes()) if structured else path

    pinned("movementManifest", limit=65536)
    movement = collect_movement(paths["movementManifest"])
    for path, value in movement["inputs"].items():
        require(path not in inputs or inputs[path] == value, "Conflicting original input pins")
        inputs[path] = value
    movement_spec = decode(paths["movementManifest"].read_bytes())
    movement_root = paths["movementManifest"].parent
    state_path = (movement_root/movement_spec["runState"]["path"]).resolve()
    journal_path = (movement_root/movement_spec["journal"]["path"]).resolve()
    state = decode(state_path.read_bytes())
    scenario = state["scenario"]
    require(state["id"] == movement["runId"] and same(state["game"], movement["game"]), "Movement and attempt run identities differ")
    lines = journal_path.read_text(encoding="utf-8").splitlines()
    journal = [(index+1, decode(line.encode("utf-8"))) for index, line in enumerate(lines)]
    phases = [(index, row) for index, row in journal if row.get("kind") == "phase"]
    retained, artifacts, selected, positions = {}, {}, {}, {}
    reader_kind = None

    def retain(index, row):
        retained[index] = {"line": index, "originalLine": lines[index-1], "row": row}

    def phase(step):
        matches = [(index, row) for index, row in phases if row.get("name") == "scenario: " + step["name"]]
        require(len(matches) == 1, "Expected one original phase for " + step["name"])
        start, row = matches[0]
        end = next((index for index, _ in phases if index > start), len(journal)+1)
        for index, item in journal:
            if start <= index < end: retain(index, item)
        return start, end

    for label in ("outerBefore", "workout", "outerAfter"):
        wrapper = movement["artifacts"][label]
        step_id = wrapper["evidence"]["step"]
        index = step_id["index"]
        start, end = phase(scenario["steps"][index])
        # The movement collector already checked the original intent, every raw
        # reply, acceptance markers and return. Require their phase membership too.
        relevant = [entry for entry in movement["originalJournalRows"] if
                    entry["row"].get("kind") == "test-extension-returned" and
                    same(entry["row"].get("evidence"), wrapper["evidence"])]
        require(len(relevant) == 1 and start < relevant[0]["line"] < end, "Movement result escaped its original phase")
        positions[label] = {"stepIndex": index, "phaseLine": start, "resultLine": relevant[0]["line"], "phaseEnd": end}

    for label in ("sceneBefore", "beforePlayer", "beforeSave", "sceneSwimStart",
                  "sceneSwimEnd", "afterSave", "afterPlayer", "sceneAfter"):
        result = pinned(label, limit=4*1024*1024)
        artifacts[label] = result
        index = spec[label].get("stepIndex")
        require(integer(index, 0) and index < len(scenario["steps"]), "Missing original main-scenario step index: " + label)
        step = scenario["steps"][index]
        require(type(step.get("assert")) is list and step["assert"] and step.get("poll") in (None, False, True),
                "Attempt checkpoints require explicitly asserted original steps")
        checks = [check for check in state["checks"] if check.get("name") == step["name"]]
        require(len(checks) == 1 and checks[0].get("result") == "passed" and same(checks[0].get("observation"), result),
                "No unique matching completed attempt checkpoint: " + label)
        if label.endswith("Player"):
            args = step.get("args", {})
            kind = args.get("kind")
            require(step.get("tool") == "inspect" and kind in PLAYER_KINDS and
                    same(args, {**PLAYER_ARGS, "kind": kind}),
                    "Player checkpoint must use the exact paused-capable LP reader")
            if reader_kind is None: reader_kind = kind
            require(kind == reader_kind, "LP reader kind changed between endpoint checkpoints")
        elif label.endswith("Save"):
            request = step.get("args", {}).get("request", {})
            require(step.get("tool") == "platform" and step["args"].get("operation") == "input.perform" and
                    set(request) == {"action", "saveTag", "scope"} and request["action"] == "save_game" and
                    request["scope"] == "owned-disposable-profile" and type(request["saveTag"]) is str and
                    re.fullmatch(r"[a-z][a-z0-9-]{0,63}", request["saveTag"]), "Save checkpoint is not an original owned save action")
        else:
            require(step.get("tool") == "platform" and step.get("args") == {"operation": "state.read"} and
                    result.get("world", {}).get("ready") is True, "Calendar checkpoint must use the ordinary ready-world scene read")
        start, end = phase(step)
        matches = [(line, row) for line, row in journal if start < line < end and row.get("kind") == "tool" and
                   row.get("tool") == step["tool"] and same(row.get("args"), step.get("args")) and same(row.get("result"), result)]
        require(len(matches) == 1, "Missing or ambiguous original phase/tool result: " + label)
        line, row = matches[0]
        retain(line, row)
        if label.startswith("scene"):
            native_scenes = [(position, item) for position, item in journal if start < position < line and
                             item.get("kind") == "tool" and item.get("tool") == "inspect" and
                             item.get("args") == {"kind": "scene"} and same(item.get("result"), result["scene"])]
            require(len(native_scenes) == 1, "Missing unique original native calendar scene: " + label)
            retain(*native_scenes[0])
        selected[label] = row
        positions[label] = {"stepIndex": index, "phaseLine": start, "resultLine": line, "phaseEnd": end}

    indices = [positions[label]["stepIndex"] for label in ORDER]
    require(indices == sorted(set(indices)), "LP cache/save/calendar steps do not bracket the workout in the required order")
    for before, after in zip(ORDER, ORDER[1:]):
        require(positions[before]["resultLine"] < positions[after]["phaseLine"] and
                positions[before]["phaseEnd"] <= positions[after]["phaseLine"], "Journal phases overlap or violate the swim attempt order")
    # Preserve intervening actions too: selected checkpoints alone cannot attest
    # that no unselected action occurred between them.
    for line, row in journal:
        if positions["outerBefore"]["phaseLine"] <= line < positions["outerAfter"]["phaseEnd"]: retain(line, row)

    players = {key: selected[key+"Player"]["result"] for key in ("before", "after")}
    cached = {key: checkpoint(value, key+" swim") for key, value in players.items()}
    require(players["before"]["session"] == players["after"]["session"] and
            cached["before"]["incarnation"] == cached["after"]["incarnation"] and
            cached["before"]["revision"] < cached["after"]["revision"] and
            cached["before"]["day"] <= cached["after"]["day"], "LP session/incarnation changed or cache did not advance")
    scenes = {key: selected[label]["result"]["scene"] for key, label in SCENES.items()}
    days = continuous_scene_days(scenes)
    require(all(row["cell"]["formId"] == movement["cell"]["formId"] for row in scenes.values()) and
            math.floor(cached["before"]["day"]) == math.floor(days[0]) and
            cached["before"]["day"] <= days[1] and cached["after"]["day"] <= days[3],
            "LP calendar or scene cell disagrees with the independently observed swim window")
    capture = {key: {"player": players[key], "saveReceipt": selected[key+"Save"]["result"]} for key in ("before", "after")}
    tags = []
    for key in ("before", "after"):
        pair = tuple(pinned(key+ext.title(), False, 256*1024*1024) for ext in ("ess", "skse"))
        with pair[1].open("rb") as stream:
            require(stream.read(4) == b"SKSE", "Invalid original SKSE co-save header")
        receipt = capture[key]["saveReceipt"]
        hashes = verify_pair(receipt, *pair)
        request = scenario["steps"][positions[key+"Save"]["stepIndex"]]["args"]["request"]
        tag = request["saveTag"]
        tags.append(tag)
        record = state["ownedSaves"][tag]
        require(record.get("completed") is True and record.get("ownedByAttempt") is True and
                record.get("stem") == receipt["save"]["stem"] and integer(record.get("eventCursor")) and
                record.get("completionBasis") == receipt["save"].get("basis") == SAVE_BASIS and
                all(record["files"][ext].get("sha256") == hashes[ext+"Sha256"] for ext in ("ess", "skse")),
                "Owned save state does not identify the original completed file pair")
        span = positions[key+"Save"]
        native_requests = [(line, row) for line, row in journal if span["phaseLine"] < line < span["resultLine"] and
                           row.get("kind") == "tool" and row.get("tool") == "game" and
                           same(row.get("args"), {"action": "save", "name": record.get("requestedStem")})]
        require(len(native_requests) == 1 and type(record.get("requestedStem")) is str and record["requestedStem"],
                "Missing original native save request in its owned phase")
        capture[key].update(ess=str(pair[0]), skse=str(pair[1]))
    require(tags[0] != tags[1] and all(not paths["before"+ext].samefile(paths["after"+ext]) for ext in ("Ess", "Skse")),
            "Before and after must be distinct owned save tags and file pairs")
    require(all(digest(Path(path)) == expected for path, expected in inputs.items()), "An original changed during attempt collection")
    capture["scenes"] = scenes
    return {"schemaVersion": 1, "pass": True, "runId": state["id"], "game": movement["game"],
            "lpReaderKind": reader_kind,
            "worldGeneration": movement["worldGeneration"], "capture": capture, "movementEvidence": movement,
            "checkpointPositions": positions, "checkpointArtifacts": artifacts, "selectedOriginalToolRows": selected,
            "originalJournalRows": [retained[index] for index in sorted(retained)], "inputs": inputs,
            "numericSwimComparisonRun": False, "gameQualified": False, "activityDeliveryProven": False,
            "scope": "Recorded same-run LP cache, owned save-pair and calendar custody inside checked outer locomotion observations. "
                     "Run the existing native swimming comparator for numerical acceptance; ordinary action, fixture and deployment remain separate."}


def publish(report, evidence_output, capture_output):
    evidence_output, capture_output = Path(evidence_output).resolve(), Path(capture_output).resolve()
    require(evidence_output != capture_output and all(not path.exists() and str(path) not in report["inputs"]
            for path in (evidence_output, capture_output)), "Outputs must be distinct new paths outside original inputs")
    require(all(digest(Path(path)) == value for path, value in report["inputs"].items()), "Original evidence changed before publication")
    data = (json.dumps(report, indent=2, allow_nan=False)+"\n").encode("utf-8")
    capture = deepcopy(report["capture"])
    capture["movement"] = {"evidencePath": str(evidence_output), "evidenceSha256": sha256(data).hexdigest(),
                           "minimumEligibleSeconds": 0, "maximumEligibleSeconds": report["movementEvidence"]["maximumEligibleSeconds"]}
    capture["collection"] = {"runId": report["runId"], "inputs": report["inputs"],
                             "lpReaderKind": report["lpReaderKind"],
                             "scope": report["scope"]}
    with evidence_output.open("xb") as output: output.write(data)
    with capture_output.open("x", encoding="utf-8") as output:
        output.write(json.dumps(capture, indent=2, allow_nan=False)+"\n")
    return capture


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("manifest", "evidence-output", "capture-output"):
        parser.add_argument("--"+name, type=Path, required=True)
    args = parser.parse_args()
    try:
        report = collect(args.manifest)
    except (KeyError, IndexError, TypeError) as error:
        raise ValueError("Incomplete or malformed original swim attempt: " + str(error)) from error
    publish(report, args.evidence_output, args.capture_output)


if __name__ == "__main__": main()
