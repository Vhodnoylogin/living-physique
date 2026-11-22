"""Replay passive Survival from two owned co-saves and their live observations."""

import argparse
from hashlib import sha256
import json
import math
from pathlib import Path
import re
import subprocess

from compare_live_meal import number, require, validate_checkpoint
from compare_save_checkpoint import digest, verify_pair
from compare_survival_capture import official
from live_modes.projection_oracle import f32
from stock_pacing import exchange, read


def held_sample(value, label):
    require(isinstance(value, dict) and all(value.get(flag) is True for flag in ("available", "enabled", "modeKnown")) and
            number(value.get("hunger"), 0, 1) and number(value.get("wellFedThreshold"), 0, math.nextafter(1., 0.)),
            f"{label}: expected stored, active Bethesda Survival sample")
    require(all(value[key] == f32(value[key]) for key in ("hunger", "wellFedThreshold")),
            f"{label}: stored sample is not from the game adapter's binary32 globals")
    return value


def actor_endpoint(saved, observed, label):
    require(saved.get("contract") == "living_physique.cosave_inspection" and
            type(saved.get("schemaVersion")) is int and saved["schemaVersion"] == 1 and
            saved.get("actorFormat") == "LPDF" and saved.get("actorCodecVersion") == 2 and saved.get("inboxVersion") == 3 and
            type(saved.get("pendingReceipts")) is int and saved["pendingReceipts"] == 0 and
            number(saved.get("clockOffset"), 0, math.nextafter(float(2**63), 0.0)),
            f"{label}: expected paired LP codecs with no raw receipts and a valid clock offset")
    actors = [row for row in saved["actors"] if row["id"] == 0x14]
    require(len(actors) == 1 and actors[0].get("active") is True and actors[0].get("admissionActive") is True,
            f"{label}: expected one available selected player in co-save")
    actor = actors[0]
    count = actor.get("pendingCommands")
    sequence = actor.get("committedSequence")
    require(type(count) is int and count >= 0 and type(sequence) is int and sequence >= 0,
            f"{label}: invalid committed or pending command count")
    pause = observed.get("worldPaused")
    require(type(pause) is bool and observed.get("nutritionMode") == 2, f"{label}: missing live Survival observation")
    cached = validate_checkpoint(observed, label, pause, inventory_open=False, pending_commands=count)
    require(cached.get("nutritionSource") == 2, f"{label}: live nutrition source differs from Survival")
    globals_readback = official(observed, label)
    expected = {key: actor[key] for key in ("day", "nutritionDay", "reserve")}
    expected["baseFormId"] = f"0x{actor['baseId']:08X}"
    expected["conditions"] = [region["condition"] for region in actor["regions"]]
    require(all(cached[key] == value for key, value in expected.items()),
            f"{label}: observed player cache differs from the captured co-save")
    replay = actor.get("playerReplay", {})
    state = replay.get("state")
    require(isinstance(state, list) and len(state) == 192 and all(type(byte) is int and 0 <= byte <= 255 for byte in state),
            f"{label}: use the co-save inspector with --player-replay for exact portable state")
    sample = held_sample(replay.get("heldSurvival"), label)
    require(sample["wellFedThreshold"] == globals_readback["wellFedThreshold"],
            f"{label}: saved and official Survival thresholds differ")
    return actor, globals_readback


def check_scene(before, after, from_day, to_day, offset):
    for scene, day in ((before, from_day), (after, to_day)):
        require(scene.get("playerLoaded") is True and
                number(scene.get("daysPassed"), 0, math.nextafter(float(2**63), 0.0)) and
                abs(scene["daysPassed"] + offset - day) <= .0001,
                "Independent calendar observation differs from the reconciled LP day")
        pos = scene.get("position")
        require(isinstance(pos, list) and len(pos) == 3 and all(type(x) in (float, int) and math.isfinite(x) for x in pos),
                "Independent player position is unavailable")
    cell = before.get("cell", {}).get("formId")
    require(isinstance(cell, str) and re.fullmatch(r"0x[0-9A-F]{8}", cell) and cell != "0x00000000" and
            cell == after.get("cell", {}).get("formId") and math.dist(before["position"], after["position"]) <= 1,
            "Player moved or changed cell during the passive nutrition interval")


def compare(before, after, saved_before, saved_after, scene_before, scene_after, native, config, profile):
    start, start_globals = actor_endpoint(saved_before, before, "start")
    end, end_globals = actor_endpoint(saved_after, after, "end")
    require(all(start_globals["raw"][key] == end_globals["raw"][key] for key in ("maximum", "stage1")),
            "Official Survival calibration changed across the endpoints")
    require(before["session"] == after["session"] and
            before["cached"]["incarnation"] == after["cached"]["incarnation"] and
            start["baseId"] == end["baseId"] and saved_before["clockOffset"] == saved_after["clockOffset"] and
            saved_before["runtimeVersion"] == saved_after["runtimeVersion"],
            "Player session, incarnation, runtime or clock offset changed")
    require(before["admittedMeals"] == after["admittedMeals"] and end["pendingCommands"] == 0,
            "Additional meal or pending work crosses the passive interval")
    elapsed = end["day"] - start["day"]
    require(elapsed > 0, "Passive Survival requires elapsed game time")
    require(config["settings"]["nutrition"]["mode"] == "survival", "Native resources must target Survival mode")
    start_replay, end_replay = (row["playerReplay"] for row in (start, end))
    base = {"schema": 1, "config": config, "profile": profile}
    recorded_advances = []
    if start["pendingCommands"]:
        data = start_replay.get("pendingAdvances")
        require(isinstance(data, dict) and isinstance(data.get("commands"), list) and
                len(data["commands"]) == start["pendingCommands"] and
                end["committedSequence"] - start["committedSequence"] == len(data["commands"]),
                "Start needs only pending Survival advances and the end must contain exactly that folded prefix")
        recorded_advances = data["commands"]
        for command in recorded_advances:
            sample = held_sample(command.get("survival"), "queued advance")
            require(sample["wellFedThreshold"] == start_globals["wellFedThreshold"],
                    "Recorded advance uses a different Survival threshold")
        require(recorded_advances[-1]["day"] == end["day"] and data["heldSurvival"] == end_replay["heldSurvival"],
                "Saved advance prefix ends on a different clock or outgoing Survival sample")
        scene_start_day = end["day"]
        state = data["state"]
        kind = "exact-saved-advance-prefix"
        endpoint_counterfactual = None
    else:
        require(end["committedSequence"] - start["committedSequence"] == 1,
                "Settled endpoints must differ by exactly one committed command")
        request = {**base, "op": "advance", "day": end["day"], "state": start_replay["state"]}
        expected, counterfactual = exchange(native, [
            {**request, "survival": start_replay["heldSurvival"]},
            {**request, "survival": end_replay["heldSurvival"]}])
        scene_start_day = start["day"]
        state = expected["state"]
        kind = "consistent-with-one-passive-advance"
        endpoint_counterfactual = counterfactual["nutrition"]["reserve"]

    check_scene(scene_before, scene_after, scene_start_day, end["day"], saved_before["clockOffset"])
    require(state == end_replay["state"], "Complete co-save state differs from the native passive replay")
    projected = exchange(native, [{**base, "op": "evaluate", "state": state, "survival": end_replay["heldSurvival"]}])[0]
    require(projected["nutrition"]["source"] == "survival" and end["reserve"] <= start["reserve"],
            "Passive replay gained reserve or lost its verified nutrition source")
    return {"case": kind, "committedCommands": end["committedSequence"] - start["committedSequence"],
            "replayedGameDays": elapsed, "sceneElapsedGameDays": scene_after["daysPassed"] - scene_before["daysPassed"],
            "beforeReserve": start["reserve"], "afterReserve": end["reserve"],
            "firstHeldSurvival": start_replay["heldSurvival"], "endHeldSurvival": end_replay["heldSurvival"],
            "officialSurvivalGlobals": {"before": start_globals, "after": end_globals},
            "recordedAdvances": recorded_advances, "reserveIfLatestSampleWereUsed": endpoint_counterfactual,
            "distinguishesHeldFromLatestSample": None if endpoint_counterfactual is None else
                abs(end["reserve"] - endpoint_counterfactual) > 1e-6,
            "nextProjection": projected["morphs"],
            "scope": "Numeric comparison of owned save pairs and LP-local session counters. Retain independent run "
                     "evidence for common process, installed settings and stationary behavior. The single settled "
                     "command's kind is unknown. Projection is calculated with the supplied settings."}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("captures", "inspector", "native", "resources", "output"):
        parser.add_argument(f"--{name}", type=Path, required=True)
    parser.add_argument("--profile", required=True)
    args = parser.parse_args()
    setting = args.resources / "settings.json"
    profiles = sorted((args.resources / "profiles").glob("*.json"))
    paths = [args.native, args.inspector, setting, *profiles]
    capture_bytes = args.captures.read_bytes()
    captures = json.loads(capture_bytes)
    records = {}
    for key in ("before", "after"):
        entry = captures[key]
        records[key] = tuple((args.captures.parent / entry[field]).resolve() for field in ("ess", "skse"))
        paths.extend(records[key])
    require(all(a != b for a, b in zip(records["before"], records["after"], strict=True)),
            "Use two distinct save pairs")
    inputs = {str(path.resolve()): digest(path) for path in paths}
    inputs[str(args.captures.resolve())] = sha256(capture_bytes).hexdigest()
    require(str(args.output.resolve()) not in inputs and (not args.output.exists() or
            all(not args.output.samefile(path) for path in inputs)), "The report cannot replace a pinned input file")

    decoded = {}
    for key, files in records.items():
        verify_pair(captures[key]["saveReceipt"], *files)
        process = subprocess.run([str(args.inspector.resolve()), str(files[1].resolve()), "--player-replay"],
                                 capture_output=True, check=True, timeout=15)
        decoded[key] = json.loads(process.stdout)
    before, after = captures["before"], captures["after"]
    config = {"settings": read(setting), "profiles": [read(path) for path in profiles]}
    result = compare(before["player"], after["player"], decoded["before"], decoded["after"],
                     before["scene"], after["scene"], [str(args.native.resolve())], config, args.profile)
    require(all(digest(Path(path)) == expected for path, expected in inputs.items()), "A pinned input changed during replay")
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps({**result, "inputs": inputs}, indent=2, allow_nan=False) + "\n", encoding="utf-8")


if __name__ == "__main__":
    main()
