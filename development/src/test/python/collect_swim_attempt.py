"""Bind original LP cache/save/calendar checkpoints to a checked swim opportunity.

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
from compare_live_meal import number, require
from compare_observed_activity import checkpoint
from compare_save_checkpoint import digest
from compare_survival_capture import official
from compare_survival_swim import checkpoint as survival_checkpoint
from compare_swimming_capture import continuous_scene_days
from scenario_receipts import accepted_response, canonical
from swim_fenced_hold import RECEIPT_REVISION
from swim_morph_storage import EXERCISE_FAT_MORPH, STORAGE_READS, WITNESSES, verify_storage
from swim_save_evidence import LEGACY_SAVE_BASIS as SAVE_BASIS, verify_owned_save


SCENES = {"before": "sceneBefore", "swimStart": "sceneSwimStart", "swimEnd": "sceneSwimEnd", "after": "sceneAfter"}
ORDER = ("outerBefore", "sceneBefore", "beforePlayer", "beforeSave", "sceneSwimStart", "workout",
         "sceneSwimEnd", "afterSave", "afterPlayer", "sceneAfter", "outerAfter")
PLAYER_ARGS = {"kind": "living_physique_actor", "actorFormId": "0x00000014", "readSurvivalGlobals": False}
PLAYER_KINDS = ("living_physique_actor", "living_physique_actor_v1")
SWIM_RESOURCE_PATHS = ("settings.json", "profiles/3ba.json", "profiles/bhunp.json", "profiles/cbbe.json", "profiles/himbo.json")


def verify_inspect_admission(state, game, generation, modules):
    kind = "living_physique_actor_v1"
    dependencies = state["configuration"]["inspect_dependencies"]
    declaration = dependencies[kind]
    pins = {name.casefold(): value for name, value in declaration["modules"].items()}
    require(len(pins) == len(declaration["modules"]) and pins == {name: digest(path) for name, path in modules.items()},
            "Standalone LP reader and subject pins differ from the declared run")
    admission = state["inspectDependencyAdmission"]
    context = {"game": game, "port": state["port"], "worldGeneration": generation,
               "policySha256": sha256(canonical(dependencies)).hexdigest()}
    require(same(admission.get("context"), context), "Standalone LP reader admission belongs to another world or policy")
    provider = admission["providers"][kind]
    schema = provider["inputSchema"]
    require(provider.get("inputSchemaSha256") == declaration["inputSchemaSha256"] == sha256(canonical(schema)).hexdigest(),
            "Admitted LP reader schema differs from the original declaration")
    for name, path in modules.items():
        image = admission["modules"][name]
        require(image.get("basis") == "unique loaded module path and stable disk image" and image.get("sha256") == pins[name] and
                str(image.get("path", "")).replace("\\", "/").rsplit("/", 1)[-1].casefold() == name and
                image.get("fileIdentity", {}).get("size") == str(path.stat().st_size),
                "Reported LP reader or subject image does not match the original module pin")
    return admission


def reject_extra_actions(journal, hold_edges, native_saves, *, storage_reads=False, motion_reads=()):
    for line, row in journal:
        if row.get("kind") not in {"tool", "tool-error"}:
            continue
        tool, action = row.get("tool"), row.get("args", {}).get("action")
        if tool == "input" and action not in {"status", "capabilities"}:
            require(action in {"down", "up"} and line in hold_edges, "Unlisted native input in the swim attempt interval")
        if tool == "game" and action != "list":
            require(action == "save" and line in native_saves, "Unlisted native game operation in the swim attempt interval")
        if tool == "papyrus":
            args = row["args"]
            require(line in motion_reads or
                    storage_reads and action == "call" and (args.get("script"), args.get("function")) in STORAGE_READS,
                    "Unlisted Papyrus operation in the swim attempt interval")
        require(tool not in {"driver", "console"} and (tool != "menu" or action == "list"),
                "Unlisted game mutation in the swim attempt interval")


def collect(manifest_path):
    manifest_path = Path(manifest_path).resolve()
    require(manifest_path.is_file() and 0 < manifest_path.stat().st_size <= 65536, "Missing or oversized attempt manifest")
    data = manifest_path.read_bytes()
    spec, root = decode(data), manifest_path.parent
    require(type(spec.get("schemaVersion")) is int and spec["schemaVersion"] == 1, "Unsupported swim attempt manifest")
    inputs = {str(manifest_path): sha256(data).hexdigest()}
    paths = {}

    def pinned(label, structured=True, limit=32*1024*1024, *, entries=None):
        pin = (spec if entries is None else entries)[label]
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
    producer_revision = movement["producerRevision"]
    modern = producer_revision == RECEIPT_REVISION
    series = movement["workoutMode"] == "fenced-series"
    nutrition = scenario.get("nutritionMode", "standalone")
    require(nutrition == "standalone" or nutrition == "survival" and modern and series,
            "Survival swim evidence requires the reviewed fenced-series subject")
    series_floor = spec.get("minimumRequiredAdmittedSeconds")
    if "minimumRequiredAdmittedSeconds" in scenario:
        declared_floor = scenario["minimumRequiredAdmittedSeconds"]
        require(type(declared_floor) in (int, float) and declared_floor == series_floor,
                "Manifest admitted-time floor differs from the original swim declaration")
    if series:
        require(modern and number(series_floor, math.nextafter(0., math.inf), movement["maximumEligibleSeconds"]),
                "Series needs a separate positive admitted-time coverage floor within the recorded opportunity")
    else:
        require(series_floor is None and "minimumRequiredAdmittedSeconds" not in scenario,
                "The admitted-time coverage floor applies to a swim series")
    if modern:
        require(state_path.name == "state.json" and journal_path == state_path.parent / "steps.jsonl",
                "Step receipts require the original attempt directory")
        host_spec = movement_spec["devbenchDll"]
        host = (movement_root / host_spec["path"]).resolve()
        modules = {"devbench.dll": host, "livingphysique.dll": pinned("lpDll", False),
                   "livingphysiquereadbackse.dll": pinned("lpReaderDll", False)}
        require(digest(host) == host_spec["sha256"], "Changed original DevBench pin")
        admission = verify_inspect_admission(state, movement["game"], movement["worldGeneration"], modules)
    exercise_fat = "exerciseFatWitness" in scenario
    if exercise_fat:
        require(modern and series and scenario["exerciseFatWitness"] == EXERCISE_FAT_MORPH,
                "Exercise fat storage needs the original reviewed HIMBO swim series")
        resource_entries = spec["swimResources"]
        require(type(resource_entries) is dict and set(resource_entries) == set(SWIM_RESOURCE_PATHS),
                "Exercise fat storage needs the exact staged settings and profile files")
        resource_pins = {}
        for name in SWIM_RESOURCE_PATHS:
            path = pinned(name, False, 4*1024*1024, entries=resource_entries)
            resource_pins[name] = inputs[str(path)]
        from collect_actor_scope_attempt import verify_staged_resources
        verify_staged_resources(state, resource_pins)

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

    def read_original(path):
        require(path.is_file() and 0 < path.stat().st_size <= 4 * 1024 * 1024,
                "Missing or oversized original scenario receipt artifact")
        raw = path.read_bytes()
        observed = sha256(raw).hexdigest()
        previous = inputs.setdefault(str(path), observed)
        require(observed == previous, "Original scenario receipt artifact conflicts with its earlier pin")
        return raw

    receipt_contexts = {}

    def load_accepted(index):
        response, context, receipt_path, response_path = accepted_response(state_path.parent, state, index, read_original)
        receipt_contexts[index] = {"context": context, "receipt": str(receipt_path), "response": str(response_path)}
        return response, context

    def receipt_context(index, result):
        if not modern:
            return None
        response, context = load_accepted(index)
        require(same(response, result), "Original scenario receipt response differs from the chosen checkpoint")
        return context

    def storage_step(index, label, name):
        step = scenario["steps"][index]
        require(step["name"] == label and step["tool"] == "platform" and bool(step.get("assert")),
                "Unexpected declared RaceMenu storage step")
        start, end = phase(step)
        result, context = load_accepted(index)
        phase_rows = [(line, row) for line, row in journal if start < line < end]
        line, row = verify_storage(phase_rows, context, step["args"], result, name, movement["actor"]["runtimeHandle"])
        positions[label] = {"stepIndex": index, "phaseLine": start, "resultLine": line, "phaseEnd": end}
        retain(line, row)
        return row

    physical_rows = movement["originalJournalRows"]
    hold_positions = movement["checkpointPositions"]["workouts"] if series else [movement["checkpointPositions"]["workout"]]
    hold_artifacts = movement["artifacts"]["workouts"] if series else [movement["artifacts"]["workout"]]
    hold_names = tuple(f"workout{index}" for index in range(1, len(hold_positions) + 1)) if series else ("workout",)
    physical = [(name, movement["checkpointPositions"][name], movement["artifacts"][name])
                for name in ("outerBefore", "outerAfter")]
    physical.extend(zip(hold_names, hold_positions, hold_artifacts, strict=True))
    hold_edges = set()
    for label, checkpoint_position, artifact in physical:
        index = checkpoint_position["stepIndex"]
        result_line = checkpoint_position["resultLine"]
        start, end = phase(scenario["steps"][index])
        require(start < result_line < end, "Movement result escaped its original phase")
        if modern:
            context = receipt_context(index, artifact)
            final = journal[result_line - 1][1]
            step = scenario["steps"][index]
            if step["tool"] == "test-extension":
                require(final.get("kind") == "test-extension-returned" and same(final.get("evidence"), artifact["evidence"]),
                        "Movement wrapper does not match its scenario receipt return")
            else:
                require(final.get("kind") == "tool" and final.get("tool") == "platform" and
                        same(final.get("args"), step["args"]) and same(final.get("result"), artifact),
                        "Fenced hold result does not match its scenario receipt return")
            require(same(final.get("scenarioStep"), context), "Movement result belongs to another scenario request attempt")
            for raw in physical_rows:
                number_on_disk = raw["line"]
                if not start < number_on_disk < end:
                    continue
                original = journal[number_on_disk - 1][1]
                require(same(original.get("scenarioStep"), context), "Movement witness belongs to another scenario request attempt")
                if label in hold_names and original.get("tool") == "input" and original.get("args", {}).get("action") in {"down", "up"}:
                    hold_edges.add(number_on_disk)
        positions[label] = {"stepIndex": index, "phaseLine": start, "resultLine": result_line, "phaseEnd": end}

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
                    same(args, {**PLAYER_ARGS, "kind": kind, "readSurvivalGlobals": nutrition == "survival"}),
                    "Player checkpoint must use the exact paused-capable LP reader")
            if modern:
                require(kind == "living_physique_actor_v1", "Modern attempt requires the admitted standalone LP reader")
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
        context = receipt_context(index, result)
        matches = [(line, row) for line, row in journal if start < line < end and row.get("kind") == "tool" and
                   row.get("tool") == step["tool"] and same(row.get("args"), step.get("args")) and same(row.get("result"), result) and
                   (not modern or same(row.get("scenarioStep"), context))]
        require(len(matches) == 1, "Missing or ambiguous original phase/tool result: " + label)
        line, row = matches[0]
        retain(line, row)
        if label.startswith("scene"):
            native_scenes = [(position, item) for position, item in journal if start < position < line and
                             item.get("kind") == "tool" and item.get("tool") == "inspect" and
                             item.get("args") == {"kind": "scene"} and same(item.get("result"), result["scene"]) and
                             (not modern or same(item.get("scenarioStep"), context))]
            require(len(native_scenes) == 1, "Missing unique original native calendar scene: " + label)
            retain(*native_scenes[0])
        selected[label] = row
        positions[label] = {"stepIndex": index, "phaseLine": start, "resultLine": line, "phaseEnd": end}

    order = (*ORDER[:5], *hold_names, *ORDER[6:])
    if exercise_fat:
        fat_rows = {}
        for tag, label, neighbor in (("before", "beforeFat", "beforePlayer"), ("after", "afterFat", "afterSave")):
            index = positions[neighbor]["stepIndex"] + 1
            fat_rows[tag] = storage_step(index, label, EXERCISE_FAT_MORPH)
            pivot = order.index(neighbor) + 1
            order = (*order[:pivot], label, *order[pivot:])
        require(same(fat_rows["before"]["result"]["incarnation"], fat_rows["after"]["result"]["incarnation"]) and
                same(fat_rows["before"]["result"]["actor"]["weight"], fat_rows["after"]["result"]["actor"]["weight"]),
                "Fat storage reads crossed the original player incarnation or body weight")
    indices = [positions[label]["stepIndex"] for label in order]
    require(indices == sorted(set(indices)), "LP cache/save/calendar steps do not bracket the workout in the required order")
    if modern:
        require(indices == list(range(indices[0], indices[-1] + 1)), "Unexpected declared step between swim attempt checkpoints")
        admissions = [(line, row) for line, row in journal if row.get("kind") == "inspect-dependencies-admitted" and
                      all(same(row.get(key), value) for key, value in admission.items()) and line < positions["beforePlayer"]["resultLine"]]
        require(len(admissions) == 1, "Missing unique original LP reader admission before the workload")
        retain(*admissions[0])
    for before, after in zip(order, order[1:]):
        require(positions[before]["resultLine"] < positions[after]["phaseLine"] and
                positions[before]["phaseEnd"] <= positions[after]["phaseLine"], "Journal phases overlap or violate the swim attempt order")
    # Preserve intervening actions too: selected checkpoints alone cannot attest
    # that no unselected action occurred between them.
    interval = [(line, row) for line, row in journal
                if positions["outerBefore"]["phaseLine"] <= line < positions["outerAfter"]["phaseEnd"]]
    for line, row in interval:
        retain(line, row)

    players = {key: selected[key+"Player"]["result"] for key in ("before", "after")}
    check = survival_checkpoint if nutrition == "survival" else checkpoint
    cached = {key: check(value, key+" swim") for key, value in players.items()}
    if nutrition == "survival":
        first, last = (official(players[key], key + " swim") for key in ("before", "after"))
        require(all(first["raw"][name] == last["raw"][name] for name in ("maximum", "stage1")),
                "Official Survival calibration changed during the attempt")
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
    tags, native_saves = [], set()
    for key in ("before", "after"):
        pair = tuple(pinned(key+ext.title(), False, 256*1024*1024) for ext in ("ess", "skse"))
        with pair[1].open("rb") as stream:
            require(stream.read(4) == b"SKSE", "Invalid original SKSE co-save header")
        receipt = capture[key]["saveReceipt"]
        request = scenario["steps"][positions[key+"Save"]["stepIndex"]]["args"]["request"]
        tag = request["saveTag"]
        tags.append(tag)
        record = state["ownedSaves"][tag]
        verify_owned_save(record, receipt, *pair, producer_revision=producer_revision, game=movement["game"],
                          world_generation=movement["worldGeneration"], destination_cell=scenes[key]["cell"])
        span = positions[key+"Save"]
        context = receipt_contexts[span["stepIndex"]]["context"] if modern else None
        native_requests = [(line, row) for line, row in journal if span["phaseLine"] < line < span["resultLine"] and
                           row.get("kind") == "tool" and row.get("tool") == "game" and
                           same(row.get("args"), {"action": "save", "name": record.get("requestedStem")}) and
                           (not modern or same(row.get("scenarioStep"), context))]
        require(len(native_requests) == 1 and type(record.get("requestedStem")) is str and record["requestedStem"],
                "Missing original native save request in its owned phase")
        native_saves.add(native_requests[0][0])
        capture[key].update(ess=str(pair[0]), skse=str(pair[1]))
    if modern:
        reject_extra_actions(interval, hold_edges, native_saves, storage_reads=exercise_fat,
                             motion_reads=movement.get("movementReadLines", ()))
    if series and any(step["name"].startswith("applied-") for step in scenario["steps"]):
        # The subject's ordinary writes are read after the observation bracket.
        # Any intervening reload or setter invalidates the storage evidence.
        storage_rows = {}
        first = positions["outerAfter"]["stepIndex"] + 1
        previous_line = positions["outerAfter"]["resultLine"]
        for index, name in enumerate(WITNESSES, first):
            require(index < len(scenario["steps"]), "Missing complete RaceMenu storage read sequence")
            label = "applied-" + name
            row = storage_step(index, label, name)
            span = positions[label]
            require(previous_line < span["phaseLine"], "RaceMenu storage read escaped its scenario phase")
            line = span["resultLine"]
            reject_extra_actions([(n, item) for n, item in journal if previous_line < n <= line], set(), set(),
                                 storage_reads=True)
            storage_rows[name] = row
            previous_line = line
        require(len({canonical(row["result"]["incarnation"]) for row in storage_rows.values()}) == 1,
                "Post-swim storage reads crossed a native player load")
        capture["appliedMorphStorage"] = storage_rows
    if exercise_fat:
        require("appliedMorphStorage" in capture and
                all(same(row["result"]["incarnation"], fat_rows["after"]["result"]["incarnation"])
                    for row in capture["appliedMorphStorage"].values()),
                "Fat and muscle storage reads require the same original player incarnation")
        capture.update(exerciseFatWitness=EXERCISE_FAT_MORPH, fatMorphStorage=fat_rows,
                       swimResourceSha256=resource_pins)
    require(tags[0] != tags[1] and all(not paths["before"+ext].samefile(paths["after"+ext]) for ext in ("Ess", "Skse")),
            "Before and after must be distinct owned save tags and file pairs")
    require(all(digest(Path(path)) == expected for path, expected in inputs.items()), "An original changed during attempt collection")
    capture["scenes"] = scenes
    if nutrition == "survival":
        capture["nutritionMode"] = nutrition
    if series:
        capture["minimumRequiredAdmittedSeconds"] = series_floor
    return {"schemaVersion": 1, "pass": True, "runId": state["id"], "game": movement["game"],
            "lpReaderKind": reader_kind,
            "worldGeneration": movement["worldGeneration"], "capture": capture, "movementEvidence": movement,
            "checkpointPositions": positions, "checkpointArtifacts": artifacts, "selectedOriginalToolRows": selected,
            "acceptedStepReceipts": receipt_contexts,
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
