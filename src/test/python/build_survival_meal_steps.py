"""Build the bounded Survival meal fragment for a naturally prepared fixture."""

import argparse
from copy import deepcopy
import json
from pathlib import Path

from build_checkpoint_steps import equals, inventory, meal_menu, prepare_apple, step
from stock_pacing import ROOT


def build(paused, category_flag, *, prepare=False):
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
    after_close = step("read-official-survival-after-close", "player.read", checks=equals({"lp.available": True,
        "lp.ready": True, "lp.hasState": True, "lp.admissionActive": True, "lp.nutritionMode": 2,
        "lp.inventoryOpen": False, "lp.worldPaused": False, "lp.admittedMeals": 1,
        "lp.pendingReceipts": 0, "lp.cached.pendingCommands": 0, "lp.officialSurvivalGlobals.providerLoaded": True,
        "lp.officialSurvivalGlobals.enabled": 1}), poll=True)
    fixture = prepare_apple() if prepare else []
    return [*fixture, *meal_menu(paused, category_flag), inventory("no-apple-after-close", 0), after_close]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--skyui-category-flag", type=int, help="Observed SkyUI category containing the apple")
    parser.add_argument("--prepare-apple", action="store_true", help="Set one apple in the owned fixture player inventory")
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    paused = json.loads((ROOT / "src/test/fixtures/live-acceptance/paused-standalone-apple.steps.json").read_bytes())
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(build(paused, args.skyui_category_flag, prepare=args.prepare_apple),
                                      indent=2, allow_nan=False) + "\n",
                           encoding="utf-8")


if __name__ == "__main__":
    main()
