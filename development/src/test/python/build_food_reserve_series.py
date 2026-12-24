"""Declare a stock HIMBO Inventory surplus, ordinary deprivation and reload case."""

import argparse
import json
from pathlib import Path
import re

from build_checkpoint_steps import APPLE, MORPH, PLAYER, equals, validate_category_flag
from build_player_activity_steps import NATIVE_WAIT_HOURS, NATIVE_WAIT_TOLERANCE_HOURS
from build_swim_idle_steps import wait
from build_swim_series_steps import save, scene, step
from compare_live_meal import number, require
from swim_morph_storage import storage_request


MEALS = 8
IDLE_DAYS = 7
APPLE_FORM = {"plugin": "Skyrim.esm", "localId": "064B2E"}
LEAN_MORPH = "Lean"
FED_MIN, FED_MAX, LEAN_MAX = .16, .20, -.10


def platform(name, operation, request, checks, *, timeout=15, poll=False):
    result = step(name, "platform", {"operation": operation, "request": request}, checks, timeout=timeout, poll=poll)
    if not checks:
        result["observe"] = True
    return result


def inspect_player(name, mode, meals, *, paused=False, settled=True, bounds=None, neutral=False, minimum_day=None):
    survival = mode == "survival"
    source = 2 if survival else 1
    checks = equals({"contract": "living_physique.actor_readback", "schemaVersion": 1, "available": True,
                    "ready": True, "hasState": True, "admissionActive": True, "actorFormId": PLAYER["reference"],
                    "inventoryOpen": paused, "worldPaused": paused, "nutritionMode": source,
                    "admittedMeals": meals, "pendingReceipts": 0, "cached.nutritionSource": source,
                    "cached.baseFormId": PLAYER["base"]})
    checks += ([("cached.pendingCommands", "equals", 0)] if settled else
               [("cached.pendingCommands", "type", "integer")])
    for field in ("cached.day", "cached.nutritionDay", "cached.reserve"):
        checks.append((field, "type", "number"))
    if neutral:
        checks.append(("cached.conditions", "equals", [0.] * 6))
    if bounds is not None:
        checks += [("cached.reserve", op, value) for op, value in zip(("min", "max"), bounds, strict=True)]
    if minimum_day is not None:
        checks.append(("cached.day", "min", minimum_day))
    if meals:
        checks += equals({"lastAdmittedMeal.foodFormId": APPLE})
    if survival:
        checks += equals({"officialSurvivalGlobals.providerLoaded": True, "officialSurvivalGlobals.enabled": 1})
        checks += [(f"officialSurvivalGlobals.{key}", "type", "number") for key in ("hunger", "maximum", "stage1")]
        if meals:
            checks += equals({f"lastAdmittedMeal.survival.{key}": True for key in ("available", "enabled", "modeKnown")})
    return step(name, "inspect", {"kind": "living_physique_actor_v1", "actorFormId": PLAYER["reference"],
                                   "readSurvivalGlobals": survival}, checks, poll=True)


def inventory(name, opened):
    action = "inventory-open" if opened else "inventory-close"
    checks = equals({"gameplay.completed": True, "inventory.open": opened, "inventory.paused": opened})
    return platform(name, "input.perform", {"domain": "se-gameplay", "action": action, "nativeUi": True,
                                           "actionId": "lp-food-" + action}, checks)


def consume(ordinal, mode, skyui_flag):
    request = {"domain": "se-gameplay", "itemFormId": APPLE}
    navigation = platform(f"select-apple-{ordinal}", "input.perform",
        {**request, "action": "inventory-navigate-skyui", "actionId": f"lp-food-select-{ordinal}",
         "categoryFlag": skyui_flag, "maxInputs": 16}, equals({"gameplay.completed": True}), timeout=35)
    activation = platform(f"consume-apple-{ordinal}", "input.perform",
        {**request, "action": "inventory-consume-selected", "actionId": f"lp-food-consume-{ordinal}", "skyUi": True},
        equals({"gameplay.completed": True, "inventory.consumed": True, "inventory.itemFormId": APPLE,
                "inventory.beforeCount": MEALS - ordinal + 1, "inventory.afterCount": MEALS - ordinal,
                "inventory.open": True, "inventory.paused": True}), timeout=12)
    return navigation, activation, inspect_player(f"committed-apple-{ordinal}", mode, ordinal, paused=True, neutral=True)


def storage(name, morph, operator, value):
    request = storage_request(morph)
    checks = equals({"actor.reference": PLAYER["reference"], "actor.base": PLAYER["base"], "actor.loaded3D": True,
                     "actor.sex": "male"})
    return step(name, "platform", request, checks + [("morph.value", operator, value)], timeout=30, poll=True)


def reload_checkpoint(tag, mode, bounds, witnesses):
    return [
        platform(tag + "-load", "input.perform", {"action": "load_game", "saveTag": tag,
                                                  "scope": "owned-disposable-profile"}, [], timeout=35),
        platform(tag + "-lifecycle", "world.read", {"observation": "lifecycle.state", "afterSaveTag": tag},
                 equals({"lifecycle.worldReady": True, "lifecycle.pidChanged": False,
                         "lifecycle.generationChanged": True, "lifecycle.oldReferenceTagsInvalidated": True})),
        scene(tag + "-scene"),
        inspect_player(tag + "-restored-player", mode, 0, settled=False, bounds=bounds),
        *(storage(tag + "-restored-" + morph, morph, operator, value) for morph, operator, value in witnesses),
    ]


def build(cell, fixture, mode, skyui_flag, *, fixture_day=None):
    require(isinstance(cell, str) and re.fullmatch(r"[A-Za-z0-9_]+", cell) and cell != "VRPlayroom01",
            "Declare the owned dry fixture's named gameplay cell")
    require(isinstance(fixture, dict) and set(fixture) == {"saveStem", "essSha256", "skseSha256"} and
            isinstance(fixture["saveStem"], str) and re.fullmatch(r"[A-Za-z0-9_-]+", fixture["saveStem"]) and
            all(isinstance(fixture[key], str) and re.fullmatch(r"[0-9a-f]{64}", fixture[key])
                for key in ("essSha256", "skseSha256")), "Pin an exact, naturally prepared ESS/SKSE pair")
    require(mode in ("standalone", "survival"), "Select standalone or Bethesda Survival nutrition")
    validate_category_flag(skyui_flag)
    fed_bounds, lean_bounds = (FED_MIN, FED_MAX), (-1., LEAN_MAX)
    if fixture_day is not None:
        require(number(fixture_day, 0, 1e6), "Expected the initial fixture's observed gameplay day")
        minimum_day = fixture_day + IDLE_DAYS * (NATIVE_WAIT_HOURS - NATIVE_WAIT_TOLERANCE_HOURS) / 24
    else:
        minimum_day = None
    fed_witnesses = ((MORPH, "min", .04),)
    lean_witnesses = ((MORPH, "max", .002), (LEAN_MORPH, "min", .01))
    steps = [
        platform("food-male-himbo", "world.read", {"quantity": "actor-base-weight", "actor": PLAYER},
                 equals({"actor.sex": "male", "actor.loaded3D": True})),
        platform("verify-food-apple", "world.read", {"observation": "form.alchemy", "form": APPLE_FORM},
                 equals({"alchemy.runtimeId": APPLE, "alchemy.food": True, "alchemy.poison": False})),
        platform("supply-food-fixture", "object.perform", {"action": "set_fixture_inventory_quantity", "item": APPLE_FORM,
                 "owner": "player", "quantityItems": MEALS}, [], timeout=20),
        scene("food-scene-before-inventory"),
        inventory("food-inventory-open", True),
        inspect_player("food-before-player", mode, 0, paused=True, bounds=(-.01, 1e-6), neutral=True),
        *(stage for ordinal in range(1, MEALS + 1) for stage in consume(ordinal, mode, skyui_flag)),
        inventory("food-inventory-close", False),
        scene("food-scene-after-inventory"),
        inspect_player("food-fed-player", mode, MEALS, settled=False, bounds=fed_bounds),
        storage("food-fed-belly", *fed_witnesses[0]),
        save("food-fed-save", "food-reserve-fed"),
        *(wait(f"lp-food-idle-day-{day}") for day in range(1, IDLE_DAYS + 1)),
        inspect_player("food-lean-player", mode, MEALS, settled=False, bounds=lean_bounds, minimum_day=minimum_day),
        storage("food-lean-belly", *lean_witnesses[0]),
        storage("food-lean-shape", *lean_witnesses[1]),
        scene("food-scene-after-waits"),
        save("food-lean-save", "food-reserve-lean"),
        *reload_checkpoint("food-reserve-fed", mode, fed_bounds, fed_witnesses),
        *reload_checkpoint("food-reserve-lean", mode, lean_bounds, lean_witnesses),
    ]
    scenario = {"schemaVersion": 1, "name": "LP stock HIMBO food reserve and observed deprivation",
                "cell": cell, "fixture": fixture, "nutritionMode": mode, "skyuiCategoryFlag": skyui_flag, "steps": steps}
    if fixture_day is not None:
        scenario["fixtureDay"] = fixture_day
    return scenario


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--fixture", type=Path, required=True)
    parser.add_argument("--nutrition", choices=("standalone", "survival"), required=True)
    parser.add_argument("--skyui-category-flag", type=int, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    descriptor = json.loads(args.fixture.read_bytes())
    scenario = build(descriptor["cell"], descriptor["fixture"], args.nutrition, args.skyui_category_flag,
                     fixture_day=descriptor.get("fixtureDay"))
    with args.output.open("x", encoding="utf-8") as output:
        output.write(json.dumps(scenario, indent=2, allow_nan=False) + "\n")


if __name__ == "__main__":
    main()
