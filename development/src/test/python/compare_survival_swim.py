"""Bound native Survival swim expenditure without inventing a hunger history."""

import math

from build_checkpoint_steps import PLAYER
from compare_live_meal import number, require, validate_checkpoint
from compare_survival_capture import official
from compare_survival_meal_replay import saved_player
from live_modes.projection_oracle import REGIONS, projection_state
from stock_pacing import exchange


TOLERANCE = 1e-6


def checkpoint(raw, label):
    pending = raw.get("cached", {}).get("pendingCommands")
    require(type(pending) is int and pending >= 0, f"{label}: invalid pending command count")
    values = validate_checkpoint(raw, label, paused=False, pending_commands=pending)
    require(raw["admittedMeals"] == 0 and "lastAdmittedMeal" not in raw and raw["nutritionMode"] == 2 and
            values.get("nutritionSource") == 2 and values["baseFormId"] == PLAYER["base"] and
            type(values.get("revision")) is int and values["revision"] >= 0,
            f"{label}: expected a settled Survival player without meals")
    return values


def saves(capture, before_file, after_file):
    before, after = (official(capture[key]["player"], key + " swim") for key in ("before", "after"))
    require(all(before["raw"][key] == after["raw"][key] for key in ("stage1", "maximum")),
            "Official Survival calibration changed across the swim")
    threshold = before["wellFedThreshold"]
    start, origin, _, before_pending = saved_player(before_file, threshold, "before swim save")
    end, _, _, after_pending = saved_player(after_file, threshold, "after swim save")
    require(start["baseId"] == end["baseId"] == int(PLAYER["base"], 16),
            "Survival swim co-saves do not identify the observed player base")
    start_day = before_pending[-1]["day"] if before_pending else start["day"]
    end_day = after_pending[-1]["day"] if after_pending else end["day"]
    return start, origin, start_day, before_pending, end, end_day, after_pending, (before, after)


def sample(hunger, threshold):
    return {"available": True, "enabled": True, "modeKnown": True, "hunger": hunger, "wellFedThreshold": threshold}


def reserve_bounds(results):
    return sorted(item["nutrition"]["reserve"] for item in results)


def within_reserve(value, limits, label):
    require(number(value, limits[0] - TOLERANCE, limits[1] + TOLERANCE),
            f"{label} reserve is outside the native Survival bounds")


def replay(native, common, first, origin, start_day, seconds, active, end, last, official_samples, *, positive_reserve,
           require_distinguished=True):
    """Compute full/zero deprivation branches and outward bounds, including clamping."""
    before, after = official_samples
    threshold = before["wellFedThreshold"]
    endpoints = tuple(sample(hunger, threshold) for hunger in (1., 0.))
    initial, native_origin = exchange(native, [{**common, "op": "initial", "day": first["day"]},
                                              {**common, "op": "evaluate", "state": origin, "survival": endpoints[0]}])
    baseline = projection_state(initial["state"], first["conditions"], first["reserve"])

    def advance(state, day, hunger):
        return {**common, "op": "advance", "state": state, "day": day, "survival": hunger}

    before_save = exchange(native, [advance(baseline, start_day, hunger) for hunger in endpoints])
    within_reserve(native_origin["nutrition"]["reserve"], reserve_bounds(before_save), "Before-save")
    workout = exchange(native, [{**common, "op": "activity", "activity": "swim", "state": origin,
                                  "units": seconds, "day": active, "survival": hunger} for hunger in endpoints])
    after_workout = []
    passive = []
    for day in (end["day"], last["day"]):
        after_workout.append(exchange(native, [advance(seed["state"], day, hunger)
                                               for seed, hunger in zip(workout, endpoints, strict=True)]))
        passive.append(exchange(native, [advance(origin, day, hunger) for hunger in endpoints]))

    def observation(observed, with_workout, without_workout, label):
        predicted = with_workout[0]
        require(observed["day"] == predicted["day"] and observed["nutritionDay"] == predicted["nutrition"]["day"] and
                all(abs(value - predicted["regions"][region]["condition"]) <= TOLERANCE
                    for region, value in zip(REGIONS, observed["conditions"], strict=True)),
                f"{label}: observed Survival clock or muscle conditions differ from the native swim")
        trained, quiet = reserve_bounds(with_workout), reserve_bounds(without_workout)
        # With intermittent source failure the applied exercise cost could be
        # smaller. The passive-only upper bound remains valid in that case.
        within_reserve(observed["reserve"], [trained[0], quiet[1]], label)
        measured = [max(0., bound - observed["reserve"]) for bound in quiet]
        return {"observedReserve": observed["reserve"], "passiveOnlyReserveBounds": quiet,
                "activeSourceWorkoutReserveBounds": trained, "observedCostBounds": measured,
                "consistentWithFullyActiveExercise": trained[0] - TOLERANCE <= observed["reserve"] <= trained[1] + TOLERANCE,
                "expenditureDistinguishedFromPassive": observed["reserve"] < quiet[0] - TOLERANCE}

    snapshots = [observation(observed, worked, quiet, label) for observed, worked, quiet, label in
                 zip((end, last), after_workout, passive, ("After-save", "After-cache"), strict=True)]
    # Use the observed reserve for the shape while retaining the native
    # athletic state, then independently evaluate passive counterfactuals.
    projected = []
    for observed, trained in zip((end, last), after_workout, strict=True):
        projected.append(exchange(native, [{**common, "op": "evaluate", "survival": sample(after["hunger"], threshold),
            "state": projection_state(trained[0]["state"], observed["conditions"], observed["reserve"])}])[0])
    nutrition = common["config"]["settings"]["nutrition"]
    cost = workout[0]["effects"]["nutrition"]["energyPortions"] / (nutrition["basalPerDay"] * nutrition["reserveDays"])
    report = {"officialSurvivalGlobals": {"before": before, "after": after}, "nativeFullyActiveExerciseCost": cost,
              "afterSave": snapshots[0], "afterCache": snapshots[1],
              "scope": "Uses extreme passive hunger histories and conditional fully active exercise bounds. "
                       "Official endpoint observations do not establish continuous source availability or measured fat geometry."}
    if positive_reserve:
        ranges = [first["reserve"], native_origin["nutrition"]["reserve"], end["reserve"], last["reserve"],
                  *(value for item in snapshots for value in item["passiveOnlyReserveBounds"])]
        require(all(number(value, math.nextafter(0., math.inf), math.nextafter(1., 0.)) for value in ranges),
                "Positive Survival reserve requires every checkpoint and passive bound to remain unsaturated")
        if require_distinguished:
            require(all(item["expenditureDistinguishedFromPassive"] and item["consistentWithFullyActiveExercise"] for item in snapshots),
                    "Positive Survival reserve did not distinguish the fully active exercise from passive hunger")
        seeds = snapshots[0]["passiveOnlyReserveBounds"]
        quiet = exchange(native, [{**common, "op": "evaluate", "survival": endpoints[1], "state":
                                   projection_state(projected[0]["state"], end["conditions"], value)} for value in seeds])
        report["positiveReserveProjection"] = {
            name: {"observedReserveProjection": value, "passiveOnlyProjectionBounds": limits}
            for name, value in projected[0]["morphs"].items()
            if (limits := sorted(row["morphs"][name] for row in quiet)) != [value, value]}
    return native_origin, *projected, report
