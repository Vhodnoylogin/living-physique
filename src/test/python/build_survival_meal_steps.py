"""Build the bounded Survival meal fragment for a naturally prepared fixture."""

import argparse
from copy import deepcopy
import json
from pathlib import Path

from build_checkpoint_steps import equals, inventory, meal_menu, prepare_apple, saved, step
from stock_pacing import ROOT


def build(paused, category_flag, *, prepare=False, observed_clock=False, exact_saves=False):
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
    return [*fixture, *menu, inventory("no-apple-after-close", 0), after_close]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--skyui-category-flag", type=int, help="Observed SkyUI category containing the apple")
    parser.add_argument("--prepare-apple", action="store_true", help="Set one apple in the owned fixture player inventory")
    parser.add_argument("--observed-clock", action="store_true", help="Observe the real calendar before and after Inventory")
    parser.add_argument("--exact-saves", action="store_true", help="Add owned co-save checkpoints around Inventory")
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    if args.exact_saves and not args.observed_clock:
        parser.error("--exact-saves requires --observed-clock")
    paused = json.loads((ROOT / "src/test/fixtures/live-acceptance/paused-standalone-apple.steps.json").read_bytes())
    steps = build(paused, args.skyui_category_flag, prepare=args.prepare_apple,
                  observed_clock=args.observed_clock, exact_saves=args.exact_saves)
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(steps, indent=2, allow_nan=False) + "\n", encoding="utf-8")


if __name__ == "__main__":
    main()
