"""Relate pre-save and post-load LP observations to an exact owned co-save."""

import argparse
from hashlib import sha256
import json
from pathlib import Path
import subprocess

from compare_live_meal import require, validate_checkpoint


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


def compare_checkpoint(before, after, decoded, lifecycle):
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
            decoded.get("inboxVersion") == 3 and type(decoded.get("pendingReceipts")) is int and
            decoded["pendingReceipts"] == 0, "Expected the current paired LP co-save with no pending receipts")
    saved = [actor for actor in decoded["actors"] if actor["id"] == 0x14]
    require(len(saved) == 1 and saved[0].get("active") is True and saved[0].get("admissionActive") is True and
            type(saved[0].get("pendingCommands")) is int and saved[0]["pendingCommands"] == 0,
            "No unambiguous committed player state in the co-save")
    player = saved[0]
    expected = {key: player[key] for key in ("day", "nutritionDay", "reserve")}
    expected.update(baseFormId=f"0x{player['baseId']:08X}", conditions=[region["condition"] for region in player["regions"]])
    for key, value in expected.items():
        require(start[key] == value == end[key], f"{key}: original sample, saved bytes and restored sample differ")
    return {"pass": True, "persisted": expected, "committedSequence": player["committedSequence"],
            "sessionBefore": before["session"], "sessionAfter": after["session"],
            "worldGenerationAfter": load["worldGeneration"],
            "scope": "Ordinary same-process saved checkpoint. Pending-receipt replay and SKEE appearance need separate evidence."}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("inspector", "ess", "skse", "save-receipt", "load-observation", "before", "after", "output"):
        parser.add_argument(f"--{name}", type=Path, required=True)
    args = parser.parse_args()
    paths = (args.inspector, args.ess, args.skse, args.save_receipt, args.load_observation, args.before, args.after)
    pins = {str(path.resolve()): digest(path) for path in paths}
    read = lambda path: json.loads(path.read_bytes())
    pair = verify_pair(read(args.save_receipt), args.ess, args.skse)
    decoded = subprocess.run([str(args.inspector.resolve()), str(args.skse.resolve())], capture_output=True,
                             check=True, timeout=15)
    report = compare_checkpoint(read(args.before), read(args.after), json.loads(decoded.stdout), read(args.load_observation))
    require(all(digest(Path(path)) == expected for path, expected in pins.items()), "An evidence input changed during comparison")
    report.update(savePair=pair, inputs=pins)
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(report, indent=2, allow_nan=False) + "\n", encoding="utf-8")


if __name__ == "__main__":
    main()
