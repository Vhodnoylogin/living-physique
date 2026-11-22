"""Compare stationary, frozen-calendar Inventory samples with native LP rules."""

import argparse
from hashlib import sha256
import json
import math
from pathlib import Path
import re

from live_modes.projection_oracle import REGIONS, projection_state
from stock_pacing import exchange


def require(condition, description):
    if not condition:
        raise ValueError(description)


def number(value, minimum, maximum):
    return type(value) in (float, int) and minimum <= value <= maximum


def validate_checkpoint(value, label, paused, *, inventory_open=None, pending_commands=0):
    require(isinstance(value, dict) and value.get("contract") == "living_physique.actor_readback" and
            type(value.get("schemaVersion")) is int and value["schemaVersion"] == 1 and
            value.get("actorFormId") == "0x00000014", f"{label}: unavailable exact player readback")
    require(all(value.get(flag) is True for flag in ("available", "ready", "hasState", "admissionActive")),
            f"{label}: committed LP player state unavailable")
    expected_inventory = paused if inventory_open is None else inventory_open
    require(value.get("inventoryOpen") is expected_inventory and value.get("worldPaused") is paused,
            f"{label}: expected consistent Inventory and world pause state")
    cached = value.get("cached", {})
    require(isinstance(cached, dict), f"{label}: missing cached physiology")
    for field in ("session", "admittedMeals"):
        require(type(value.get(field)) is int and value[field] >= 0, f"{label}: invalid {field}")
    require(type(cached.get("incarnation")) is int and cached["incarnation"] > 0,
            f"{label}: missing actor incarnation")
    require(isinstance(cached.get("baseFormId"), str) and
            re.fullmatch(r"0x[0-9A-F]{8}", cached["baseFormId"]) and cached["baseFormId"] != "0x00000000",
            f"{label}: invalid actor base")
    require(type(value.get("pendingReceipts")) is int and value["pendingReceipts"] == 0 and
            type(cached.get("pendingCommands")) is int and cached["pendingCommands"] == pending_commands,
            f"{label}: unexpected pending work")
    require(type(value.get("nutritionMode")) is int and value["nutritionMode"] in {1, 2},
            f"{label}: scenario requires standalone or Survival mode")
    conditions = cached.get("conditions")
    require(isinstance(conditions, list) and len(conditions) == len(REGIONS) and
            all(number(n, -1, 1) for n in conditions) and number(cached.get("reserve"), -1, 1),
            f"{label}: invalid committed physiology")
    require(number(cached.get("day"), 0, math.nextafter(float(2**63), 0.0)) and
            cached.get("nutritionDay") == cached["day"] and
            type(cached.get("nutritionDay")) in (int, float), f"{label}: nutrition and regional clock disagree")
    return cached


def validate_pair(before, after, item, food, band=None):
    """Validate the actor/witness before comparing numerical outcomes."""
    require(isinstance(item, str) and re.fullmatch(r"0x[0-9A-F]{8}", item) and item != "0x00000000",
            "Expected a canonical nonzero item FormID")
    start = validate_checkpoint(before, "before", paused=True)
    end = validate_checkpoint(after, "after", paused=True)
    require(before["session"] == after["session"] and before["nutritionMode"] == after["nutritionMode"] and
            all(start[key] == end[key] for key in ("incarnation", "baseFormId", "day", "conditions")),
            "Actor identity, mode, calendar or muscle condition changed during the meal test")
    require(after["admittedMeals"] - before["admittedMeals"] == int(food),
            "Expected exactly one admitted food receipt, or zero for the nonfood control")
    if not food:
        require(band is None, "Survival band applies to the food observation")
        return None

    meal = after.get("lastAdmittedMeal", {})
    require(isinstance(meal, dict) and meal.get("foodFormId") == item and
            type(meal.get("day")) in (float, int) and meal["day"] == start["day"],
            "The admitted food does not match the selected form and frozen day")
    sample = meal.get("survival", {})
    require(isinstance(sample, dict) and all(type(sample.get(flag)) is bool for flag in ("available", "enabled", "modeKnown")) and
            number(sample.get("hunger"), 0, 1) and number(sample.get("wellFedThreshold"), 0, math.nextafter(1., 0.)),
            "No valid frozen Survival sample was retained")
    if before["nutritionMode"] == 2:
        require(all(sample[flag] for flag in ("available", "enabled", "modeKnown")), "Survival was not verified at preparation")
        expected_band = "well-fed" if sample["hunger"] < sample["wellFedThreshold"] else "hungry"
        require(band == expected_band, "The actual frozen sample falls outside the declared Survival band")
    else:
        require(band is None, "Survival band applies only in Survival mode")
    return sample


def compare(before, after, item, food, band, native, config, profile):
    sample = validate_pair(before, after, item, food, band)
    before_state = before["cached"]
    base = {"schema": 1, "config": config, "profile": profile}
    describe, initial = exchange(native, [{**base, "op": "describe"}, {**base, "op": "initial", "day": before_state["day"]}])
    require(describe["nutrition"]["mode"] == ("standalone" if before["nutritionMode"] == 1 else "survival"),
            "The pinned settings do not match the observed mode")
    state = projection_state(initial["state"], before_state["conditions"], before_state["reserve"])
    request = {**base, "op": "evaluate", "state": state}
    if food:
        request.update(op="feed", day=before_state["day"], portions=describe["nutrition"]["foodPortion"], survival=sample)
    expected = exchange(native, [request])[0]
    expected_reserve = expected["nutrition"]["reserve"]
    require(abs(expected_reserve - after["cached"]["reserve"]) <= 1e-6, "Game reserve differs from the native replay")
    if food and band != "hungry":
        require(expected_reserve - before_state["reserve"] > 1e-6, "Baseline saturation left no measurable credit")
    return {"pass": True, "nativeRequest": request, "expected": expected,
            "observedReserve": after["cached"]["reserve"],
            "scope": "LP cached-state match. Requires independent real input/count, continuous pause and applied morph evidence."}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("before", "after", "native", "resources", "output"):
        parser.add_argument(f"--{name}", type=Path, required=True)
    parser.add_argument("--item", required=True, help="Expected consumed base FormID")
    parser.add_argument("--kind", choices=("food", "nonfood"), required=True)
    parser.add_argument("--survival-band", choices=("hungry", "well-fed"))
    parser.add_argument("--profile", required=True)
    args = parser.parse_args()
    settings = args.resources / "settings.json"
    profiles = sorted((args.resources / "profiles").glob("*.json"))
    config = {"settings": json.loads(settings.read_bytes()), "profiles": [json.loads(path.read_bytes()) for path in profiles]}
    result = compare(json.loads(args.before.read_bytes()), json.loads(args.after.read_bytes()), args.item,
                     args.kind == "food", args.survival_band, [str(args.native.resolve())], config, args.profile)
    result["inputs"] = {str(path.resolve()): sha256(path.read_bytes()).hexdigest()
                        for path in (args.before, args.after, args.native, settings, *profiles)}
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(result, indent=2, allow_nan=False) + "\n", encoding="utf-8")


if __name__ == "__main__":
    main()
