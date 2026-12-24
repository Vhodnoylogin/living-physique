"""Relate pre-save and post-load LP observations to an exact owned co-save."""

import argparse
from hashlib import sha256
import json
from pathlib import Path
import subprocess

from build_checkpoint_steps import EPSILON, MORPH, PLAYER
from compare_live_meal import require, validate_checkpoint
from compare_player_activity_capture import observed_keyed_value
from live_modes.projection_oracle import REGIONS, projection_state
from stock_pacing import exchange, read


INBOX_VERSIONS = (3, 4)


def digest(path):
    result = sha256()
    with path.open("rb") as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b""):
            result.update(block)
    return result.hexdigest()


def verify_pair(receipt, ess, skse):
    save = receipt["save"]
    require(save.get("completed") is True and save.get("ownedByAttempt") is True,
            "No evidence that the attempt produced the save pair")
    require(ess.suffix.casefold() == ".ess" and skse.suffix.casefold() == ".skse" and
            ess.stem == skse.stem == save.get("stem"), "Files do not identify the exact owned save pair")
    with ess.open("rb") as stream:
        require(stream.read(13) == b"TESV_SAVEGAME", "Invalid Skyrim ESS header")
    matches = {"essSha256": digest(ess), "skseSha256": digest(skse)}
    require(all(save.get(key) == value for key, value in matches.items()), "Save pair bytes differ from the owned receipt")
    return matches


def verify_owned_load(transition, lifecycle, save, *, tag, label):
    """Bind a same-process load to the original save pair and new world."""
    intent = transition["loadIntent"]
    game = transition["beforeGame"]
    events = transition["events"]
    phases = [row["data"].get("event", row["data"].get("type")) for row in events if row.get("topic") == "lifecycle"]
    require(transition.get("completed") is True and transition.get("saveTag") == intent.get("saveTag") == tag and
            type(game.get("pid")) is int and game["pid"] > 0 and game == transition["afterGame"] == intent["game"] and
            len(events) == 2 and phases == ["preLoadGame", "postLoadGame"] and
            intent.get("requestAttempted") is True and intent.get("acknowledged") is True and
            intent["receipt"].get("queued") is True and intent["receipt"].get("name") == intent.get("stem") == save["stem"] and
            all(intent["files"][ext].get("sha256") == save[f"{ext}Sha256"] for ext in ("ess", "skse")),
            f"Owned load transition did not identify the exact {label} save pair and process")
    generation = lifecycle.get("worldGeneration")
    require(lifecycle.get("worldReady") is True and lifecycle.get("pidChanged") is False and
            lifecycle.get("generationChanged") is True and lifecycle.get("oldReferenceTagsInvalidated") is True and
            type(generation) is int and generation > 0 and generation == transition["worldGeneration"],
            f"Missing ready-world {label} load lifecycle receipt")
    return generation


def compare_checkpoint(before, after, decoded, lifecycle, *, replay=None):
    start = validate_checkpoint(before, "before save", paused=False)
    end = validate_checkpoint(after, "after load", paused=False)
    load = lifecycle["lifecycle"]
    require(load.get("worldReady") is True and load.get("pidChanged") is False and
            load.get("generationChanged") is True and type(load.get("worldGeneration")) is int and
            load["worldGeneration"] > 0, "No same-process owned load transition and ready-world evidence")
    require(after["session"] > before["session"] and end["incarnation"] > start["incarnation"],
            "LP session or actor cache was not replaced")
    require(before["nutritionMode"] == after["nutritionMode"] and after["admittedMeals"] == 0 and
            "lastAdmittedMeal" not in after, "Mode changed or a meal was admitted again after load")
    require(decoded.get("contract") == "living_physique.cosave_inspection" and
            type(decoded.get("schemaVersion")) is int and decoded["schemaVersion"] == 1 and
            decoded.get("actorFormat") == "LPDF" and decoded.get("actorCodecVersion") == 2 and
            decoded.get("inboxVersion") in INBOX_VERSIONS and type(decoded.get("pendingReceipts")) is int and
            decoded["pendingReceipts"] == 0, "Expected the current paired LP co-save with no pending receipts")
    saved = [actor for actor in decoded["actors"] if actor["id"] == 0x14]
    require(len(saved) == 1 and saved[0].get("active") is True and saved[0].get("admissionActive") is True and
            type(saved[0].get("pendingCommands")) is int and saved[0]["pendingCommands"] >= 0 and
            (replay is not None or saved[0]["pendingCommands"] == 0),
            "No unambiguous committed player state in the co-save")
    player = saved[0]
    expected = {key: player[key] for key in ("day", "nutritionDay", "reserve")}
    expected.update(baseFormId=f"0x{player['baseId']:08X}", conditions=[region["condition"] for region in player["regions"]])
    report = {"pass": True, "persisted": expected, "committedSequence": player["committedSequence"],
              "sessionBefore": before["session"], "sessionAfter": after["session"],
              "worldGenerationAfter": load["worldGeneration"],
              "scope": "Ordinary same-process saved checkpoint. Pending-receipt replay and SKEE appearance need separate evidence."}
    if replay is not None:
        require(load.get("oldReferenceTagsInvalidated") is True, "The observed-clock load did not retire the old world probes")
        require(type(decoded.get("clockOffset")) in (float, int) and decoded["clockOffset"] == 0,
                "The fresh observed-clock fixture has a rebased or unavailable clock")
        report.update(compare_observed_clock(before, after, player, expected, **replay))
    else:
        for key, value in expected.items():
            require(start[key] == value == end[key], f"{key}: original sample, saved bytes and restored sample differ")
    return report


def check_snapshot(snapshot, native_result, label):
    require(snapshot["day"] == native_result["day"] and snapshot["nutritionDay"] == native_result["nutrition"]["day"] and
            abs(snapshot["reserve"] - native_result["nutrition"]["reserve"]) <= EPSILON and
            all(abs(value - native_result["regions"][name]["condition"]) <= EPSILON
                for name, value in zip(REGIONS, snapshot["conditions"], strict=True)),
            f"{label}: clock, conditions or reserve differs from the native passive replay")


def compare_observed_clock(before, after, player, persisted, *, native, config, applied, after_morph):
    last = validate_checkpoint(after_morph, "after keyed morph", paused=False)
    start, end = before["cached"], after["cached"]
    require(config["settings"]["nutrition"]["mode"] == "standalone" and config["settings"]["maleProfile"] == "himbo" and
            before["nutritionMode"] == after["nutritionMode"] == after_morph["nutritionMode"] == 1 and
            all(state.get("nutritionSource") == 1 and state["baseFormId"] == PLAYER["base"] for state in (start, end, last)) and
            persisted["baseFormId"] == PLAYER["base"] and start["conditions"] == [0.] * len(REGIONS),
            "Observed-clock restore requires the stationary standalone HIMBO fixture")
    require(after["session"] == after_morph["session"] and end["incarnation"] == last["incarnation"] and
            after_morph["admittedMeals"] == 0 and "lastAdmittedMeal" not in after_morph and
            start["day"] <= persisted["day"] <= end["day"] <= last["day"],
            "Restore samples changed session, admitted food or moved the clock backwards")
    data = player.get("playerReplay", {})
    pending = player["pendingCommands"]
    committed = origin = data.get("state")
    origin_day = persisted["day"]
    if pending:
        prefix = data.get("pendingStandaloneAdvances")
        require(isinstance(prefix, dict) and isinstance(prefix.get("commands"), list) and
                len(prefix["commands"]) == pending, "Saved player queue is not a standalone passive advance prefix")
        origin = prefix.get("state")
        origin_day = prefix["commands"][-1]["day"]
        require(persisted["day"] <= origin_day <= end["day"], "Saved advance queue has an inconsistent clock")
    require(all(isinstance(state, list) and len(state) == 192 for state in (committed, origin)),
            "Use the co-save inspector with --player-replay")
    base = {"schema": 1, "config": config, "profile": "himbo"}
    initial, = exchange(native, [{**base, "op": "initial", "day": start["day"]}])
    pre_save = projection_state(initial["state"], start["conditions"], start["reserve"])
    from_save = {**base, "op": "advance", "state": origin}
    saved_values, earliest, restored_values, latest = exchange(native, [
        {**from_save, "state": pre_save, "day": persisted["day"]},
        {**base, "op": "evaluate", "state": committed},
        {**from_save, "day": end["day"]},
        {**from_save, "day": last["day"]},
    ])
    check_snapshot(persisted, saved_values, "saved bytes")
    check_snapshot(end, restored_values, "restored cache")
    check_snapshot(last, latest, "cache after keyed morph")
    minimum = latest["morphs"][MORPH]
    maximum = earliest["morphs"][MORPH]
    actual = observed_keyed_value(applied, MORPH)
    require(minimum - 2e-8 <= actual <= maximum + 2e-8, "Keyed morph lies outside the observed-clock restore interval")
    if before["admittedMeals"] == 1:
        require(minimum > 2e-8, "Clock interval no longer distinguishes the fed morph from zero")
    return {"scope": "Observed standalone clock. Independent stationary behavior and ordered owned run evidence are required.",
            "savedPassiveCommands": pending, "replayedGameDays": end["day"] - origin_day,
            "restoredExpected": restored_values, "keyedMorph": {"name": MORPH, "observed": actual,
                                                                   "minimum": minimum, "maximum": maximum}}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("inspector", "ess", "skse", "save-receipt", "load-observation", "before", "after", "output"):
        parser.add_argument(f"--{name}", type=Path, required=True)
    for name in ("native", "resources", "applied-morph", "after-morph"):
        parser.add_argument(f"--{name}", type=Path, help="Required together for an observed-clock standalone restore")
    args = parser.parse_args()
    paths = (args.inspector, args.ess, args.skse, args.save_receipt, args.load_observation, args.before, args.after)
    observed = (args.native, args.resources, args.applied_morph, args.after_morph)
    use_observed = any(observed)
    if use_observed and not all(observed):
        parser.error("Observed-clock mode requires --native, --resources, --applied-morph and --after-morph")
    if use_observed:
        settings = args.resources / "settings.json"
        profiles = sorted((args.resources / "profiles").glob("*.json"))
        paths += (args.native, settings, *profiles, args.applied_morph, args.after_morph)
    pins = {str(path.resolve()): digest(path) for path in paths}
    require(str(args.output.resolve()) not in pins, "The report cannot replace a pinned input")
    replay = {"native": [str(args.native.resolve())], "config": {"settings": read(settings),
              "profiles": [read(path) for path in profiles]}, "applied": read(args.applied_morph),
              "after_morph": read(args.after_morph)} if use_observed else None
    pair = verify_pair(read(args.save_receipt), args.ess, args.skse)
    command = [str(args.inspector.resolve()), str(args.skse.resolve())]
    if use_observed:
        command.append("--player-replay")
    decoded = subprocess.run(command, capture_output=True, check=True, timeout=15)
    report = compare_checkpoint(read(args.before), read(args.after), json.loads(decoded.stdout), read(args.load_observation),
                                replay=replay)
    require(all(digest(Path(path)) == expected for path, expected in pins.items()), "An evidence input changed during comparison")
    report.update(savePair=pair, inputs=pins)
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(report, indent=2, allow_nan=False) + "\n", encoding="utf-8")


if __name__ == "__main__":
    main()
