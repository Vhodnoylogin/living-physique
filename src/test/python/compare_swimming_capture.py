"""Compare a same-day all-body swim with paired LP co-saves and native replay."""

import argparse
import json
import math
from pathlib import Path
import subprocess

from compare_live_meal import number, require
from compare_observed_activity import checkpoint, saved_player
from compare_save_checkpoint import check_snapshot, digest, verify_pair
import compare_survival_swim as survival
from live_modes.projection_oracle import REGIONS, projection_state
from scenario_receipts import canonical
from swim_morph_storage import compare_storage
from stock_pacing import exchange, read


SECONDS_TOLERANCE = 1e-7
SCALAR_TOLERANCE = 2e-10
MAX_DAY = math.nextafter(float(2**63), 0.0)


def swim_seconds(regions, activity, daily_limit):
    """Recover admitted time from all six uncapped daily loads."""
    require(len(regions) == len(REGIONS), "Saved load vector has the wrong length")
    weights = [activity["scale"] * activity["regions"].get(region, 0) for region in REGIONS]
    loads = [row["dailyLoad"] for row in regions]
    require(all(weight > 0 for weight in weights) and
            all(number(load, math.nextafter(0., math.inf), math.nextafter(daily_limit, 0.)) for load in loads),
            "All six swimming loads must be positive and below their daily cap")
    seconds = [load / weight for load, weight in zip(loads, weights, strict=True)]
    require(max(seconds) - min(seconds) <= SECONDS_TOLERANCE,
            "Six saved loads do not share one admitted swimming duration")
    return math.fsum(seconds) / len(seconds)


def continuous_scene_days(scenes):
    names = ("before", "swimStart", "swimEnd", "after")
    rows = [scenes[name] for name in names]
    cells = {row.get("cell", {}).get("formId") for row in rows}
    require(len(cells) == 1 and None not in cells and "0x00000000" not in cells and
            all(row.get("playerLoaded") is True and number(row.get("daysPassed"), 0, MAX_DAY) for row in rows),
            "Independent swimming scenes must show a loaded player in one cell")
    days = [row["daysPassed"] for row in rows]
    require(days == sorted(days) and math.floor(days[0]) == math.floor(days[-1]),
            "Swimming checkpoints require one observed calendar day")
    for row in rows:
        position = row.get("position")
        require(isinstance(position, list) and len(position) == 3 and all(number(v, -1e8, 1e8) for v in position),
                "Scene has no finite player position")
    return days


def positive_reserve_comparison(reserves, conditions, seed, native, common, epsilon, expected_cost):
    """Isolate reserve's projection at the SAME observed final muscle conditions."""
    require(set(reserves) == {"beforeCache", "beforeSave", "afterPassivePrefix", "passiveOnly", "afterSave", "afterCache"} and
            all(number(value, math.nextafter(0., math.inf), math.nextafter(1., 0.)) for value in reserves.values()),
            "Positive-reserve evidence requires positive, unsaturated committed origin, passive-only and final reserves")
    measured_cost = reserves["passiveOnly"] - reserves["afterSave"]
    require(expected_cost > SCALAR_TOLERANCE and measured_cost > SCALAR_TOLERANCE and
            math.isclose(measured_cost, expected_cost, rel_tol=0, abs_tol=SCALAR_TOLERANCE),
            "Positive reserve expenditure differs from the native exercise cost")
    values = (reserves["afterSave"], reserves["passiveOnly"])
    paired = exchange(native, [{**common, "op": "evaluate", "state": projection_state(seed, conditions, value)}
                              for value in values])
    for result, value in zip(paired, values, strict=True):
        require(result["nutrition"]["reserve"] == value and
                [result["regions"][region]["condition"] for region in REGIONS] == conditions,
                "Paired reserve projection did not preserve the observed final muscular conditions")
    measured, passive = (result["morphs"] for result in paired)
    require(measured.keys() == passive.keys(), "Paired projection morph targets differ")
    differences = {name: {"measuredReserveProjection": value, "passiveOnlyReserveProjection": passive[name],
                          "difference": value - passive[name], "atOrAboveMorphEpsilon": abs(value - passive[name]) >= epsilon}
                   for name, value in measured.items() if value != passive[name]}
    return {"reserves": reserves, "measuredExerciseReserveCost": measured_cost, "nativeExerciseReserveCost": expected_cost,
            "sameObservedConditions": dict(zip(REGIONS, conditions, strict=True)), "morphEpsilon": epsilon,
            "projectedMorphDifferences": differences,
            "morphsAtOrAboveEpsilon": sorted(name for name, row in differences.items() if row["atOrAboveMorphEpsilon"]),
            "maximumAbsoluteMorphDifference": max((abs(row["difference"]) for row in differences.values()), default=0.),
            "unchangedMorphCount": len(measured) - len(differences),
            "scope": "Native projection counterfactual at the same final muscle conditions. Epsilon is a numerical comparison "
                     "to the configured write threshold, not proof of applied RaceMenu storage, visible fat loss or a rendered mesh."}


def compare(capture, before_file, after_file, native, config, profile, *, positive_reserve=False):
    mode = config["settings"]["nutrition"]["mode"]
    require(mode in {"standalone", "survival"} and capture.get("nutritionMode", "standalone") == mode,
            "Swimming comparison needs the captured standalone or Survival configuration")
    check = survival.checkpoint if mode == "survival" else checkpoint
    first, last = (check(capture[key]["player"], key) for key in ("before", "after"))
    require(capture["before"]["player"]["session"] == capture["after"]["player"]["session"] and
            first["incarnation"] == last["incarnation"] and first["revision"] < last["revision"],
            "Expected a single swimming session with advancing player state")
    if mode == "survival":
        start, origin, start_day, before_pending, end, end_day, after_pending, globals_samples = survival.saves(
            capture, before_file, after_file)
    else:
        start, origin, start_day, before_pending = saved_player(before_file)
        end, _, end_day, after_pending = saved_player(after_file)
    require(type(before_file.get("runtimeVersion")) is int and 0 < before_file["runtimeVersion"] == after_file.get("runtimeVersion") and
            start["committedSequence"] + len(before_pending) < end["committedSequence"],
            "Expected committed exercise between both current-runtime save pairs")
    activity = config["settings"]["activities"]["swim"]
    rules = config["settings"]["rules"]
    require(activity["energyPerUnit"] > 0 and
            profile in (config["settings"]["maleProfile"], config["settings"]["femaleProfile"]) and
            all(row["condition"] == row["dailyLoad"] == 0 for row in start["regions"]) and not any(first["conditions"]),
            "Expected fresh baseline loads and a swimming configuration with energy expenditure")
    seconds = swim_seconds(end["regions"], activity, rules["dailyLimit"])
    movement = capture["movement"]
    minimum, maximum = movement["minimumEligibleSeconds"], movement["maximumEligibleSeconds"]
    require(number(maximum, math.nextafter(0., math.inf), 86400) and number(minimum, 0, maximum) and
            minimum - SECONDS_TOLERANCE <= seconds <= maximum + SECONDS_TOLERANCE,
            "Inferred swimming time is outside the independently observed opportunity")
    if "minimumRequiredAdmittedSeconds" in capture:
        floor = capture["minimumRequiredAdmittedSeconds"]
        require(number(floor, math.nextafter(0., math.inf), maximum) and seconds + SECONDS_TOLERANCE >= floor,
                "Inferred swimming time did not meet the declared admitted-time coverage floor")
    observed_before, swim_start, swim_end, observed_after = continuous_scene_days(capture["scenes"])
    final_days = {row["lastActiveDay"] for row in end["regions"]}
    require(len(final_days) == 1, "All six regions must record the same final swim day")
    active = final_days.pop()
    require(math.floor(first["day"]) == math.floor(observed_before) and
            first["day"] <= start["day"] <= start_day <= swim_start <= active <= swim_end and
            active <= end["day"] <= end_day <= observed_after and active <= last["day"] <= observed_after and
            max(end_day, last["day"]) <= min(row["lastActiveDay"] for row in start["regions"]) + rules["graceDays"],
            "Swimming or save endpoints are outside the observed calendar and fresh-player grace window")

    common = {"schema": 1, "config": config, "profile": profile}
    end_checkpoint = {**end, "conditions": [row["condition"] for row in end["regions"]]}
    if mode == "survival":
        native_origin, expected, live, reserve_evidence = survival.replay(
            native, common, first, origin, start_day, seconds, active, end_checkpoint, last, globals_samples,
            positive_reserve=positive_reserve)
    else:
        initial, native_origin = exchange(native, [{**common, "op": "initial", "day": first["day"]},
                                                  {**common, "op": "evaluate", "state": origin}])
        baseline = projection_state(initial["state"], first["conditions"], first["reserve"])
        origin_expected, workout, passive = exchange(native, [
            {**common, "op": "advance", "state": baseline, "day": start_day},
            {**common, "op": "activity", "activity": "swim", "units": seconds, "state": origin, "day": active},
            {**common, "op": "advance", "state": origin, "day": end["day"]}])
        require(math.isclose(origin_expected["nutrition"]["reserve"], native_origin["nutrition"]["reserve"],
                             rel_tol=0, abs_tol=SCALAR_TOLERANCE), "Before-save reserve is inconsistent with the quiet starting interval")
        expected, live = exchange(native, [{**common, "op": "advance", "state": workout["state"], "day": day}
                                          for day in (end["day"], last["day"])])
        check_snapshot(end_checkpoint, expected, "after-save swimming state")
        check_snapshot(last, live, "post-swim player cache")
        energy_reserve = passive["nutrition"]["reserve"] - end["reserve"]
        require(energy_reserve > SCALAR_TOLERANCE,
                "Observed exercise did not measurably spend reserve beyond passive loss")
        reserve_evidence = {"passiveOnlyReserve": passive["nutrition"]["reserve"], "exerciseReserveCost": energy_reserve}
    require(not any(native_origin["regions"][region]["condition"] for region in REGIONS),
            "Saved starting prefix is not neutral")
    require(all(number(value, math.nextafter(0., math.inf), 1) for value in end_checkpoint["conditions"] + last["conditions"]),
            "Swimming must grow all six saved and observed regions")
    epsilon = config["settings"]["morphEpsilon"]
    changed_morphs = {name: value for name, value in expected["morphs"].items()
                      if abs(value - native_origin["morphs"][name]) >= epsilon}
    result = {"pass": True, "profile": profile, "admittedSecondsInferredFromLoads": seconds,
            "observedOpportunitySeconds": [minimum, maximum], "finalSwimDay": active,
            "afterSaveConditions": dict(zip(REGIONS, end_checkpoint["conditions"], strict=True)),
            "afterSaveReserve": end["reserve"], "projectedMorphChangesAtOrAboveEpsilon": changed_morphs,
            "beforePassiveCommands": len(before_pending),
            "afterPassiveCommands": len(after_pending),
            "scope": f"Numerical consistency with a same-day swim in {mode} mode. The physical swim, "
                     "same process, fixture and absence of other actions need independent run evidence."}
    result.update({"survivalReserveComparison": reserve_evidence} if mode == "survival" else reserve_evidence)
    if "minimumRequiredAdmittedSeconds" in capture:
        result["minimumRequiredAdmittedSeconds"] = capture["minimumRequiredAdmittedSeconds"]
    if "appliedMorphStorage" in capture:
        result["observedRaceMenuStorage"] = compare_storage(capture["appliedMorphStorage"], live["morphs"], epsilon, sign=1)
    if positive_reserve and mode == "standalone":
        nutrition = config["settings"]["nutrition"]
        expected_cost = workout["effects"]["nutrition"]["energyPortions"] / (
            nutrition["basalPerDay"] * nutrition["reserveDays"])
        result["positiveReserveComparison"] = positive_reserve_comparison({
            "beforeCache": first["reserve"], "beforeSave": start["reserve"],
            "afterPassivePrefix": native_origin["nutrition"]["reserve"],
            "passiveOnly": passive["nutrition"]["reserve"], "afterSave": end["reserve"], "afterCache": last["reserve"]},
            end_checkpoint["conditions"], expected["state"], native, common, epsilon, expected_cost)
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("captures", "inspector", "native", "resources", "output"):
        parser.add_argument(f"--{name}", type=Path, required=True)
    parser.add_argument("--profile", choices=("himbo", "cbbe", "3ba", "bhunp"), required=True)
    parser.add_argument("--positive-reserve", action="store_true",
                        help="Require positive unsaturated reserve through the interval and isolate its native morph projection")
    args = parser.parse_args()
    capture = read(args.captures)
    root = args.captures.resolve().parent
    native = [str(args.native.resolve())]
    config_files = [args.resources / "settings.json", *sorted((args.resources / "profiles").glob("*.json"))]
    pairs = {key: tuple((root / capture[key][ext]).resolve() for ext in ("ess", "skse")) for key in ("before", "after")}
    require(all(not left.samefile(right) for left, right in zip(pairs["before"], pairs["after"], strict=True)),
            "Use two distinct owned save pairs")
    evidence = (root / capture["movement"]["evidencePath"]).resolve()
    paths = (args.captures, args.native, args.inspector, evidence, *config_files, *pairs["before"], *pairs["after"])
    pins = {str(path.resolve()): digest(path) for path in paths}
    require(pins[str(evidence)] == capture["movement"]["evidenceSha256"], "Movement evidence changed or lacks an exact pin")
    if "appliedMorphStorage" in capture:
        originals = read(evidence)
        require(canonical(originals["capture"].get("appliedMorphStorage")) == canonical(capture["appliedMorphStorage"]) and
                bool(originals.get("acceptedStepReceipts")), "RaceMenu reads differ from the collected original attempts")
        for path, expected in originals["inputs"].items():
            path = str(Path(path).resolve())
            require(pins.setdefault(path, expected) == expected and digest(Path(path)) == expected,
                    "A collected original RaceMenu or attempt input changed")
    config = {"settings": read(config_files[0]), "profiles": [read(path) for path in config_files[1:]]}
    decoded = {}
    for key, (ess, skse) in pairs.items():
        verify_pair(capture[key]["saveReceipt"], ess, skse)
        run = subprocess.run([str(args.inspector.resolve()), str(skse), "--player-replay"],
                             capture_output=True, check=True, timeout=15)
        decoded[key] = json.loads(run.stdout)
    result = compare(capture, decoded["before"], decoded["after"], native, config, args.profile,
                     positive_reserve=args.positive_reserve)
    require(str(args.output.resolve()) not in pins and all(digest(Path(path)) == expected for path, expected in pins.items()),
            "A pinned input changed during replay or was selected as the output path")
    args.output.write_text(json.dumps({**result, "inputs": pins}, indent=2, allow_nan=False) + "\n", encoding="utf-8")


if __name__ == "__main__":
    main()
