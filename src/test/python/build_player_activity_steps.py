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
STOCK_MORPH_EPSILON = .002
NATIVE_WAIT_IDS = ("lp-idle-first-day", "lp-idle-second-day")
NATIVE_WAIT_HOURS = 24
NATIVE_WAIT_TOLERANCE_HOURS = .1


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


def observed_physiology(name, native=None, *, reserve_max=None):
    checks = equals({"lp.available": True, "lp.ready": True, "lp.hasState": True, "lp.admissionActive": True,
                     "lp.actorFormId": PLAYER["reference"], "lp.cached.baseFormId": PLAYER["base"],
                     "lp.inventoryOpen": False, "lp.worldPaused": False, "lp.nutritionMode": 1,
                     "lp.cached.nutritionSource": 1, "lp.pendingReceipts": 0, "lp.admittedMeals": 0})
    checks += [(field, "exists", True) for field in ("lp.session", "lp.cached.incarnation", "lp.cached.revision",
                "lp.cached.day", "lp.cached.nutritionDay", "lp.cached.reserve", "lp.cached.pendingCommands")]
    if reserve_max is not None:
        checks.append(("lp.cached.reserve", "max", reserve_max))
    for index, region in enumerate(REGIONS):
        field = f"lp.cached.conditions.{index}"
        if native is None:
            checks.extend([(field, "min", -1), (field, "max", 1)])
            continue
        condition = native["regions"][region]["condition"]
        if condition > 0:
            checks.append((field, "min", math.nextafter(0., math.inf)))
        elif condition < 0:
            checks.append((field, "max", math.nextafter(0., -math.inf)))
        else:
            checks.extend(near(field, 0))
    return step(name, "player.read", checks=checks, poll=True)


def scene(name):
    return step(name, "state.read", checks=equals({"world.ready": True}))


def storage(name, morph, value=None, *, minimum=None, maximum=None):
    checks = equals({"actor.reference": PLAYER["reference"], "actor.base": PLAYER["base"], "actor.loaded3D": True})
    if value is not None:
        minimum, maximum = value - 2e-8, value + 2e-8
    if minimum is not None:
        checks.append(("morph.value", "min", minimum))
    if maximum is not None:
        checks.append(("morph.value", "max", maximum))
    return step(name, "world.read", {"quantity": "body-morph-storage", "actor": PLAYER,
                                   "morph": morph, "key": "LivingPhysique.Morphs"}, checks, poll=True)


def native_wait(action_id):
    return step(action_id, "input.perform",
                {"action": "wait_game_hours", "hours": NATIVE_WAIT_HOURS,
                 "toleranceGameHours": NATIVE_WAIT_TOLERANCE_HOURS, "actionId": action_id},
                equals({"wait.completed": True, "wait.nativeCompleted": True,
                        "wait.requestedGameHours": NATIVE_WAIT_HOURS}) +
                [("wait.elapsedGameHours", "min", NATIVE_WAIT_HOURS - NATIVE_WAIT_TOLERANCE_HOURS),
                 ("wait.elapsedGameHours", "max", NATIVE_WAIT_HOURS + NATIVE_WAIT_TOLERANCE_HOURS),
                 ("wait.clockDisagreementGameHours", "min", 0),
                 ("wait.clockDisagreementGameHours", "max", NATIVE_WAIT_TOLERANCE_HOURS)], timeout=75)


def with_native_waits(melee, grace, idle):
    return [*melee, native_wait(NATIVE_WAIT_IDS[0]), *grace, native_wait(NATIVE_WAIT_IDS[1]), *idle]


def build(outcomes, fixture, *, observed_clock=False, morph_epsilon=STOCK_MORPH_EPSILON, require_engine_hit=False):
    require(not require_engine_hit or observed_clock, "Engine-hit confirmation requires observed-clock mode")
    target = selector(fixture["target"])
    weapon = selector(fixture["weapon"], "WEAP")
    hit, idle = outcomes["hit"], outcomes["idle"]
    checkpoint = observed_physiology if observed_clock else physiology
    attack_request = {"domain": "se-gameplay", "action": "attack", "actorTag": TAG, "durationSeconds": .08}
    attack_checks = equals({"gameplay.completed": True, "combat.attackInputs": 1, "combat.targetAlive": True}) + [
        ("combat.healthDeltaPoints", "max", -.001)]
    if require_engine_hit:
        attack_request["requireEngineHit"] = True
        attack_checks.extend(equals({"combat.matchedPlayerHitObserved": True,
            "combat.engineHit.event.causeForm": PLAYER["reference"],
            "combat.engineHit.event.sourceForm": fixture["weapon"]["runtimeId"],
            "combat.engineHit.event.projectileForm": "0x00000000", "combat.engineHit.event.flags": 0,
            "combat.engineHit.event.powerAttack": False, "combat.engineHit.event.sneakAttack": False,
            "combat.engineHit.event.bashAttack": False, "combat.engineHit.event.blocked": False}))
        attack_checks.append(("combat.engineHit.event.targetForm", "exists", True))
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
        checkpoint("neutral-before-attack", outcomes["initial"]),
        *([scene("scene-before-attack")] if observed_clock else []),
        step("ordinary-attack-exact-target", "input.perform", attack_request, attack_checks, timeout=15),
        *([scene("scene-after-attack")] if observed_clock else []),
        checkpoint("committed-one-melee-workload", hit),
        *saved(SAVE),
        step("reload-melee-checkpoint", "input.perform",
             {"action": "load_game", "saveTag": SAVE, "scope": "owned-disposable-profile"}, timeout=35),
        step("reload-kept-process-and-invalidated-old-fixtures", "world.read",
             {"observation": "lifecycle.state", "afterSaveTag": SAVE},
             equals({"lifecycle.worldReady": True, "lifecycle.pidChanged": False,
                     "lifecycle.generationChanged": True, "lifecycle.oldReferenceTagsInvalidated": True})),
        checkpoint("restored-one-melee-workload", hit),
    ]
    # These observation-only fragments follow independently witnessed gameplay waits.
    # The shared platform owns any allowed way of advancing the real calendar.
    if observed_clock:
        require(number(morph_epsilon, math.nextafter(0., math.inf), .1), "Expected morph threshold above 0 through 0.1")
        steps.extend([
            storage("restored-owned-arm-morph", HIT_MORPH, minimum=math.nextafter(0., math.inf),
                    maximum=math.nextafter(morph_epsilon, 0.)),
            checkpoint("restored-after-owned-arm-morph", hit),
            scene("scene-before-first-ordinary-wait"),
        ])
        # The quiet reserve drop gives the worker time to fold the wait. Its exact
        # condition vector can change if the real clock has crossed the grace boundary.
        grace_reserve_max = (hit["nutrition"]["reserve"] + outcomes["grace"]["nutrition"]["reserve"]) / 2
        grace_steps = [scene("scene-after-first-ordinary-wait"),
                       checkpoint("settled-after-first-ordinary-wait", reserve_max=grace_reserve_max),
                       scene("scene-before-second-ordinary-wait")]
        idle_steps = [scene("scene-after-second-ordinary-wait"), checkpoint("settled-two-game-days-idle", idle),
                      storage("owned-thigh-below-start", IDLE_MORPH, maximum=math.nextafter(-morph_epsilon, -math.inf)),
                      checkpoint("idle-after-owned-thigh-morph", idle), scene("scene-after-idle-application")]
    else:
        steps.append(storage("restored-owned-arm-morph", HIT_MORPH, hit["morphs"][HIT_MORPH]))
        grace_steps = [checkpoint("settled-one-game-day-idle-within-grace", outcomes["grace"])]
        idle_steps = [checkpoint("settled-two-game-days-idle", idle),
                      storage("owned-thigh-below-start", IDLE_MORPH, idle["morphs"][IDLE_MORPH])]
    return steps, grace_steps, idle_steps


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("native", "resources", "fixture", "output"):
        parser.add_argument(f"--{name}", type=Path, required=True)
    parser.add_argument("--observed-clock", action="store_true", help="Observe and replay the real advancing calendar")
    parser.add_argument("--require-engine-hit", action="store_true", help="Require the matched ordinary native hit in observed-clock mode")
    parser.add_argument("--native-waits", action="store_true", help="Also emit one observed-clock subject with two ordinary engine waits")
    args = parser.parse_args()
    if (args.require_engine_hit or args.native_waits) and not args.observed_clock:
        parser.error("--require-engine-hit and --native-waits require --observed-clock")
    fixture = read(args.fixture)
    settings = args.resources / "settings.json"
    profiles = sorted((args.resources / "profiles").glob("*.json"))
    config = {"settings": read(settings), "profiles": [read(path) for path in profiles]}
    outcomes = native_outcomes([str(args.native.resolve())], config, 0 if args.observed_clock else fixture["day"])
    melee, grace, idle = build(outcomes, fixture, observed_clock=args.observed_clock,
                              morph_epsilon=config["settings"]["morphEpsilon"], require_engine_hit=args.require_engine_hit)
    args.output.mkdir(parents=True, exist_ok=True)
    outputs = {"melee.steps.json": melee, "grace.steps.json": grace, "idle.steps.json": idle, "native-outcomes.json": {
        "scope": "Test source. Fixture provenance, loadout and world passage require independent live receipts.",
        "fixture": fixture, "inputs": [pin(path) for path in (args.native, args.fixture, settings, *profiles)],
        "outcomes": outcomes}}
    if args.observed_clock:
        outputs["native-outcomes.json"]["nominalDay"] = 0
    if args.require_engine_hit:
        outputs["native-outcomes.json"]["engineHitRequired"] = True
    if args.native_waits:
        outputs["melee-idle.steps.json"] = with_native_waits(melee, grace, idle)
    for name, payload in outputs.items():
        (args.output / name).write_text(json.dumps(payload, indent=2, allow_nan=False) + "\n", encoding="utf-8")


if __name__ == "__main__":
    main()
