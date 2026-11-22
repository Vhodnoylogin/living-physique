"""Build the stock HIMBO standalone apple and A/B restore checkpoints."""

import argparse
import json
from pathlib import Path

from stock_pacing import ROOT, exchange


APPLE = "0x00064B2E"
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
                     "lp.cached.baseFormId": PLAYER["base"], "lp.cached.day": day,
                     "lp.cached.nutritionDay": day, "lp.cached.conditions": [0] * 6})
    return step(name, "player.read", checks=checks + near("lp.cached.reserve", reserve), poll=True)


def inventory(name, count):
    return step(name, "menu.read", {"menu": "InventoryMenu", "inventorySelection": True, "itemFormId": APPLE},
                equals({"menu.open": False, "menu.worldPaused": False, "menu.item.formId": APPLE,
                        "menu.item.ownerFormId": PLAYER["reference"], "menu.item.count": count}))


def transition(action, open_):
    return step(action, "input.perform", {"domain": "se-gameplay", "action": action,
                "nativeUi": True, "actionId": f"lp-apple-{action}"},
                equals({"gameplay.completed": True, "inventory.open": open_, "inventory.paused": open_}))


def saved(tag):
    return [step(f"{tag}-save", "input.perform", {"action": "save_game", "saveTag": tag,
                 "scope": "owned-disposable-profile"}, timeout=30),
            step(f"{tag}-owned-pair", "world.read", {"observation": "save.state", "saveTag": tag},
                 equals({"save.completed": True, "save.ownedByAttempt": True}) +
                 [("save.essSha256", "exists", True), ("save.skseSha256", "exists", True)])]


def restored(tag, count, day, reserve, morph):
    return [step(f"{tag}-load", "input.perform", {"action": "load_game", "saveTag": tag,
                 "scope": "owned-disposable-profile"}, timeout=35),
            step(f"{tag}-loaded-lifecycle", "world.read", {"observation": "lifecycle.state", "afterSaveTag": tag},
                 equals({"lifecycle.worldReady": True, "lifecycle.pidChanged": False,
                         "lifecycle.generationChanged": True, "lifecycle.oldReferenceTagsInvalidated": True})),
            player(f"{tag}-lp-restored", reserve, day, 0), inventory(f"{tag}-apple-count-restored", count),
            step(f"{tag}-owned-morph-restored", "world.read", {"quantity": "body-morph-storage", "actor": PLAYER,
                 "morph": MORPH, "key": "LivingPhysique.Morphs"},
                 equals({"actor.reference": PLAYER["reference"], "actor.base": PLAYER["base"],
                         "actor.loaded3D": True}) + near("morph.value", morph), poll=True)]


def build(paused, day, reserve, morph):
    return [player("baseline-lp-before-save", 0, day, 0), inventory("baseline-apple-before-save", 1),
            *saved("baseline"), transition("inventory-open", True), *paused,
            transition("inventory-close", False), player("fed-lp-before-save", reserve, day, 1),
            inventory("fed-apple-before-save", 0), *saved("fed"),
            *restored("baseline", 1, day, 0, 0), *restored("fed", 0, day, reserve, morph)]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--native", type=Path, required=True)
    parser.add_argument("--resources", type=Path, required=True, help="Pinned fixture settings and profiles")
    parser.add_argument("--day", type=float, required=True, help="Observed frozen fixture day")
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
    initial, describe = exchange(native, [{**base, "op": "initial", "day": args.day}, {**base, "op": "describe"}])
    fed = exchange(native, [{**base, "op": "feed", "state": initial["state"], "day": args.day,
                             "portions": describe["nutrition"]["foodPortion"]}])[0]
    morph = fed["morphs"].get(MORPH, 0)
    if not morph > EPSILON:
        raise ValueError("Calibrated case has no measurable LP keyed SKEE change after reload")
    paused = read(ROOT / "src/test/fixtures/live-acceptance/paused-standalone-apple.steps.json")
    steps = build(paused, args.day, fed["nutrition"]["reserve"], morph)
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(steps, indent=2, allow_nan=False) + "\n", encoding="utf-8")


if __name__ == "__main__":
    main()
