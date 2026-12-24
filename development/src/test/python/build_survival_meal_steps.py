"""Build the bounded Survival meal fragment for a naturally prepared fixture."""

import argparse
from copy import deepcopy
import json
from pathlib import Path
import re

from build_checkpoint_steps import PLAYER, equals, inventory, meal_menu, prepare_apple, saved, step, validate_category_flag
from build_food_reserve_series import inspect_player
from stock_pacing import ROOT


def reload_steps():
    tag = "survival-after"
    scene_checks = equals({"world.ready": True})
    restored = equals({
        "lp.available": True, "lp.ready": True, "lp.hasState": True, "lp.admissionActive": True,
        "lp.inventoryOpen": False, "lp.worldPaused": False, "lp.nutritionMode": 2,
        "lp.admittedMeals": 0, "lp.pendingReceipts": 0, "lp.cached.pendingCommands": 0,
        "lp.cached.nutritionSource": 2, "lp.officialSurvivalGlobals.providerLoaded": True,
        "lp.officialSurvivalGlobals.enabled": 1,
    }) + [(field, "exists", True) for field in (
        "lp.officialSurvivalGlobals.hunger", "lp.officialSurvivalGlobals.maximum",
        "lp.officialSurvivalGlobals.stage1",
    )]
    return [
        step("scene-before-survival-reload", "state.read", checks=scene_checks),
        step(f"{tag}-load", "input.perform", {"action": "load_game", "saveTag": tag,
             "scope": "owned-disposable-profile"}, timeout=35),
        step(f"{tag}-loaded-lifecycle", "world.read", {"observation": "lifecycle.state", "afterSaveTag": tag},
             equals({"lifecycle.worldReady": True, "lifecycle.pidChanged": False,
                     "lifecycle.generationChanged": True, "lifecycle.oldReferenceTagsInvalidated": True})),
        step("scene-before-survival-restored-read", "state.read", checks=scene_checks),
        step(f"{tag}-lp-restored", "player.read", checks=restored, poll=True),
        inventory(f"{tag}-apple-count-restored", 0),
        step("scene-after-survival-restored-read", "state.read", checks=scene_checks),
    ]


def build(paused, category_flag, *, prepare=False, observed_clock=False, exact_saves=False, verify_reload=False):
    if verify_reload and not (observed_clock and exact_saves):
        raise ValueError("Reload verification requires exact saves and observed-clock mode")
    if exact_saves and not observed_clock:
        raise ValueError("Exact saves require observed-clock mode")
    paused = deepcopy(paused)
    for checkpoint in paused:
        if checkpoint["operation"] != "player.read":
            continue
        for assertion in checkpoint["assert"]:
            if assertion["field"] == "lp.nutritionMode":
                assertion["equals"] = 2
        checks = {"lp.cached.nutritionSource": 2, "lp.officialSurvivalGlobals.providerLoaded": True,
                  "lp.officialSurvivalGlobals.enabled": 1}
        if checkpoint["name"] == "lp-committed-paused-apple":
            checks.update({"lp.lastAdmittedMeal.survival.available": True,
                           "lp.lastAdmittedMeal.survival.enabled": True,
                           "lp.lastAdmittedMeal.survival.modeKnown": True})
        checkpoint["assert"].extend({"field": field, "equals": value} for field, value in checks.items())
        checkpoint["assert"].extend({"field": "lp.officialSurvivalGlobals." + field, "exists": True}
                                    for field in ("hunger", "maximum", "stage1"))
    after_close_checks = {"lp.available": True,
        "lp.ready": True, "lp.hasState": True, "lp.admissionActive": True, "lp.nutritionMode": 2,
        "lp.inventoryOpen": False, "lp.worldPaused": False, "lp.admittedMeals": 1,
        "lp.pendingReceipts": 0}
    if not observed_clock:
        after_close_checks["lp.cached.pendingCommands"] = 0
    else:
        after_close_checks["lp.cached.nutritionSource"] = 2
    after_close_checks.update({"lp.officialSurvivalGlobals.providerLoaded": True,
                               "lp.officialSurvivalGlobals.enabled": 1})
    after_close = step("read-official-survival-after-close", "player.read",
                       checks=equals(after_close_checks), poll=True)
    fixture = prepare_apple() if prepare else []
    menu = meal_menu(paused, category_flag)
    if observed_clock:
        # The existing read returns the complete scene. The meal comparator
        # verifies its raw calendar, position and cell without new mappings.
        scene_checks = equals({"world.ready": True})
        before_save = saved("survival-before") if exact_saves else []
        after_save = saved("survival-after") if exact_saves else []
        menu = [*before_save, step("scene-before-inventory", "state.read", checks=scene_checks), *menu,
                *after_save, step("scene-after-inventory", "state.read", checks=scene_checks)]
    return [*fixture, *menu, inventory("no-apple-after-close", 0), after_close,
            *(reload_steps() if verify_reload else [])]


def build_receipt_scenario(cell, fixture, category_flag, role):
    """Emit the exact subject for a real, naturally enabled and pinned SE fixture."""
    if (not isinstance(cell, str) or not re.fullmatch(r"[A-Za-z0-9_]+", cell) or cell == "VRPlayroom01"
            or type(fixture) is not dict or set(fixture) != {"saveStem", "essSha256", "skseSha256"}
            or not isinstance(fixture["saveStem"], str) or not re.fullmatch(r"[A-Za-z0-9_-]+", fixture["saveStem"])
            or any(not isinstance(fixture[key], str) or not re.fullmatch(r"[0-9a-f]{64}", fixture[key])
                   for key in ("essSha256", "skseSha256"))):
        raise ValueError("Declare the exact initial SE Survival save pair and observed cell")
    validate_category_flag(category_flag)
    if role not in ("hungry", "well-fed"):
        raise ValueError("Declare the naturally observed Bethesda Survival fixture band")
    paused = json.loads((ROOT / "src/test/fixtures/live-acceptance/paused-standalone-apple.steps.json").read_bytes())
    evidence = inspect_player("survival-fixture-ready", "survival", 0, neutral=True)
    actor = {"name": "verify-survival-himbo-player", "tool": "platform", "timeout": 15,
             "args": {"operation": "world.read", "request": {"quantity": "actor-base-weight", "actor": PLAYER}},
             "assert": [{"path": key, "equals": value} for key, value in {
                 "actor.reference": PLAYER["reference"], "actor.base": PLAYER["base"],
                 "actor.loaded3D": True, "actor.sex": "male"}.items()]}
    observations = [actor, evidence]
    for abstract in build(paused, category_flag, prepare=True, observed_clock=True, exact_saves=True, verify_reload=True):
        operation = abstract["operation"]
        if operation == "player.read":
            tool, args = "inspect", {"kind": "living_physique_actor_v1", "actorFormId": PLAYER["reference"],
                                     "readSurvivalGlobals": True}
        else:
            tool, args = "platform", {"operation": operation, **abstract.get("parameters", {})}
        checks = [{"path": assertion["field"].removeprefix("lp."),
                   **{key: value for key, value in assertion.items() if key != "field"}}
                  for assertion in abstract.get("assert", ())]
        observations.append({"name": abstract["name"], "tool": tool, "args": args, "timeout": abstract["timeout"],
                             **{key: abstract[key] for key in ("poll", "observe") if key in abstract}, "assert": checks})
    return {"schemaVersion": 1, "name": "Living Physique SE first Bethesda Survival apple and reload",
            "cell": cell, "fixture": fixture, "survivalBand": role, "skyuiCategoryFlag": category_flag, "steps": observations}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--skyui-category-flag", type=int, help="Observed SkyUI category containing the apple")
    parser.add_argument("--prepare-apple", action="store_true", help="Set one apple in the owned fixture player inventory")
    parser.add_argument("--observed-clock", action="store_true", help="Observe the real calendar before and after Inventory")
    parser.add_argument("--exact-saves", action="store_true", help="Add owned co-save checkpoints around Inventory")
    parser.add_argument("--verify-reload", action="store_true", help="Verify the owned post-meal save after reloading it")
    parser.add_argument("--fixture", type=Path, help="Generate an exact receipt scenario from a descriptor with cell and fixture")
    parser.add_argument("--role", choices=("hungry", "well-fed"), help="Naturally observed band for the exact receipt scenario")
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    if args.fixture:
        if args.role is None or args.skyui_category_flag is None:
            parser.error("An exact fixture scenario requires --role and --skyui-category-flag")
        descriptor = json.loads(args.fixture.read_bytes())
        scenario = build_receipt_scenario(descriptor["cell"], descriptor["fixture"], args.skyui_category_flag, args.role)
        with args.output.open("x", encoding="utf-8") as output:
            output.write(json.dumps(scenario, indent=2, allow_nan=False) + "\n")
        return
    if args.role is not None:
        parser.error("--role requires --fixture")
    if args.verify_reload and not (args.observed_clock and args.exact_saves):
        parser.error("--verify-reload requires --exact-saves and --observed-clock")
    if args.exact_saves and not args.observed_clock:
        parser.error("--exact-saves requires --observed-clock")
    paused = json.loads((ROOT / "src/test/fixtures/live-acceptance/paused-standalone-apple.steps.json").read_bytes())
    steps = build(paused, args.skyui_category_flag, prepare=args.prepare_apple,
                  observed_clock=args.observed_clock, exact_saves=args.exact_saves,
                  verify_reload=args.verify_reload)
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(steps, indent=2, allow_nan=False) + "\n", encoding="utf-8")


if __name__ == "__main__":
    main()
