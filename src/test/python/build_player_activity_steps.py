"""Build an ordinary one-hit, restore and elapsed-idle case for Skyrim SE."""

import argparse
import json
import math
from pathlib import Path
import re

from build_checkpoint_steps import PLAYER, equals, near, saved, step
from compare_live_meal import number, require
from live_modes.projection_oracle import REGIONS
from stock_pacing import exchange, pin, read


TAG = "lp-melee-target"
SAVE = "lp-after-melee"
HIT_MORPH = "ArmsFore"
IDLE_MORPH = "LegsThigh"
IDLE_DAYS = 2


def selector(value, kind=None):
    require(isinstance(value, dict) and set(value) == {"plugin", "localId", "runtimeId"},
            "Expected exact plugin, local ID and observed runtime ID")
    plugin, local, runtime = (value[key] for key in ("plugin", "localId", "runtimeId"))
    require(all(isinstance(item, str) for item in (plugin, local, runtime)) and
            re.fullmatch(r"[A-Za-z0-9 _.-]+\.(esm|esp)", plugin, re.I) and
            re.fullmatch(r"[0-9A-Fa-f]{1,6}", local) and re.fullmatch(r"0x[0-9A-F]{8}", runtime) and
            int(local, 16) != 0 and int(runtime, 16) >> 24 < 0xFE and int(runtime, 16) & 0xFFFFFF == int(local, 16),
            "Expected an exact non-light static form for this provider")
    result = {"plugin": plugin, "localId": local}
    if kind:
        result["type"] = kind
    return result


def native_outcomes(native, config, day):
    require(number(day, 0, math.nextafter(float(2**63), 0.0)) and day + IDLE_DAYS > day + 1 > day,
            "Expected an observed start day with room to advance the owned calendar")
    rules = config["settings"]
    require(rules["maleProfile"] == "himbo" and rules["nutrition"]["mode"] == "standalone",
            "Expected a verified standalone HIMBO fixture")
    base = {"schema": 1, "config": config, "profile": "himbo"}
    initial = exchange(native, [{**base, "op": "initial", "day": day}])[0]
    hit = exchange(native, [{**base, "op": "activity", "activity": "melee", "units": 1,
                             "day": day, "state": initial["state"]}])[0]
    grace = exchange(native, [{**base, "op": "advance", "day": day + 1, "state": hit["state"]}])[0]
    idle = exchange(native, [{**base, "op": "advance", "day": day + IDLE_DAYS, "state": hit["state"]}])[0]
    epsilon = rules["morphEpsilon"]
    require(0 < hit["morphs"][HIT_MORPH] < epsilon and idle["morphs"][IDLE_MORPH] < -epsilon and
            hit["nutrition"]["reserve"] < 0 and idle["nutrition"]["reserve"] < hit["nutrition"]["reserve"] and
            all(grace["regions"][region]["condition"] == hit["regions"][region]["condition"] and
                idle["regions"][region]["condition"] < 0 for region in REGIONS),
            "Configured rates do not separate hit, grace, idle and write threshold in this case")
    return {"initial": initial, "hit": hit, "grace": grace, "idle": idle}


def physiology(name, native):
    # Indexed comparisons retain a bounded numeric tolerance without accepting an
    # omitted body region or assuming equality between transport float formats.
    checks = equals({"lp.available": True, "lp.ready": True, "lp.hasState": True, "lp.admissionActive": True,
                     "lp.inventoryOpen": False, "lp.worldPaused": False, "lp.nutritionMode": 1,
                     "lp.cached.nutritionSource": 1, "lp.pendingReceipts": 0, "lp.cached.pendingCommands": 0,
                     "lp.admittedMeals": 0, "lp.cached.baseFormId": PLAYER["base"],
                     "lp.cached.day": native["day"], "lp.cached.nutritionDay": native["day"]})
    for index, region in enumerate(REGIONS):
        checks.extend(near(f"lp.cached.conditions.{index}", native["regions"][region]["condition"]))
    checks.extend(near("lp.cached.reserve", native["nutrition"]["reserve"]))
    return step(name, "player.read", checks=checks, poll=True)


def storage(name, morph, value):
    tolerance = 2e-8
    return step(name, "world.read", {"quantity": "body-morph-storage", "actor": PLAYER,
                                   "morph": morph, "key": "LivingPhysique.Morphs"},
                equals({"actor.reference": PLAYER["reference"], "actor.base": PLAYER["base"],
                        "actor.loaded3D": True}) +
                [("morph.value", "min", value - tolerance), ("morph.value", "max", value + tolerance)], poll=True)


def build(outcomes, fixture):
    target = selector(fixture["target"])
    weapon = selector(fixture["weapon"], "WEAP")
    hit, idle = outcomes["hit"], outcomes["idle"]
    steps = [
        step("equipped-manual-melee-weapon", "world.read",
             {"domain": "se-gameplay", "observation": "snapshot", "item": weapon},
             equals({"gameplay.completed": True, "inventory.open": False, "equipment.left": None,
                     "equipment.right": fixture["weapon"]["runtimeId"], "item.equipped": True,
                     "item.runtimeId": fixture["weapon"]["runtimeId"]})),
        step("prepare-one-damage-target", "object.perform",
             {"domain": "se-gameplay", "action": "create-combat-fixture", "actorTag": TAG,
              "base": target, "distanceGameUnits": 80},
             equals({"gameplay.completed": True, "fixture.created": True,
                     "fixture.base": fixture["target"]["runtimeId"]}) + [("fixture.reference", "exists", True)], timeout=25),
        step("draw-observed-weapon", "input.perform", {"domain": "se-gameplay", "action": "weapon-draw"},
             equals({"gameplay.completed": True, "weapon.drawn": True})),
        physiology("neutral-before-attack", outcomes["initial"]),
        step("ordinary-attack-exact-target", "input.perform",
             {"domain": "se-gameplay", "action": "attack", "actorTag": TAG, "durationSeconds": .08},
             equals({"gameplay.completed": True, "combat.attackInputs": 1, "combat.targetAlive": True}) +
             [("combat.healthDeltaPoints", "max", -.001)], timeout=15),
        physiology("committed-one-melee-workload", hit),
        *saved(SAVE),
        step("reload-melee-checkpoint", "input.perform",
             {"action": "load_game", "saveTag": SAVE, "scope": "owned-disposable-profile"}, timeout=35),
        step("reload-kept-process-and-invalidated-old-fixtures", "world.read",
             {"observation": "lifecycle.state", "afterSaveTag": SAVE},
             equals({"lifecycle.worldReady": True, "lifecycle.pidChanged": False,
                     "lifecycle.generationChanged": True, "lifecycle.oldReferenceTagsInvalidated": True})),
        physiology("restored-one-melee-workload", hit),
        storage("restored-owned-arm-morph", HIT_MORPH, hit["morphs"][HIT_MORPH]),
    ]
    # These observation-only fragments follow independently witnessed gameplay waits.
    # The shared platform owns any allowed way of advancing the real calendar.
    grace_steps = [physiology("settled-one-game-day-idle-within-grace", outcomes["grace"])]
    idle_steps = [physiology("settled-two-game-days-idle", idle),
                  storage("owned-thigh-below-start", IDLE_MORPH, idle["morphs"][IDLE_MORPH])]
    return steps, grace_steps, idle_steps


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("native", "resources", "fixture", "output"):
        parser.add_argument(f"--{name}", type=Path, required=True)
    args = parser.parse_args()
    fixture = read(args.fixture)
    settings = args.resources / "settings.json"
    profiles = sorted((args.resources / "profiles").glob("*.json"))
    outcomes = native_outcomes([str(args.native.resolve())],
                               {"settings": read(settings), "profiles": [read(path) for path in profiles]},
                               fixture["day"])
    melee, grace, idle = build(outcomes, fixture)
    args.output.mkdir(parents=True, exist_ok=True)
    outputs = {"melee.steps.json": melee, "grace.steps.json": grace, "idle.steps.json": idle, "native-outcomes.json": {
        "scope": "Test source. Fixture provenance, loadout and world passage require independent live receipts.",
        "fixture": fixture, "inputs": [pin(path) for path in (args.native, args.fixture, settings, *profiles)],
        "outcomes": outcomes}}
    for name, payload in outputs.items():
        (args.output / name).write_text(json.dumps(payload, indent=2, allow_nan=False) + "\n", encoding="utf-8")


if __name__ == "__main__":
    main()
