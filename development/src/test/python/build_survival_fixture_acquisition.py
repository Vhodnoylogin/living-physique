"""Prepare two SE Survival fixtures through observed hunger and owned save/load."""

import argparse
import json
from pathlib import Path
import re
import struct

from build_checkpoint_steps import PLAYER, equals
from build_food_reserve_series import inspect_player, platform
from build_swim_idle_steps import wait
from build_swim_series_steps import save, scene, step
from compare_live_meal import number, require
from live_modes.projection_oracle import f32


ROLES = ("well-fed", "hungry")
WAIT_NAME = "fixture-ordinary-wait"
NORMALIZED_MARGIN = .005


def save_tag(role):
    return "donor-" + role


def hunger_bound(role, values):
    maximum, threshold = values["maximum"], values["stage1"]
    direction = -1 if role == "well-fed" else 1
    normalized = f32(threshold / maximum)
    value = f32((normalized + direction * NORMALIZED_MARGIN) * maximum)
    bits, = struct.unpack("<I", struct.pack("<f", value))

    def accepts(candidate):
        raw, = struct.unpack("<f", struct.pack("<I", candidate))
        return direction * (f32(raw / maximum) - normalized) >= NORMALIZED_MARGIN

    # Match the rounded division and margin in the post-run verifier.
    while not accepts(bits):
        bits += direction
    while bits - direction >= 0 and accepts(bits - direction):
        bits -= direction
    return struct.unpack("<f", struct.pack("<I", bits))[0]


def readback(name, role, values):
    operator = "max" if role == "well-fed" else "min"
    result = inspect_player(name, "survival", 0, neutral=True)
    result["assert"].extend([
        {"path": "officialSurvivalGlobals.maximum", "equals": values["maximum"]},
        {"path": "officialSurvivalGlobals.stage1", "equals": values["stage1"]},
        {"path": "officialSurvivalGlobals.hunger", operator: hunger_bound(role, values)},
    ])
    return result


def save_steps(tag):
    return [save(tag + "-save", tag),
            platform(tag + "-owned-pair", "world.read", {"observation": "save.state", "saveTag": tag},
                     equals({"save.completed": True, "save.ownedByAttempt": True}) +
                     [("save.essSha256", "exists", True), ("save.skseSha256", "exists", True)])]


def role_steps(phase, role, values):
    name = f"{role}-{phase}"
    return [scene(name + "-scene-before"), readback(name + "-player", role, values), scene(name + "-scene-after")]


def build(cell, fixture, calibration, hours):
    require(type(cell) is str and re.fullmatch(r"[A-Za-z0-9_]+", cell) and cell != "VRPlayroom01",
            "Declare the safe enabled Survival donor cell")
    require(type(fixture) is dict and set(fixture) == {"saveStem", "essSha256", "skseSha256"}
            and all(type(value) is str for value in fixture.values()) and re.fullmatch(r"[A-Za-z0-9_-]+", fixture["saveStem"])
            and all(re.fullmatch(r"[0-9a-f]{64}", fixture[key]) for key in ("essSha256", "skseSha256")),
            "Pin the exact original well-fed donor pair")
    require(type(calibration) is dict and set(calibration) == {"maximum", "stage1"} and
            number(calibration["maximum"], 1e-8, 3.4028234663852886e38) and
            number(calibration["stage1"], 0, calibration["maximum"]) and
            all(f32(value) == value for value in calibration.values()) and
            NORMALIZED_MARGIN <= f32(calibration["stage1"] / calibration["maximum"]) <= 1. - NORMALIZED_MARGIN,
            "Declare a usable observed Bethesda Survival calibration")
    require(type(hours) is int and 1 <= hours <= 100_000, "Declare valid native game-time hours")
    steps = [step("male-himbo-donor", "platform", {"operation": "world.read", "request": {
        "quantity": "actor-base-weight", "actor": PLAYER}},
        equals({"actor.reference": PLAYER["reference"], "actor.base": PLAYER["base"], "actor.sex": "male",
                "actor.loaded3D": True}))]
    for role in ROLES:
        if role == "hungry":
            steps.append(wait(WAIT_NAME, hours))
        steps.extend([*role_steps("before-save", role, calibration), *save_steps(save_tag(role)),
                      *role_steps("after-save", role, calibration)])
    for role in ROLES:
        tag = save_tag(role)
        steps.extend([platform(tag + "-load", "input.perform", {
            "action": "load_game", "saveTag": tag, "scope": "owned-disposable-profile"}, equals({
                "lifecycle.worldReady": True, "lifecycle.pidChanged": False,
                "lifecycle.generationChanged": True, "lifecycle.oldReferenceTagsInvalidated": True}), timeout=45),
            platform(tag + "-loaded-lifecycle", "world.read", {"observation": "lifecycle.state", "afterSaveTag": tag},
                     equals({"lifecycle.worldReady": True, "lifecycle.pidChanged": False,
                             "lifecycle.generationChanged": True, "lifecycle.oldReferenceTagsInvalidated": True})),
            *role_steps("restored", role, calibration)])
    return {"schemaVersion": 1, "name": "LP naturally enabled Survival fixture pairs and same-process reloads",
            "cell": cell, "fixture": dict(fixture), "survivalCalibration": dict(calibration), "waitHours": hours,
            "steps": steps}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--donor", type=Path, required=True, help="JSON with cell, fixture, survivalCalibration and waitHours")
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    descriptor = json.loads(args.donor.read_bytes())
    scenario = build(descriptor["cell"], descriptor["fixture"], descriptor["survivalCalibration"], descriptor["waitHours"])
    with args.output.open("x", encoding="utf-8") as output:
        output.write(json.dumps(scenario, indent=2, allow_nan=False) + "\n")


if __name__ == "__main__":
    main()
