"""Compare Survival meal evidence using the frozen sample rather than the latest globals."""

import argparse
import json
from pathlib import Path

from compare_live_meal import compare, number, require, validate_checkpoint
from compare_save_checkpoint import digest
from live_modes.projection_oracle import f32


def band(hunger, threshold):
    return "well-fed" if hunger < threshold else "hungry"


def official(value, label):
    raw = value.get("officialSurvivalGlobals")
    require(isinstance(raw, dict) and raw.get("providerLoaded") is True and
            type(raw.get("enabled")) in (float, int) and raw["enabled"] == 1,
            f"{label}: the official Survival mode was not observed enabled")
    upper_float = 3.4028234663852886e38
    maximum = raw.get("maximum")
    require(number(maximum, 0, upper_float) and maximum > 0 and
            number(raw.get("hunger"), 0, maximum) and number(raw.get("stage1"), 0, maximum) and
            raw["stage1"] < maximum, f"{label}: incomplete or invalid official Survival globals")
    # The engine globals are binary32 and the native adapter divides them
    # before widening to its scalar sample type.
    for name in ("enabled", "hunger", "maximum", "stage1"):
        require(raw[name] == f32(raw[name]), f"{label}: {name} is not a binary32 game global")
    hunger, threshold = f32(raw["hunger"] / maximum), f32(raw["stage1"] / maximum)
    require(threshold < 1, f"{label}: normalized Survival threshold is out of range")
    return {"raw": raw, "hunger": hunger, "wellFedThreshold": threshold, "band": band(hunger, threshold)}


def classify_capture(before, after, consume, item, role):
    require(before.get("nutritionMode") == after.get("nutritionMode") == 2,
            "Expected the actual LP Survival mode throughout the capture")
    inventory = consume.get("inventory", {})
    require(consume.get("gameplay", {}).get("completed") is True and inventory.get("consumed") is True and
            inventory.get("itemFormId") == item and inventory.get("open") is True and inventory.get("paused") is True and
            type(inventory.get("beforeCount")) is int and inventory["beforeCount"] == 1 and
            type(inventory.get("afterCount")) is int and inventory["afterCount"] == 0,
            "Missing exact ordinary one-item Inventory action evidence")
    initial = official(before, "before consumption")
    later = official(after, "after consumption")
    require(initial["raw"]["maximum"] == later["raw"]["maximum"] and
            initial["raw"]["stage1"] == later["raw"]["stage1"], "Official Survival calibration changed during the meal")
    require(initial["band"] == role and abs(initial["hunger"] - initial["wellFedThreshold"]) >= .005,
            "The prepared game fixture was not in the declared, measurable Survival band")
    meal = after.get("lastAdmittedMeal")
    frozen = meal.get("survival") if isinstance(meal, dict) else None
    require(isinstance(frozen, dict) and all(frozen.get(key) is True for key in ("available", "enabled", "modeKnown")) and
            number(frozen.get("hunger"), 0, 1) and frozen.get("wellFedThreshold") == initial["wellFedThreshold"],
            "No comparable frozen official Survival sample was admitted")
    actual = band(frozen["hunger"], frozen["wellFedThreshold"])
    return {"declaredBand": role, "admittedBand": actual, "coversDeclaredBand": actual == role,
            "classification": "same-band" if actual == role else "transition-before-admission",
            "beforeOfficial": initial, "laterOfficial": later, "admittedSample": frozen}


def verify_after_close(after, closed):
    paused = validate_checkpoint(after, "after consumption", paused=True)
    settled = validate_checkpoint(closed, "after close", paused=False)
    require(after["session"] == closed["session"] and after["nutritionMode"] == closed["nutritionMode"] and
            after["admittedMeals"] == closed["admittedMeals"] and after["lastAdmittedMeal"] == closed.get("lastAdmittedMeal") and
            all(paused[key] == settled[key] for key in ("baseFormId", "incarnation", "day", "reserve", "conditions")),
            "An additional meal, clock or body change appeared across the Inventory close")
    current = official(closed, "after close")
    previous = official(after, "after consumption")
    require(current["raw"]["maximum"] == previous["raw"]["maximum"] and current["raw"]["stage1"] == previous["raw"]["stage1"],
            "Official Survival calibration changed across Inventory close")
    return current


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("before", "after", "consume", "native", "resources", "output"):
        parser.add_argument(f"--{name}", type=Path, required=True)
    parser.add_argument("--after-close", type=Path, help="Optional settled gameplay checkpoint at the same frozen day")
    parser.add_argument("--item", required=True)
    parser.add_argument("--profile", required=True)
    parser.add_argument("--role", choices=("hungry", "well-fed"), required=True)
    args = parser.parse_args()
    read = lambda path: json.loads(path.read_bytes())
    settings = args.resources / "settings.json"
    profiles = sorted((args.resources / "profiles").glob("*.json"))
    paths = [args.before, args.after, args.consume, args.native, settings, *profiles]
    if args.after_close:
        paths.append(args.after_close)
    pins = {str(path.resolve()): digest(path) for path in paths}
    before, after, consume = read(args.before), read(args.after), read(args.consume)
    evidence = classify_capture(before, after, consume, args.item, args.role)
    if args.after_close:
        evidence["afterCloseOfficial"] = verify_after_close(after, read(args.after_close))
    config = {"settings": read(settings), "profiles": [read(path) for path in profiles]}
    result = compare(before, after, args.item, True, evidence["admittedBand"],
                     [str(args.native.resolve())], config, args.profile)
    report = {"coversDeclaredBand": evidence["coversDeclaredBand"], "numericalMatch": result["pass"],
              "capture": evidence, "nativeReplay": result, "inputs": pins,
              "scope": "Correlated frozen-calendar Inventory checkpoints. Provider and fixture provenance require independently qualified receipts."}
    require(all(digest(Path(path)) == expected for path, expected in pins.items()), "A pinned evidence file changed during replay")
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(report, indent=2, allow_nan=False) + "\n", encoding="utf-8")


if __name__ == "__main__":
    main()
