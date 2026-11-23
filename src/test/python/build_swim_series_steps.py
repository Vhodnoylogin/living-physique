"""Build the stock HIMBO swim-series subject around an explicitly pinned saved fixture."""

import argparse
import json
import math
from pathlib import Path
import re

from build_checkpoint_steps import PLAYER, equals
from collect_swim_attempt import PLAYER_ARGS
from collect_swim_movement import EXTENSION, VERSION
from compare_live_meal import require
from swim_morph_storage import EXERCISE_FAT_MORPH, WITNESSES, storage_request


MINIMUM_ADMITTED_SECONDS = 108
EXTENDED_MINIMUM_ADMITTED_SECONDS = 300
EXTENDED_MINIMUM_MORPH = .02


def step(name, tool, args, checks, *, timeout=15, poll=False):
    result = {"name": name, "tool": tool, "args": args, "timeout": timeout,
              "assert": [{"path": path, operator: value} for path, operator, value in checks]}
    if poll:
        result["poll"] = True
    return result


def outer(name):
    return step(name, "test-extension", {"extension": EXTENSION, "version": VERSION, "operation": "player", "request": {}},
                equals({"result.protocol": "player-locomotion/1", "result.edition": "se", "result.runtimeVersion": "1.7.104.0",
                        "result.player.formId": PLAYER["reference"], "result.player.baseFormId": PLAYER["base"],
                        "result.player.loaded3D": True, "result.locomotion.swimming": True, "result.locomotion.moving": False,
                        "result.ui.paused": False, "result.ui.blockingMenu": False, "result.ui.freezeTime": False}))


def player(name, neutral, mode="standalone", *, positive_reserve=False):
    survival = mode == "survival"
    nutrition_mode = 2 if survival else 1
    checks = equals({"available": True, "ready": True, "hasState": True, "admissionActive": True,
                    "inventoryOpen": False, "worldPaused": False, "nutritionMode": nutrition_mode, "admittedMeals": 0,
                    "pendingReceipts": 0, "cached.baseFormId": PLAYER["base"], "cached.pendingCommands": 0,
                    "cached.nutritionSource": nutrition_mode})
    if survival:
        checks += equals({"officialSurvivalGlobals.providerLoaded": True, "officialSurvivalGlobals.enabled": 1})
        checks += [(f"officialSurvivalGlobals.{key}", "type", "number") for key in ("hunger", "maximum", "stage1")]
    checks += [("cached.conditions", "equals", [0.] * 6)] if neutral else [("cached.conditions", "type", "number[]")]
    if positive_reserve:
        checks += [("cached.reserve", "min", math.nextafter(0., 1.)), ("cached.reserve", "max", math.nextafter(1., 0.))]
    return step(name, "inspect", {**PLAYER_ARGS, "kind": "living_physique_actor_v1", "readSurvivalGlobals": survival}, checks, poll=True)


def scene(name):
    return step(name, "platform", {"operation": "state.read"}, equals({"world.ready": True}))


def save(name, tag):
    return step(name, "platform", {"operation": "input.perform", "request": {
        "action": "save_game", "saveTag": tag, "scope": "owned-disposable-profile"}},
        equals({"save.completed": True, "save.ownedByAttempt": True}), timeout=30)


def hold(index, duration):
    name = f"lp-swim-{index}"
    direction = "forward" if index % 2 else "back"
    request = {"domain": "se-gameplay", "action": "move-hold", "actionId": name, "direction": direction,
               "durationSeconds": duration, "locomotion": "swimming", "minimumTravelGameUnits": 20}
    checks = equals({"status": "completed", "keyboardNeutral": True, "upReceipt.released": True})
    return step(name, "platform", {"operation": "input.perform", "request": request},
                checks + [("movement.qualifiedSampleCount", "min", 3)], timeout=duration + 18)


def storage(label, morph, minimum, *, poll=True):
    checks = equals({"actor.reference": PLAYER["reference"], "actor.base": PLAYER["base"], "actor.loaded3D": True})
    return step(label, "platform", storage_request(morph), checks + [("morph.value", "min", minimum)], timeout=30, poll=poll)


def build(cell, fixture, mode="standalone", *, extended=False, exercise_fat=False):
    require(type(cell) is str and re.fullmatch(r"[A-Za-z0-9_]+", cell) and cell != "VRPlayroom01",
            "Declare a suitable named world cell for the pinned swimming fixture")
    require(type(fixture) is dict and set(fixture) == {"saveStem", "essSha256", "skseSha256"} and
            type(fixture["saveStem"]) is str and bool(fixture["saveStem"]) and
            all(type(fixture[key]) is str and re.fullmatch(r"[0-9a-f]{64}", fixture[key]) for key in ("essSha256", "skseSha256")),
            "Declare an exact owned ESS/SKSE source pair")
    require(mode in ("standalone", "survival"), "Choose standalone or Bethesda Survival nutrition")
    extended = extended or exercise_fat
    count, duration = (8, 40) if extended else (4, 30)
    minimum_morph = EXTENDED_MINIMUM_MORPH if extended else .002 - 1e-8
    before_fat = [storage("beforeFat", EXERCISE_FAT_MORPH, .002 - 1e-8)] if exercise_fat else []
    after_fat = [storage("afterFat", EXERCISE_FAT_MORPH, 0, poll=False)] if exercise_fat else []
    steps = [outer("outerBefore"), scene("sceneBefore"), player("beforePlayer", True, mode, positive_reserve=exercise_fat),
             *before_fat, save("beforeSave", "lp-swim-before"),
             scene("sceneSwimStart"),
             *(hold(i, duration) for i in range(1, count + 1)),
             scene("sceneSwimEnd"), save("afterSave", "lp-swim-after"), *after_fat,
             player("afterPlayer", False, mode, positive_reserve=exercise_fat),
             scene("sceneAfter"), outer("outerAfter")]
    # Keep these checks after the no-other-actions interval. Ordinary publication
    # can happen while polling them; no owned reload forces the morph update.
    for name in WITNESSES:
        steps.append(storage("applied-" + name, name, minimum_morph))
    scenario = {"schemaVersion": 1, "name": "LP stock HIMBO swimming over four fenced segments", "cell": cell,
                "fixture": dict(fixture), "steps": steps}
    if mode == "survival":
        scenario["nutritionMode"] = mode
    if extended:
        scenario["name"] = "LP stock HIMBO swimming over eight fenced segments"
        scenario["minimumRequiredAdmittedSeconds"] = EXTENDED_MINIMUM_ADMITTED_SECONDS
    if exercise_fat:
        scenario["name"] = "LP stock HIMBO exercise expenditure and keyed belly morph"
        scenario["exerciseFatWitness"] = EXERCISE_FAT_MORPH
    return scenario


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--fixture", type=Path, required=True, help="JSON with cell and exact fixture pair; no route is inferred")
    parser.add_argument("--nutrition", choices=("standalone", "survival"), default="standalone")
    parser.add_argument("--extended", action="store_true",
                        help="Use eight 40-second holds and require 300 admitted seconds for stronger growth")
    parser.add_argument("--exercise-fat", action="store_true",
                        help="Use the extended swim with original pre/post fat morph reads and positive reserve")
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    descriptor = json.loads(args.fixture.read_bytes())
    scenario = build(descriptor["cell"], descriptor["fixture"], args.nutrition,
                     extended=args.extended, exercise_fat=args.exercise_fat)
    with args.output.open("x", encoding="utf-8") as output:
        output.write(json.dumps(scenario, indent=2, allow_nan=False) + "\n")


if __name__ == "__main__":
    main()
