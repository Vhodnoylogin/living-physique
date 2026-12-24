"""Compare eight ordinary apples, seven witnessed days and owned nutrition morphs.

Snapshots do not expose the initial last-active clock or intermediate Survival
history. Muscle predictions therefore retain the fresh-player grace range;
Survival reserve retains maximum/zero-hunger passive bounds. Original run,
continuous pause/rest, installed resources and rendered images remain separate.
"""

import argparse
import math
from pathlib import Path
import json
import subprocess

from build_checkpoint_steps import PLAYER
from build_food_reserve_series import (APPLE, FED_MAX, FED_MIN, IDLE_DAYS, LEAN_MAX, LEAN_MORPH as LEAN,
                                       MEALS, MORPH as FAT)
from compare_live_meal import number, require, stationary_scenes, validate_checkpoint, validate_pair
from compare_observed_activity import native_wait, saved_player as saved_standalone
from compare_passive_survival import held_sample
from compare_player_activity_capture import observed_keyed_value
from compare_save_checkpoint import digest, verify_owned_load, verify_pair
from compare_survival_capture import official
from compare_survival_meal_replay import saved_player as saved_survival
from live_modes.projection_oracle import REGIONS, projection_state
from scenario_receipts import canonical
from stock_pacing import exchange, read
from swim_morph_storage import anchor_identity


WAIT_IDS = tuple(f"lp-food-idle-day-{index}" for index in range(1, IDLE_DAYS + 1))
EPSILON = 1e-6
FLOAT_TOLERANCE = 2e-8
MAX_DAY = math.nextafter(float(2**63), 0.)
RELOAD_MORPHS = {"food-reserve-fed": (FAT,), "food-reserve-lean": (FAT, LEAN)}
STANDALONE_SAMPLE = {"available": False, "enabled": False, "modeKnown": True, "hunger": 0., "wellFedThreshold": .08}


def same(left, right):
    return canonical(left) == canonical(right)


def consumption(consume, before_count):
    item = consume.get("inventory", {})
    require(consume.get("gameplay", {}).get("completed") is True and
            consume["gameplay"].get("action") == "inventory-consume-selected" and item.get("consumed") is True and
            item.get("itemFormId") == APPLE and item.get("open") is True and item.get("paused") is True and
            type(item.get("beforeCount")) is int and item["beforeCount"] == before_count and
            type(item.get("afterCount")) is int and item["afterCount"] == before_count - 1 and
            type(item.get("quantityDeltaItems")) is int and item["quantityDeltaItems"] == -1,
            "Expected one ordinary apple consumption in the original 8-to-0 Inventory sequence")


def wait_series(rows, scenes):
    require(isinstance(rows, list) and len(rows) == len(WAIT_IDS), "Expected seven original ordinary 24-hour wait rows")
    intervals = [native_wait(row, action_id) for row, action_id in zip(rows, WAIT_IDS, strict=True)]
    world = {key: intervals[0][2].get(key) for key in ("runId", "game", "worldGeneration", "port")}
    require(type(world["runId"]) is str and world["runId"] and type(world["game"]) is dict and
            type(world["game"].get("pid")) is int and world["game"]["pid"] > 0 and
            type(world["game"].get("birth")) is int and world["game"]["birth"] > 0 and
            type(world["game"].get("path")) is str and
            world["game"]["path"].replace("\\", "/").casefold().endswith("/skyrimse.exe") and
            type(world["worldGeneration"]) is int and world["worldGeneration"] > 0 and
            type(world["port"]) is int and 0 < world["port"] <= 65535,
            "Waits lack an exact owned Skyrim SE process/world")
    commands = []
    for index, (before, after, evidence) in enumerate(intervals):
        require(all(same(evidence.get(key), value) for key, value in world.items()) and
                before.get("cellFormId") == after.get("cellFormId") == scenes["beforeInventory"]["cell"]["formId"] and
                scenes["afterInventory"]["daysPassed"] <= before["daysPassed"] < after["daysPassed"] <= scenes["afterWait"]["daysPassed"],
                "Wait changed owned world/cell or escaped its independent calendar bracket")
        commands.append(evidence["commandId"])
        if index:
            previous = intervals[index - 1][1]
            require(previous["daysPassed"] <= before["daysPassed"] and
                    previous["receivedAtMonotonic"] < before["requestedAtMonotonic"], "Ordinary waits overlap or were reordered")
    require(len(set(commands)) == len(commands), "Repeated native wait command identity")
    return intervals, world


def storage(row, name):
    value = observed_keyed_value(row, name)
    result = row["result"]
    actor, incarnation = result["actor"], result.get("incarnation", {})
    require(actor.get("sex") == "male" and number(actor.get("weight"), 0, 100) and
            type(incarnation.get("runtimeHandle")) is int and incarnation["runtimeHandle"] > 0 and
            same(anchor_identity(result.get("providerObservation", {}), incarnation["runtimeHandle"]), incarnation) and
            number(row.get("at"), 0, MAX_DAY), "Nutrition storage has no original loaded male player incarnation")
    return value, incarnation, actor["weight"]


def compare(capture, native, config):
    mode = capture.get("nutritionMode")
    require(mode in ("standalone", "survival") and config["settings"]["nutrition"] == {
        "mode": mode, "basalPerDay": 3., "reserveDays": 14., "foodPortion": 1., "maxMeal": 8.} and
        config["settings"].get("enabled") is True and config["settings"]["actors"].get("player") is True and
        config["settings"].get("maleProfile") == "himbo", "Expected enabled player, stock nutrition and the HIMBO profile")
    source = 1 if mode == "standalone" else 2
    scenes = capture["scenes"]
    require(set(scenes) == {"beforeInventory", "afterInventory", "afterWait"}, "Missing independent food/idle scenes")
    stationary_scenes(scenes["beforeInventory"], scenes["afterInventory"])
    stationary_scenes(scenes["afterInventory"], scenes["afterWait"])
    scene_days = [scenes[name]["daysPassed"] for name in ("beforeInventory", "afterInventory", "afterWait")]
    require(scene_days == sorted(scene_days), "Food/idle scene calendar moved backwards")
    intervals, world = wait_series(capture["waits"], scenes)
    before = capture["beforePlayer"]
    start = validate_checkpoint(before, "before Inventory food", paused=True)
    require(start["baseFormId"] == PLAYER["base"] and before["nutritionMode"] == source and
            start.get("nutritionSource") == source and before["admittedMeals"] == 0 and "lastAdmittedMeal" not in before and
            all(value == 0 for value in start["conditions"]) and number(start["reserve"], -.01, EPSILON) and
            start["day"] <= scenes["afterInventory"]["daysPassed"], "Expected a fresh neutral player within initial grace")
    meals = capture["meals"]
    require(isinstance(meals, list) and len(meals) == MEALS, "Expected eight individually committed apples")
    common = {"schema": 1, "profile": "himbo", "config": config}
    def call(**request):
        return exchange(native, [{**common, **request}])[0]
    def baseline(cached):
        initial = call(op="initial", day=cached["day"])
        return projection_state(initial["state"], cached["conditions"], cached["reserve"])
    def advance_bounds(cached, day, sample):
        return passive_replay(call, mode, baseline(cached), day, sample)
    def in_reserve(cached, predictions, label):
        return reserve_bounds(cached["reserve"], predictions, label)

    calibration = official(before, "before food") if mode == "survival" else None
    if calibration:
        require(calibration["band"] == "well-fed", "Survival series must begin naturally below stage1")
    def observed_sample(raw, label):
        if mode == "standalone":
            return STANDALONE_SAMPLE
        observed = official(raw, label)
        require(all(observed["raw"][key] == calibration["raw"][key] for key in ("maximum", "stage1")), "Official Survival calibration changed")
        return {"available": True, "enabled": True, "modeKnown": True,
                "hunger": observed["hunger"], "wellFedThreshold": observed["wellFedThreshold"]}
    def checkpoint(raw, label, paused, count):
        pending = 0 if paused else raw.get("cached", {}).get("pendingCommands")
        require(type(pending) is int and pending >= 0, label + ": invalid pending command count")
        cached = validate_checkpoint(raw, label, paused, pending_commands=pending)
        require(raw["nutritionMode"] == source and cached.get("nutritionSource") == source and raw["session"] == before["session"] and
                raw["admittedMeals"] == count and cached["baseFormId"] == start["baseFormId"] and
                cached["incarnation"] == start["incarnation"] and type(cached.get("revision")) is int,
                label + ": player session, nutrition mode or admission count changed")
        observed_sample(raw, label)
        return cached
    require(type(start.get("revision")) is int, "Missing initial committed revision")
    sample = observed_sample(before, "before food")
    previous, previous_cached = before, start
    meal_reports, frozen = [], []
    for index, meal in enumerate(meals):
        consumption(meal["consume"], MEALS - index)
        raw = meal["player"]
        admitted = validate_pair(previous, raw, APPLE, True, "well-fed" if mode == "survival" else None, observed_clock=True)
        cached = checkpoint(raw, f"apple {index + 1}", True, index + 1)
        require(cached["revision"] > previous_cached["revision"] and cached["reserve"] > previous_cached["reserve"] + EPSILON and
                scenes["beforeInventory"]["daysPassed"] <= cached["day"] <= scenes["afterInventory"]["daysPassed"] and
                (index == 0 or cached["day"] == meals[0]["player"]["cached"]["day"]),
                "Each apple needs one measurable new committed surplus in the same paused Inventory clock")
        if mode == "survival":
            admitted = held_sample(admitted, "frozen fed meal")
            require(admitted["wellFedThreshold"] == calibration["wellFedThreshold"],
                    "Frozen fed meal uses a different official Survival threshold")
        passive = advance_bounds(previous_cached, cached["day"], admitted)
        predicted = [call(op="feed", day=cached["day"], state=value["state"], portions=1., survival=admitted) for value in passive]
        bounds = in_reserve(cached, predicted, f"apple {index + 1}")
        require(cached["reserve"] > max(value["nutrition"]["reserve"] for value in passive) + EPSILON,
                "Passive/no-food bounds also explain the purported apple credit")
        meal_reports.append({"beforeCount": MEALS - index, "afterCount": MEALS - index - 1,
                             "reserve": cached["reserve"], "nativeReserveBounds": bounds})
        frozen.append(admitted)
        previous, previous_cached, sample = raw, cached, admitted

    fed_raw, lean_raw = capture["fedPlayer"], capture["leanPlayer"]
    fed = checkpoint(fed_raw, "fed unpaused", False, MEALS)
    lean = checkpoint(lean_raw, "lean unpaused", False, MEALS)
    last_meal = meals[-1]["player"]["lastAdmittedMeal"]
    require(same(fed_raw.get("lastAdmittedMeal"), last_meal) and same(lean_raw.get("lastAdmittedMeal"), last_meal) and
            previous_cached["revision"] <= fed["revision"] < lean["revision"] and
            previous_cached["day"] <= fed["day"] <= intervals[0][0]["daysPassed"] and
            intervals[-1][1]["daysPassed"] <= lean["day"] <= scenes["afterWait"]["daysPassed"] and
            fed["day"] < lean["day"] and number(fed["reserve"], FED_MIN, FED_MAX) and lean["reserve"] <= LEAN_MAX and
            fed["reserve"] - lean["reserve"] > EPSILON,
            "Fed/lean checkpoints lack elapsed waits, retained meals, accumulated reserve or genuine depletion")
    fed_bounds = in_reserve(fed, advance_bounds(previous_cached, fed["day"], sample), "fed endpoint")
    lean_bounds = in_reserve(lean, advance_bounds(fed, lean["day"], observed_sample(fed_raw, "fed")), "lean endpoint")
    if mode == "survival":
        require(official(lean_raw, "lean")["band"] == "hungry", "Depleted Survival endpoint has no observed above-stage1 hunger")

    # Getters omit lastActiveDay. A fresh zero-condition state is still inside
    # grace; retain the full possible initial-day range instead of resetting it.
    grace = config["settings"]["rules"]["graceDays"]
    birth = [max(0., start["day"] - grace), start["day"]]
    muscle_bounds = {}
    for label, cached in [(f"meal{index + 1}", meal["player"]["cached"]) for index, meal in enumerate(meals)] + [("fed", fed), ("lean", lean)]:
        predictions = [call(op="advance", day=cached["day"], state=call(op="initial", day=day)["state"], survival=sample) for day in birth]
        bounds = [[min(value["regions"][region]["condition"] for value in predictions),
                   max(value["regions"][region]["condition"] for value in predictions)] for region in REGIONS]
        require(all(low - EPSILON <= value <= high + EPSILON for value, (low, high) in zip(cached["conditions"], bounds, strict=True)),
                label + ": muscle conditions differ from native fresh-player passive bounds")
        muscle_bounds[label] = bounds
    require(all(value < -EPSILON for value in lean["conditions"]), "All six untrained muscle regions must actually decline after seven days")

    stored_fat, stored_lean_fat, stored_lean = (storage(capture[key], morph) for key, morph in
                                              (("fedMorph", FAT), ("leanMorph", FAT), ("leanShape", LEAN)))
    require(same(stored_fat[1], stored_lean_fat[1]) and same(stored_fat[1], stored_lean[1]) and
            stored_fat[2] == stored_lean_fat[2] == stored_lean[2] and
            capture["fedMorph"]["at"] < min(capture["leanMorph"]["at"], capture["leanShape"]["at"]),
            "Nutrition storage crossed a native player incarnation, weight or original time order")
    fed_projected, lean_projected, same_muscle_fed = (
        call(op="evaluate", state=projection_state(call(op="initial", day=lean["day"])["state"], conditions, reserve), survival=sample)
        for conditions, reserve in ((fed["conditions"], fed["reserve"]), (lean["conditions"], lean["reserve"]), (lean["conditions"], fed["reserve"])))
    epsilon = config["settings"]["morphEpsilon"]
    for observed, target, label in ((stored_fat[0], fed_projected["morphs"][FAT], "fed fat"),
                                    (stored_lean_fat[0], lean_projected["morphs"][FAT], "lean fat"),
                                    (stored_lean[0], lean_projected["morphs"][LEAN], "lean shape")):
        require(abs(observed - target) <= epsilon + FLOAT_TOLERANCE, label + " storage differs from the native target and ordinary deadband")
    delta = same_muscle_fed["morphs"][FAT] - lean_projected["morphs"][FAT]
    require(stored_fat[0] > epsilon and 0 <= stored_lean_fat[0] <= epsilon + FLOAT_TOLERANCE and
            stored_fat[0] - stored_lean_fat[0] > epsilon and stored_lean[0] >= .01 and
            lean_projected["morphs"][LEAN] >= .01 and delta > epsilon,
            "Independent owned storage does not demonstrate fat accumulation, fat depletion and a measurable Lean shape")
    return {"pass": True, "nutritionMode": mode, "profile": "himbo", "ordinaryAppleCommits": MEALS,
            "world": world, "mealResults": meal_reports, "frozenMealSamples": frozen,
            "fedReserve": fed["reserve"], "leanReserve": lean["reserve"],
            "fedNativeReserveBounds": fed_bounds, "leanNativeReserveBounds": lean_bounds,
            "reserveMethod": "observed-clock-exact-standalone" if mode == "standalone" else "supplied-zero/maximum-held-hunger-bounds",
            "initialMuscleDayBounds": birth, "nativeMuscleBounds": muscle_bounds,
            "sameLeanMuscleFatContributionDifference": delta,
            "storedMorphs": {"fedTorsoBellyChub": stored_fat[0], "leanTorsoBellyChub": stored_lean_fat[0], "Lean": stored_lean[0]},
            "morphEpsilon": epsilon, "nativeWaitGameDays": sum(after["daysPassed"] - before["daysPassed"] for before, after, _ in intervals),
            "observedCommittedElapsedGameDays": lean["day"] - fed["day"],
            "independentSceneDays": scene_days,
            "visibleMeshQualified": False, "originalRunCustodyRequired": True,
            "scope": "Numerical and keyed-storage consistency with an independently witnessed fresh-player food-only/quiet-idle series. "
                     "Survival history and initial last-active clocks are bounded supplied model inputs, not reconstructed observations. "
                     "Original journal/receipts, continuous pause/rest, source/body pins and matched rendered images remain separate."}


def passive_replay(call, mode, state, day, sample):
    samples = (sample,) if mode == "standalone" else ({**sample, "hunger": 1.}, {**sample, "hunger": 0.})
    return [call(op="advance", state=state, day=day, survival=value) for value in samples]


def reserve_bounds(reserve, predictions, label):
    values = sorted(row["nutrition"]["reserve"] for row in predictions)
    require(values[0] - EPSILON <= reserve <= values[-1] + EPSILON, label + ": reserve differs from native bounds")
    return [values[0], values[-1]]


def compare_reloads(capture, inspector, native, config, originals, world):
    require(capture.get("collection", {}).get("runId") == world["runId"] and
            set(capture.get("checkpoints", {})) == set(RELOAD_MORPHS),
            "Reload comparison requires both checkpoints from the original food reserve attempt")
    checkpoints = capture["checkpoints"]
    pairs = {tag: tuple(Path(checkpoints[tag][field]).resolve() for field in ("ess", "skse")) for tag in RELOAD_MORPHS}
    require(all(str(path) in originals for pair in pairs.values() for path in pair) and
            all(not first.samefile(second) for first, second in zip(*pairs.values(), strict=True)),
            "Food reload comparison requires two distinct ESS/SKSE pairs in the original input pins")
    common = {"schema": 1, "profile": "himbo", "config": config}

    def call(**request):
        return exchange(native, [{**common, **request}])[0]

    mode = capture["nutritionMode"]
    expected_source = 1 if mode == "standalone" else 2
    preceding_session = capture["leanPlayer"]["session"]
    preceding_incarnation = capture["leanPlayer"]["cached"]["incarnation"]
    first_wait_day = native_wait(capture["waits"][0], WAIT_IDS[0])[0]["daysPassed"]
    previous_runtime, previous_sequence = None, -1
    results = {}
    for index, ((tag, morphs), endpoint) in enumerate(zip(RELOAD_MORPHS.items(), ("fed", "lean"), strict=True), 1):
        checkpoint = checkpoints[tag]
        pair = pairs[tag]
        hashes = verify_pair(checkpoint["saveReceipt"], *pair)
        require(all(hashes[field + "Sha256"] == originals[str(path)] for field, path in zip(("ess", "skse"), pair, strict=True)),
                tag + ": owned save bytes differ from the collector input pins")
        transition = checkpoint["transition"]
        scene = checkpoint["restoredScene"]
        generation = verify_owned_load(transition, checkpoint["lifecycle"]["lifecycle"],
                                       checkpoint["saveReceipt"]["save"], tag=tag, label=tag)
        require(generation == world["worldGeneration"] + index and same(transition["beforeGame"], world["game"]) and
                same(transition["destinationCell"], checkpoint["saveReceipt"]["save"]["cell"]) and
                all(scene["cell"].get(field) == value for field, value in transition["destinationCell"].items()),
                tag + ": restored scene, process or world does not identify the original food attempt")
        stationary_scenes(capture["scenes"]["afterInventory" if endpoint == "fed" else "afterWait"], scene)

        raw = checkpoint["restoredPlayer"]
        pending = raw.get("cached", {}).get("pendingCommands")
        require(type(pending) is int and pending >= 0, tag + ": invalid restored pending count")
        restored = validate_checkpoint(raw, tag, paused=False, pending_commands=pending)
        require(raw["nutritionMode"] == restored.get("nutritionSource") == expected_source and
                restored["baseFormId"] == PLAYER["base"] and raw["session"] > preceding_session and
                restored["incarnation"] > preceding_incarnation and raw["admittedMeals"] == 0 and
                "lastAdmittedMeal" not in raw, tag + ": original nutrition mode and independent player reload are required")
        preceding_session, preceding_incarnation = raw["session"], restored["incarnation"]

        process = subprocess.run([str(inspector), str(pair[1]), "--player-replay"], capture_output=True, timeout=15)
        require(process.returncode == 0, tag + ": native inspector rejected the original SKSE co-save")
        decoded = json.loads(process.stdout)
        runtime = decoded.get("runtimeVersion")
        require(type(runtime) is int and runtime > 0 and (previous_runtime is None or runtime == previous_runtime),
                tag + ": the two owned SKSE co-saves require the same recorded runtime")
        previous_runtime = runtime
        before = capture[endpoint + "Player"]
        if mode == "standalone":
            saved, origin, origin_day, commands = saved_standalone(decoded)
            sample = STANDALONE_SAMPLE
        else:
            before_globals, restored_globals = official(before, tag + " before save"), official(raw, tag + " after load")
            require(all(before_globals["raw"][field] == restored_globals["raw"][field] for field in ("maximum", "stage1")),
                    tag + ": Bethesda Survival calibration changed on load")
            saved, origin, sample, commands = saved_survival(decoded, restored_globals["wellFedThreshold"], tag)
            origin_day = commands[-1]["day"] if commands else saved["day"]

        cached = before["cached"]
        require(saved["baseId"] == int(restored["baseFormId"], 16) and saved["nutritionDay"] == saved["day"] and
                type(saved["committedSequence"]) is int and saved["committedSequence"] > previous_sequence and
                cached["day"] <= saved["day"] <= min(scene["daysPassed"], restored["day"]) and
                origin_day <= scene["daysPassed"] and
                (endpoint == "lean" or origin_day <= first_wait_day),
                tag + ": saved or restored player is outside the checkpoint calendar or commit order")
        previous_sequence = saved["committedSequence"]
        require(all(region["condition"] <= observed + EPSILON for region, observed in zip(saved["regions"], cached["conditions"], strict=True)),
                tag + ": saved conditions increased after the stationary checkpoint")
        start = projection_state(call(op="initial", day=cached["day"])["state"], cached["conditions"], cached["reserve"])
        saved_bounds = reserve_bounds(saved["reserve"], passive_replay(call, mode, start, saved["day"], sample), tag + " saved")

        # The first probe can arrive before the worker has folded every saved
        # advance. After that prefix, start with the exact folded state.
        replay_origin = origin if origin_day <= restored["day"] else saved["playerReplay"]["state"]
        predictions = passive_replay(call, mode, replay_origin, restored["day"], sample)
        restored_bounds = reserve_bounds(restored["reserve"], predictions, tag + " restored")
        require(all(abs(observed - predictions[0]["regions"][region]["condition"]) <= EPSILON
                    for region, observed in zip(REGIONS, restored["conditions"], strict=True)),
                tag + ": restored muscle conditions differ from saved-state passive replay")

        projected = call(op="evaluate", survival=sample, state=projection_state(
            predictions[0]["state"], restored["conditions"], restored["reserve"]))["morphs"]
        storage_rows = checkpoint["restoredStorage"]
        require(set(storage_rows) == set(morphs), tag + ": missing independent restored keyed morphs")
        epsilon = config["settings"]["morphEpsilon"]
        reference_key = "fedMorph" if endpoint == "fed" else "leanMorph"
        _, original_anchor, weight = storage(capture[reference_key], FAT)
        anchor = None
        observed_morphs = {}
        for morph in morphs:
            observed, identity, restored_weight = storage(storage_rows[morph], morph)
            require(restored_weight == weight and not same(identity, original_anchor) and (anchor is None or same(anchor, identity))
                    and abs(observed - projected[morph]) <= epsilon + FLOAT_TOLERANCE,
                    tag + ": restored keyed morph crossed the player/weight or differs from the native projection")
            anchor = identity
            observed_morphs[morph] = observed
        results[tag] = {"worldGeneration": generation, "session": raw["session"], "savedDay": saved["day"],
                        "savedReserve": saved["reserve"], "savedReserveBounds": saved_bounds, "savedPassiveCommands": len(commands),
                        "restoredDay": restored["day"], "restoredReserve": restored["reserve"],
                        "restoredReserveBounds": restored_bounds, "restoredConditions": restored["conditions"],
                        "restoredKeyedMorphs": observed_morphs}
    return {"runtimeVersion": previous_runtime, "reserveMethod": "exact-standalone" if mode == "standalone" else "bounded-survival-history",
            "checkpoints": results}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for key in ("capture", "resources", "native", "output"):
        parser.add_argument("--" + key, type=Path, required=True)
    parser.add_argument("--inspector", type=Path, help="Compare both original owned co-saves with the first restored states")
    args = parser.parse_args()
    paths = [args.capture, args.native, args.resources / "settings.json", *sorted((args.resources / "profiles").glob("*.json"))]
    require(len(paths) > 3, "Missing body profiles")
    pins = {str(path.resolve()): digest(path) for path in paths}
    capture = read(args.capture)
    originals = {str(Path(path).resolve()): pin for path, pin in capture.get("collection", {}).get("inputs", {}).items()}
    for path, expected in originals.items():
        require(pins.setdefault(path, expected) == expected and digest(Path(path)) == expected,
                "A collected original differs from its food reserve input pin")
    if args.inspector:
        path = str(args.inspector.resolve())
        pin = digest(Path(path))
        require(pins.setdefault(path, pin) == pin, "The native co-save inspector input changed")
    require(str(args.output.resolve()) not in pins and not args.output.exists(), "Output must be a new file outside the pinned inputs")
    config = {"settings": read(paths[2]), "profiles": [read(path) for path in paths[3:]]}
    native = [str(args.native.resolve())]
    result = compare(capture, native, config)
    if args.inspector:
        result["reloadCoSaves"] = compare_reloads(capture, args.inspector.resolve(), native, config, originals, result["world"])
    require(all(digest(Path(path)) == pin for path, pin in pins.items()), "An input changed during native replay")
    args.output.parent.mkdir(parents=True, exist_ok=True)
    with args.output.open("x", encoding="utf-8") as stream:
        stream.write(json.dumps({**result, "originalRunInputsVerified": bool(originals),
                                 "coSaveReplayVerified": "reloadCoSaves" in result, "inputs": pins},
                                indent=2, allow_nan=False) + "\n")


if __name__ == "__main__": main()
