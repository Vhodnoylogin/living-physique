"""Build the stock HIMBO dry-motion and three-day idle SE scenario."""

import argparse
from copy import deepcopy
import json
from pathlib import Path

from build_checkpoint_steps import PLAYER, equals
from build_swim_idle_steps import dry, wait
from build_swim_series_steps import player, save, scene, step
from dry_motion_archive_evidence import CORRIDOR_X, CORRIDOR_Y
from live_modes.projection_oracle import REGIONS


CELL = "QASmoke"
HOLD_IDS = ("lp-dry-motion-forward", "lp-dry-motion-back")
WAIT_IDS = tuple(f"lp-dry-idle-day-{index}" for index in range(1, 4))
SAVE_TAG = "dry-trained-before-idle"
MORPHS = {"idle-thigh-morph": "LegsThigh", "idle-calf-morph": "LegsCalfSize"}
IDLE_LEGS_MAXIMUM = -.05
IDLE_MORPH_MAXIMUM = -.004
LEGS = REGIONS.index("legs")
# Leave 460 game units for the return, more than the archived 2 s estimate.
RETURN_START_X = -2460


def hold(action_id, direction):
    request = {"domain": "se-gameplay", "action": "move-hold", "actionId": action_id,
               "direction": direction, "durationSeconds": 2, "locomotion": "not-swimming",
               "minimumTravelGameUnits": 20, "minimumSampledMovementSeconds": .5}
    checks = equals({"status": "completed", "keyboardNeutral": True, "upReceipt.released": True,
                     "settled.0.moving": False, "settled.1.moving": False})
    checks += [("movement.distanceGameUnits", "min", 20), ("movement.qualifiedSampleCount", "min", 3),
               ("sampledMovement.sampledMovementNs", "min", 500_000_000)]
    for index in range(2):
        position = f"settled.{index}.position"
        checks += [(position + ".0", "min", RETURN_START_X if direction == "forward" else CORRIDOR_X[0]),
                   (position + ".0", "max", CORRIDOR_X[1]), (position + ".1", "min", CORRIDOR_Y[0]),
                   (position + ".1", "max", CORRIDOR_Y[1])]
    return step(action_id, "platform", {"operation": "input.perform", "request": request}, checks, timeout=32)


def physiology(name, *, neutral=False, legs=None):
    witness = player(name, neutral)
    witness["assert"].extend({"path": field, operator: value} for field, operator, value in
                             equals({"actorFormId": PLAYER["reference"]}))
    for field in ("session", "cached.incarnation", "cached.revision"):
        witness["assert"].append({"path": field, "min": 1})
    if legs is not None:
        operator, threshold = legs
        witness["assert"].append({"path": f"cached.conditions.{LEGS}", operator: threshold})
    return witness


def storage(name, morph):
    checks = equals({"actor.reference": PLAYER["reference"], "actor.base": PLAYER["base"], "actor.loaded3D": True})
    return step(name, "platform", {"operation": "world.read", "request": {
        "quantity": "body-morph-storage", "actor": deepcopy(PLAYER), "morph": morph, "key": "LivingPhysique.Morphs"}},
        checks + [("morph.value", "max", IDLE_MORPH_MAXIMUM)], timeout=30, poll=True)


def build():
    steps = [
        scene("baseline-scene"), dry("baseline-dry"),
        step("male-himbo-fixture", "platform", {"operation": "world.read", "request": {
            "quantity": "actor-base-weight", "actor": deepcopy(PLAYER)}},
            equals({"actor.reference": PLAYER["reference"], "actor.base": PLAYER["base"],
                    "actor.loaded3D": True, "actor.sex": "male"})),
        physiology("baseline-player", neutral=True),
        *(hold(action_id, direction) for action_id, direction in zip(HOLD_IDS, ("forward", "back"), strict=True)),
        scene("trained-scene"), dry("trained-dry"),
        physiology("trained-player", legs=("min", .00001)),
        save(SAVE_TAG + "-save", SAVE_TAG),
        step(SAVE_TAG + "-owned-pair", "platform", {"operation": "world.read", "request": {
            "observation": "save.state", "saveTag": SAVE_TAG}},
            equals({"save.completed": True, "save.ownedByAttempt": True}) +
            [("save.essSha256", "exists", True), ("save.skseSha256", "exists", True)]),
        scene("pre-idle-scene"),
    ]
    for index, action_id in enumerate(WAIT_IDS, 1):
        name = f"idle-day-{index}"
        cutoff = ("max", IDLE_LEGS_MAXIMUM) if index == len(WAIT_IDS) else None
        steps.extend([scene(name + "-before-scene"), dry(name + "-before-dry"), wait(action_id),
                      scene(name + "-after-scene"), dry(name + "-after-dry"),
                      physiology(name + "-player", legs=cutoff)])
    steps.extend([*(storage(name, morph) for name, morph in MORPHS.items()),
                  physiology("idle-after-morph-player", legs=("max", IDLE_LEGS_MAXIMUM)),
                  scene("final-idle-scene"), dry("final-idle-dry")])
    return {"schemaVersion": 1, "name": "LP stock HIMBO dry ground motion followed by three idle days",
            "cell": CELL, "startMode": "new-game", "steps": steps}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    with args.output.open("x", encoding="utf-8") as output:
        output.write(json.dumps(build(), indent=2, allow_nan=False) + "\n")


if __name__ == "__main__":
    main()
