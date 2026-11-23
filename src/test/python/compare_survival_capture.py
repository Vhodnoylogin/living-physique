"""Verify which Bethesda hunger sample governed an ordinary Inventory meal."""

import argparse
import json
from pathlib import Path

from compare_live_meal import (compare, number, require, stationary_scenes, validate_checkpoint,
                               validate_consumption, validate_pair)
from compare_save_checkpoint import digest
from live_modes.projection_oracle import f32, projection_state
from stock_pacing import exchange


RESERVE_TOLERANCE = 1e-6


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
    validate_consumption(consume, item)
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
            "admittedHungerMatches": {"beforeConsumption": frozen["hunger"] == initial["hunger"],
                                      "afterConsumption": frozen["hunger"] == later["hunger"]},
            "beforeOfficial": initial, "laterOfficial": later, "admittedSample": frozen}


def verify_after_close(after, closed, *, observed_clock=False):
    paused = validate_checkpoint(after, "after consumption", paused=True)
    pending = closed.get("cached", {}).get("pendingCommands", 0) if observed_clock else 0
    require(type(pending) is int and pending >= 0, "Invalid pending command count after Inventory close")
    settled = validate_checkpoint(closed, "after close", paused=False, pending_commands=pending)
    state_matches = all(paused[key] == settled[key] for key in ("day", "reserve", "conditions"))
    if observed_clock:
        require(settled.get("nutritionSource") == 2, "After-close LP source differs from Survival")
        state_matches = state_matches or (settled["day"] > paused["day"] and
            settled["reserve"] <= paused["reserve"] + 1e-12 and
            all(current <= previous + 1e-12 for previous, current in zip(paused["conditions"], settled["conditions"])))
    require(after["session"] == closed["session"] and after["nutritionMode"] == closed["nutritionMode"] and
            after["admittedMeals"] == closed["admittedMeals"] and after["lastAdmittedMeal"] == closed.get("lastAdmittedMeal") and
            state_matches and all(paused[key] == settled[key] for key in ("baseFormId", "incarnation")),
            "An additional meal or an inconsistent clock/body change appeared across the Inventory close")
    current = official(closed, "after close")
    previous = official(after, "after consumption")
    require(current["raw"]["maximum"] == previous["raw"]["maximum"] and current["raw"]["stage1"] == previous["raw"]["stage1"],
            "Official Survival calibration changed across Inventory close")
    return current


def compare_observed(before, after, evidence, item, scenes, native, config, profile):
    sample = validate_pair(before, after, item, True, evidence["admittedBand"], observed_clock=True)
    threshold = sample["wellFedThreshold"]
    require(sample["hunger"] == f32(sample["hunger"]), "Admitted hunger is not binary32")
    require(threshold > 0, "Survival surplus gate needs a positive threshold to distinguish both bands")
    start, end = before["cached"], after["cached"]
    require(start.get("nutritionSource") == end.get("nutritionSource") == 2,
            "Observed LP nutrition source differs from Survival")
    stationary_scenes(*scenes)
    day = end["day"]
    require(scenes[0]["daysPassed"] <= day <= scenes[1]["daysPassed"],
            "Committed meal day lies outside the independent Inventory clock bracket")

    base = {"schema": 1, "config": config, "profile": profile}
    describe, initial = exchange(native, [{**base, "op": "describe"}, {**base, "op": "initial", "day": start["day"]}])
    require(describe["nutrition"]["mode"] == "survival", "The pinned settings do not match the observed Survival mode")
    # Only the reserve is compared here. Unobserved regional history and the
    # previous held hunger sample require full saved state for exact replay.
    state = projection_state(initial["state"], start["conditions"], start["reserve"])
    passive = exchange(native, [{**base, "op": "advance", "day": day, "state": state,
                                 "survival": {**sample, "hunger": hunger}} for hunger in (1., 0.)])
    surplus = exchange(native, [{**base, "op": "feed", "day": day, "state": advanced["state"],
                                  "survival": {**sample, "hunger": 0.},
                                  "portions": describe["nutrition"]["foodPortion"]} for advanced in passive])
    bounds = {label: [result["nutrition"]["reserve"] for result in results]
              for label, results in (("hungry", passive), ("well-fed", surplus))}
    observed = end["reserve"]
    matching = [label for label, (minimum, maximum) in bounds.items()
                if minimum - RESERVE_TOLERANCE <= observed <= maximum + RESERVE_TOLERANCE]
    require(evidence["admittedBand"] in matching, "Observed reserve is outside the native bounds for the admitted band")
    gate_distinguished = len(matching) == 1
    return {"pass": True, "method": "observed-clock-reserve-bounds", "observedReserve": observed,
            "reserveBounds": bounds, "compatibleBands": matching, "gateDistinguished": gate_distinguished,
            "declaredBandDistinguished": evidence["coversDeclaredBand"] and gate_distinguished,
            "frozenVsLatestDistinguishable": gate_distinguished and evidence["laterOfficial"]["band"] not in matching,
            "replayedGameDays": day - start["day"], "observedSceneDays": [scene["daysPassed"] for scene in scenes],
            "scope": "Reserve bounds cover any passive hunger history at a fixed threshold and configuration. "
                     "They require a stationary food-only interval and establish no SKEE application."}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("before", "after", "consume", "native", "resources", "output"):
        parser.add_argument(f"--{name}", type=Path, required=True)
    parser.add_argument("--after-close", type=Path, help="Unpaused LP and Bethesda readback after Inventory closes")
    parser.add_argument("--observed-clock", action="store_true", help="Bound elapsed passive reserve loss under the ordinary calendar")
    parser.add_argument("--scene-before", type=Path, help="Independent unpaused scene before opening Inventory")
    parser.add_argument("--scene-after", type=Path, help="Independent unpaused scene after closing Inventory")
    parser.add_argument("--save-captures", type=Path, help="Optional pair of owned co-saves for exact observed-clock replay")
    parser.add_argument("--inspector", type=Path, help="Matching native co-save inspector for exact replay")
    parser.add_argument("--reload-capture", type=Path, help="Optional owned after-meal reload evidence for exact replay")
    parser.add_argument("--item", required=True)
    parser.add_argument("--profile", required=True)
    parser.add_argument("--role", choices=("hungry", "well-fed"), required=True)
    args = parser.parse_args()
    if args.observed_clock and not all((args.scene_before, args.scene_after, args.after_close)):
        parser.error("Observed-clock mode requires --scene-before, --scene-after and --after-close")
    if (args.scene_before or args.scene_after or args.save_captures or args.inspector) and not args.observed_clock:
        parser.error("Scene and owned save comparisons require --observed-clock")
    if bool(args.save_captures) != bool(args.inspector):
        parser.error("Exact replay requires both --save-captures and --inspector")
    if args.reload_capture and not args.save_captures:
        parser.error("Reload evidence requires --save-captures and --inspector in observed-clock mode")
    read = lambda path: json.loads(path.read_bytes())
    settings = args.resources / "settings.json"
    profiles = sorted((args.resources / "profiles").glob("*.json"))
    paths = (args.before, args.after, args.consume, args.native, settings, *profiles,
             args.after_close, args.scene_before, args.scene_after, args.save_captures, args.inspector, args.reload_capture)
    pins = {str(path.resolve()): digest(path) for path in paths if path}
    before, after, consume = read(args.before), read(args.after), read(args.consume)
    evidence = classify_capture(before, after, consume, args.item, args.role)
    closed = read(args.after_close) if args.after_close else None
    if closed is not None:
        evidence["afterCloseOfficial"] = verify_after_close(after, closed, observed_clock=args.observed_clock)
    config = {"settings": read(settings), "profiles": [read(path) for path in profiles]}
    native = [str(args.native.resolve())]
    if args.observed_clock:
        scenes = (read(args.scene_before), read(args.scene_after))
        result = compare_observed(before, after, evidence, args.item, scenes, native, config, args.profile)
    else:
        result = compare(before, after, args.item, True, evidence["admittedBand"], native, config, args.profile)
    report = {"coversDeclaredBand": result.get("declaredBandDistinguished", evidence["coversDeclaredBand"]),
              "numericalMatch": result["pass"], "capture": evidence, "nativeReplay": result, "inputs": pins,
              "scope": "Correlated Inventory checkpoints. Provider and fixture provenance require independently qualified receipts."}
    if args.save_captures:
        from compare_survival_meal_replay import compare_owned

        exact = compare_owned(before, after, evidence["admittedSample"], read(args.save_captures),
                              args.inspector.resolve(), native, config, args.profile,
                              capture_root=args.save_captures.resolve().parent, after_close=closed,
                              reload_capture=read(args.reload_capture) if args.reload_capture else None)
        report["exactSavedReplay"] = exact
        report["coversDeclaredBand"] = evidence["coversDeclaredBand"] and (result["gateDistinguished"] or exact["gateDistinguished"])
        for path, expected in exact["inputs"].items():
            require(pins.setdefault(path, expected) == expected, "Conflicting hashes for the same evidence path")
    require(str(args.output.resolve()) not in pins, "The report cannot replace a pinned input")
    require(all(digest(Path(path)) == expected for path, expected in pins.items()), "A pinned evidence file changed during replay")
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(report, indent=2, allow_nan=False) + "\n", encoding="utf-8")


if __name__ == "__main__":
    main()
