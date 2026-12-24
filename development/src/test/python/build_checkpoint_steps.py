"""Build the stock HIMBO standalone apple and A/B restore checkpoints."""

import argparse
from copy import deepcopy
import json
from pathlib import Path

from stock_pacing import ROOT, exchange


APPLE = "0x00064B2E"
POTION = "0x0003EADD"
PLAYER = {"reference": "0x00000014", "base": "0x00000007"}
MORPH = "TorsoBellyChub"
EPSILON = 1e-6


def step(name, operation, request=None, checks=(), timeout=15, poll=False):
    result = {"name": name, "operation": operation, "timeout": timeout}
    if request is not None:
        result["parameters"] = {"request": request}
    if checks:
        result["assert"] = [{"field": field, operator: value} for field, operator, value in checks]
    else:
        result["observe"] = True
    if poll:
        result["poll"] = True
    return result


def equals(fields):
    return [(field, "equals", value) for field, value in fields.items()]


def near(field, value):
    return [(field, "min", value - EPSILON), (field, "max", value + EPSILON)]


def player(name, reserve, day, meals):
    checks = equals({"lp.available": True, "lp.ready": True, "lp.hasState": True, "lp.admissionActive": True,
                     "lp.inventoryOpen": False, "lp.worldPaused": False, "lp.nutritionMode": 1,
                     "lp.pendingReceipts": 0, "lp.cached.pendingCommands": 0, "lp.admittedMeals": meals,
                     "lp.cached.baseFormId": PLAYER["base"], "lp.cached.conditions": [0] * 6})
    if day is None:
        checks += equals({"lp.cached.nutritionSource": 1})
        checks += [(field, "exists", True) for field in ("lp.cached.day", "lp.cached.nutritionDay", "lp.cached.reserve")]
    else:
        checks += equals({"lp.cached.day": day, "lp.cached.nutritionDay": day}) + near("lp.cached.reserve", reserve)
    return step(name, "player.read", checks=checks, poll=True)


def inventory(name, count, item=APPLE):
    return step(name, "menu.read", {"menu": "InventoryMenu", "inventorySelection": True, "itemFormId": item},
                equals({"menu.open": False, "menu.worldPaused": False, "menu.item.formId": item,
                        "menu.item.ownerFormId": PLAYER["reference"], "menu.item.count": count}))


def prepare_apple():
    form = {"plugin": "Skyrim.esm", "localId": "064B2E"}
    return [
        step("verify-fixture-apple-form", "world.read", {"observation": "form.alchemy", "form": form},
             equals({"alchemy.runtimeId": APPLE, "alchemy.food": True, "alchemy.poison": False})),
        step("supply-one-apple-to-fixture-player", "object.perform", {
            "action": "set_fixture_inventory_quantity", "item": form, "owner": "player", "quantityItems": 1}),
        inventory("verify-one-apple-before-inventory", 1),
    ]


def transition(action, open_, *, item_name="apple"):
    name = action if item_name == "apple" else f"{item_name}-{action}"
    return step(name, "input.perform", {"domain": "se-gameplay", "action": action,
                "nativeUi": True, "actionId": f"lp-{item_name}-{action}"},
                equals({"gameplay.completed": True, "inventory.open": open_, "inventory.paused": open_}))


def validate_category_flag(flag):
    if type(flag) is not int or not 0 <= flag <= 0xFFFFFFFF:
        raise ValueError("SkyUI category flag must be an observed unsigned 32-bit value")


def meal_menu(paused, category_flag=None):
    opened = transition("inventory-open", True)
    closed = transition("inventory-close", False)
    if category_flag is None:
        return [opened, *paused, closed]
    validate_category_flag(category_flag)
    paused = deepcopy(paused)
    [consume] = [entry["parameters"]["request"] for entry in paused if entry["operation"] == "input.perform"]
    if consume["action"] != "inventory-consume-selected" or consume["itemFormId"] != APPLE:
        raise ValueError("Expected the one witnessed apple consumption step")
    consume["skyUi"] = True
    select = step("select-exact-skyui-apple", "input.perform", {"domain": "se-gameplay",
                  "action": "inventory-navigate-skyui", "actionId": "lp-skyui-select-apple", "itemFormId": APPLE,
                  "categoryFlag": category_flag, "maxInputs": 16}, equals({"gameplay.completed": True}), timeout=35)
    return [opened, select, *paused, closed]


def saved(tag):
    return [step(f"{tag}-save", "input.perform", {"action": "save_game", "saveTag": tag,
                 "scope": "owned-disposable-profile"}, timeout=30),
            step(f"{tag}-owned-pair", "world.read", {"observation": "save.state", "saveTag": tag},
                 equals({"save.completed": True, "save.ownedByAttempt": True}) +
                 [("save.essSha256", "exists", True), ("save.skseSha256", "exists", True)])]


def restored(tag, count, day, reserve, morph):
    morph_check = [("morph.value", "exists", True)] if day is None else near("morph.value", morph)
    after_morph = [player(f"{tag}-lp-after-morph", reserve, day, 0)] if day is None else []
    return [step(f"{tag}-load", "input.perform", {"action": "load_game", "saveTag": tag,
                 "scope": "owned-disposable-profile"}, timeout=35),
            step(f"{tag}-loaded-lifecycle", "world.read", {"observation": "lifecycle.state", "afterSaveTag": tag},
                 equals({"lifecycle.worldReady": True, "lifecycle.pidChanged": False,
                         "lifecycle.generationChanged": True, "lifecycle.oldReferenceTagsInvalidated": True})),
            player(f"{tag}-lp-restored", reserve, day, 0), inventory(f"{tag}-apple-count-restored", count),
            step(f"{tag}-owned-morph-restored", "world.read", {"quantity": "body-morph-storage", "actor": PLAYER,
                 "morph": MORPH, "key": "LivingPhysique.Morphs"},
                 equals({"actor.reference": PLAYER["reference"], "actor.base": PLAYER["base"],
                         "actor.loaded3D": True}) + morph_check, poll=True), *after_morph]


def nonfood_control(category_flag):
    validate_category_flag(category_flag)
    form = {"plugin": "Skyrim.esm", "localId": "03EADD"}
    paused = equals({"lp.available": True, "lp.ready": True, "lp.hasState": True, "lp.admissionActive": True,
                     "lp.inventoryOpen": True, "lp.worldPaused": True, "lp.nutritionMode": 1,
                     "lp.pendingReceipts": 0, "lp.cached.pendingCommands": 0, "lp.admittedMeals": 0,
                     "lp.cached.baseFormId": PLAYER["base"], "lp.cached.nutritionSource": 1})
    scene = equals({"world.ready": True})
    return [
        step("verify-fixture-nonfood-potion-form", "world.read", {"observation": "form.alchemy", "form": form},
             equals({"alchemy.runtimeId": POTION, "alchemy.food": False, "alchemy.poison": False})),
        step("supply-one-potion-to-fixture-player", "object.perform", {
            "action": "set_fixture_inventory_quantity", "item": form, "owner": "player", "quantityItems": 1}),
        inventory("verify-one-potion-before-inventory", 1, POTION),
        step("scene-before-potion-inventory", "state.read", checks=scene),
        transition("inventory-open", True, item_name="potion"),
        step("select-exact-skyui-potion", "input.perform", {"domain": "se-gameplay", "action": "inventory-navigate-skyui",
             "actionId": "lp-skyui-select-potion", "itemFormId": POTION, "categoryFlag": category_flag, "maxInputs": 16},
             equals({"gameplay.completed": True}), timeout=35),
        step("lp-before-paused-potion", "player.read", checks=paused, poll=True),
        step("potion-selected-while-paused", "menu.read", {"menu": "InventoryMenu", "inventorySelection": True, "itemFormId": POTION},
             equals({"menu.open": True, "menu.worldPaused": True, "menu.selection.formId": POTION,
                    "menu.item.formId": POTION, "menu.item.ownerFormId": PLAYER["reference"],
                    "menu.item.food": False, "menu.item.poison": False, "menu.item.count": 1})),
        step("consume-exact-selected-potion", "input.perform", {"domain": "se-gameplay", "action": "inventory-consume-selected",
             "actionId": "standalone-potion", "itemFormId": POTION, "skyUi": True},
             equals({"gameplay.completed": True, "inventory.consumed": True, "inventory.itemFormId": POTION,
                     "inventory.beforeCount": 1, "inventory.afterCount": 0, "inventory.open": True, "inventory.paused": True})),
        step("lp-after-paused-potion", "player.read", checks=paused, poll=True),
        transition("inventory-close", False, item_name="potion"),
        step("scene-after-potion-inventory", "state.read", checks=scene),
        inventory("verify-no-potion-after-inventory", 0, POTION),
        player("lp-after-potion-closed", None, None, 0),
    ]


def build(paused, day, reserve, morph, category_flag=None, *, prepare=False, potion_category_flag=None):
    fixture = prepare_apple() if prepare else []
    initial_inventory = [] if prepare else [inventory("baseline-apple-before-save", 1)]
    menu = meal_menu(paused, category_flag)
    if day is None:
        fixture.insert(0, step("verify-male-fixture", "world.read", {"quantity": "actor-base-weight", "actor": PLAYER},
                               equals({"actor.reference": PLAYER["reference"], "actor.base": PLAYER["base"],
                                       "actor.loaded3D": True, "actor.sex": "male"})))
        menu = [step("scene-before-inventory", "state.read", checks=equals({"world.ready": True})), *menu,
                step("scene-after-inventory", "state.read", checks=equals({"world.ready": True}))]
    steps = [*fixture, player("baseline-lp-before-save", 0, day, 0), *initial_inventory,
            *saved("baseline"), *menu, player("fed-lp-before-save", reserve, day, 1),
            inventory("fed-apple-before-save", 0), *saved("fed"),
            *restored("baseline", 1, day, 0, 0), *restored("fed", 0, day, reserve, morph)]
    if potion_category_flag is not None:
        if day is not None or category_flag is None:
            raise ValueError("Potion control requires the observed-clock SkyUI A/B case")
        steps.extend(nonfood_control(potion_category_flag))
    return steps


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--native", type=Path, required=True)
    parser.add_argument("--resources", type=Path, required=True, help="Pinned fixture settings and profiles")
    timing = parser.add_mutually_exclusive_group(required=True)
    timing.add_argument("--day", type=float, help="Observed frozen fixture day")
    timing.add_argument("--observed-clock", action="store_true", help="Check actual readback times after running the fixture")
    parser.add_argument("--skyui-category-flag", type=int, help="Observed SkyUI category containing the apple")
    parser.add_argument("--potion-category-flag", type=int, help="Append the nonfood test with the observed SkyUI potion category")
    parser.add_argument("--prepare-apple", action="store_true", help="Set one apple in the owned fixture player inventory")
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    resources = args.resources
    read = lambda path: json.loads(path.read_bytes())
    config = {"settings": read(resources / "settings.json"),
              "profiles": [read(path) for path in sorted((resources / "profiles").glob("*.json"))]}
    if config["settings"]["maleProfile"] != "himbo" or config["settings"]["nutrition"]["mode"] != "standalone":
        raise ValueError("This case requires a pinned standalone HIMBO fixture")
    base = {"schema": 1, "config": config, "profile": "himbo"}
    native = [str(args.native.resolve())]
    reserved = morph = None
    describe, = exchange(native, [{**base, "op": "describe"}])
    if not args.observed_clock:
        initial, = exchange(native, [{**base, "op": "initial", "day": args.day}])
        fed, = exchange(native, [{**base, "op": "feed", "state": initial["state"], "day": args.day,
                                 "portions": describe["nutrition"]["foodPortion"]}])
        reserved, morph = fed["nutrition"]["reserve"], fed["morphs"].get(MORPH, 0)
        if not morph > EPSILON:
            raise ValueError("Calibrated case has no measurable LP keyed SKEE change after reload")
    paused = read(ROOT / "src/test/fixtures/live-acceptance/paused-standalone-apple.steps.json")
    steps = build(paused, args.day, reserved, morph, args.skyui_category_flag,
                  prepare=args.prepare_apple, potion_category_flag=args.potion_category_flag)
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(steps, indent=2, allow_nan=False) + "\n", encoding="utf-8")


if __name__ == "__main__":
    main()
