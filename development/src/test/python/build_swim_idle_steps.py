"""Build four ordinary stock HIMBO idle days from a pinned dry trained save.

The source must follow a separately witnessed ordinary exit from swimming. This
subject does not provide that exit, advance time through a setter, or establish
the source save's provenance. Keep original native wait and readback receipts
for numerical replay; assertions do not substitute nominal dates for observations.
"""

import argparse
from copy import deepcopy
import json
import math
from pathlib import Path
import re

from build_checkpoint_steps import PLAYER, equals
from build_player_activity_steps import NATIVE_WAIT_HOURS, NATIVE_WAIT_TOLERANCE_HOURS, STOCK_MORPH_EPSILON, native_wait
from build_swim_series_steps import WITNESSES, outer, player, scene, step
from compare_live_meal import number, require


WAIT_IDS = tuple(f"lp-swim-idle-day-{index}" for index in range(1, 5))


def dry(name):
    """Independent stationary dry admission; an afloat fixture must fail here."""
    result = outer(name)
    for rule in result["assert"]:
        if rule["path"] == "result.locomotion.swimming": rule["equals"] = False
    return result


def physiology(name, sign=None, *, minimum_day):
    result = player(name, False)
    result["assert"] += [{"path": path, operator: value} for path, operator, value in
                         equals({"actorFormId": PLAYER["reference"]})]
    for field in ("session", "cached.incarnation", "cached.revision"):
        result["assert"].append({"path": field, "min": 1})
    for field in ("cached.day", "cached.nutritionDay"):
        result["assert"].append({"path": field, "min": minimum_day})
    result["assert"] += [{"path": "cached.reserve", "min": -1}, {"path": "cached.reserve", "max": 1}]
    for index in range(6):
        low = math.nextafter(0., math.inf) if sign == "positive" else -1
        high = math.nextafter(0., -math.inf) if sign == "negative" else 1
        result["assert"] += [{"path": f"cached.conditions.{index}", "min": low},
                             {"path": f"cached.conditions.{index}", "max": high}]
    return result


def storage(name, morph, positive):
    checks = equals({"actor.reference": PLAYER["reference"], "actor.base": PLAYER["base"], "actor.loaded3D": True})
    operator, threshold = (("min", math.nextafter(STOCK_MORPH_EPSILON, math.inf)) if positive else
                           ("max", math.nextafter(-STOCK_MORPH_EPSILON, -math.inf)))
    return step(name, "platform", {"operation": "world.read", "request": {
        "quantity": "body-morph-storage", "actor": deepcopy(PLAYER), "morph": morph, "key": "LivingPhysique.Morphs"}},
        checks + [("morph.value", operator, threshold)], timeout=30, poll=True)


def wait(action_id, hours=NATIVE_WAIT_HOURS):
    # Reuse the existing ordinary wait / independent-hour-clock contract; only
    # translate its operation-fragment spelling into a raw executor main step.
    legacy = native_wait(action_id, hours)
    checks = [(rule["field"], operator, value) for rule in legacy["assert"]
              for operator, value in rule.items() if operator != "field"]
    return step(legacy["name"], "platform", {"operation": legacy["operation"],
                "request": legacy["parameters"]["request"]}, checks, timeout=legacy["timeout"])


def build(cell, fixture, fixture_day):
    require(type(cell) is str and re.fullmatch(r"[A-Za-z0-9_]+", cell) and cell != "VRPlayroom01",
            "Declare the actual named dry trained-save cell")
    require(type(fixture) is dict and set(fixture) == {"saveStem", "essSha256", "skseSha256"} and
            type(fixture["saveStem"]) is str and re.fullmatch(r"[A-Za-z0-9_-]+", fixture["saveStem"]) and
            all(type(fixture[key]) is str and re.fullmatch(r"[0-9a-f]{64}", fixture[key])
                for key in ("essSha256", "skseSha256")), "Pin the exact owned post-exit dry trained ESS/SKSE pair")
    require(number(fixture_day, 0, 1e6), "Supply the native co-save inspector's effective dry save day")
    minimum_day = lambda completed: fixture_day + completed * (1 - NATIVE_WAIT_TOLERANCE_HOURS / 24)
    steps = [scene("sceneIdleStart"), dry("dryIdleStart"),
             step("maleHimboFixture", "platform", {"operation": "world.read", "request": {
                 "quantity": "actor-base-weight", "actor": deepcopy(PLAYER)}},
                 equals({"actor.reference": PLAYER["reference"], "actor.base": PLAYER["base"],
                         "actor.loaded3D": True, "actor.sex": "male"})),
             physiology("trainedPlayer", "positive", minimum_day=fixture_day),
             *(storage("trained-storage-"+morph, morph, True) for morph in WITNESSES),
             physiology("trainedAfterStoragePlayer", "positive", minimum_day=fixture_day)]
    for index, action_id in enumerate(WAIT_IDS, 1):
        steps += [scene(f"sceneBeforeIdleDay{index}"), dry(f"dryBeforeIdleDay{index}"), wait(action_id),
                  scene(f"sceneAfterIdleDay{index}"), dry(f"dryAfterIdleDay{index}"),
                  physiology(f"idleDay{index}Player", minimum_day=minimum_day(index))]
    steps += [physiology("idlePlayer", "negative", minimum_day=minimum_day(4)),
              *(storage("idle-storage-"+morph, morph, False) for morph in WITNESSES),
              physiology("idleAfterStoragePlayer", "negative", minimum_day=minimum_day(4)), scene("sceneIdleEnd"), dry("dryIdleEnd")]
    return {"schemaVersion": 1, "name": "LP stock HIMBO four-day idle from dry trained fixture", "cell": cell,
            "fixture": dict(fixture), "fixtureDay": fixture_day, "steps": steps}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--fixture", type=Path, required=True, help="JSON {cell,fixture,fixtureDay} for the exact owned dry trained save")
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    descriptor = json.loads(args.fixture.read_bytes())
    scenario = build(descriptor["cell"], descriptor["fixture"], descriptor["fixtureDay"])
    with args.output.open("x", encoding="utf-8") as output:
        output.write(json.dumps(scenario, indent=2, allow_nan=False)+"\n")


if __name__ == "__main__": main()
