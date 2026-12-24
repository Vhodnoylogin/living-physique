"""Compare raw ordinary-attack, save/restore and idle evidence with native LP.

restoredMorph/idleMorph retain the complete platform tool row from steps.jsonl.
The provider returns only morph.value, so its original request identifies the
quantity, actor, morph name and ownership key being compared.
"""

import argparse
import json
from pathlib import Path
import re

from build_checkpoint_steps import EPSILON, PLAYER
from build_player_activity_steps import HIT_MORPH, IDLE_MORPH, native_outcomes
from compare_live_meal import number, require, validate_checkpoint
from live_modes.projection_oracle import REGIONS
from stock_pacing import pin, read


def checkpoint(raw, stage, expected):
    state = validate_checkpoint(raw, stage, paused=False)
    require(raw["admittedMeals"] == 0 and type(raw["nutritionMode"]) is int and raw["nutritionMode"] == 1 and
            type(state.get("nutritionSource")) is int and state["nutritionSource"] == 1 and
            state["baseFormId"] == PLAYER["base"] and state["day"] == expected["day"],
            f"{stage}: wrong actor, exact frozen calendar or standalone activity precondition")
    require(type(state.get("revision")) is int and state["revision"] >= 0, f"{stage}: missing LP cache revision")
    exact = [expected["regions"][region]["condition"] for region in REGIONS]
    require(all(abs(observed - predicted) <= EPSILON for observed, predicted in zip(state["conditions"], exact)) and
            abs(state["reserve"] - expected["nutrition"]["reserve"]) <= EPSILON,
            f"{stage}: conditions or reserve differ from the native replay")
    return {name: state[name] for name in ("day", "incarnation", "revision", "conditions", "reserve")}


def validate_attack(fixture, target, attack):
    created, observed = target["fixture"], attack["combat"]
    reference = created.get("reference")
    require(target["gameplay"].get("completed") is True and created.get("created") is True and
            created.get("base") == fixture["target"]["runtimeId"] and
            isinstance(reference, str) and re.fullmatch(r"0xFF[0-9A-F]{6}", reference) and
            reference == observed.get("reference"),
            "Attack target does not match the observed owned dynamic fixture")
    require(attack["gameplay"].get("completed") is True and attack["gameplay"].get("action") == "attack" and
            type(observed.get("attackInputs")) is int and observed["attackInputs"] == 1 and
            observed.get("targetAlive") is True and observed.get("stableHealthBeforeInputSeconds") == .2,
            "Missing bounded ordinary attack witness")
    before, after, delta = (observed.get(key) for key in ("healthBeforePoints", "healthAfterPoints", "healthDeltaPoints"))
    require(number(before, 999, 1001) and number(after, 1, before) and number(delta, -1000, -.001) and
            abs((after - before) - delta) <= EPSILON, "Attack receipt has inconsistent witnessed target health")
    return observed


def observed_keyed_value(raw, name, identity=PLAYER):
    require(isinstance(raw, dict) and raw.get("kind") == "tool" and raw.get("tool") == "platform",
            "Owned morph evidence needs the complete platform tool row, including its original request")
    args = raw.get("args", {})
    require(isinstance(args, dict) and args.get("operation") == "world.read" and
            args.get("request") == {"quantity": "body-morph-storage", "actor": identity,
                                    "morph": name, "key": "LivingPhysique.Morphs"},
            "Owned morph evidence requested a different quantity, actor, morph or ownership key")
    result = raw.get("result", {})
    require(isinstance(result, dict) and isinstance(result.get("actor"), dict) and
            isinstance(result.get("morph"), dict), "Owned morph provider result is unavailable")
    actor, morph = result["actor"], result["morph"]
    require(actor.get("reference") == identity["reference"] and actor.get("base") == identity["base"] and
            actor.get("loaded3D") is True and number(morph.get("value"), -1, 1), "Owned keyed morph is unavailable")
    return morph["value"]


def keyed_value(raw, expected, name):
    value = observed_keyed_value(raw, name)
    require(abs(value - expected) <= 2e-8, "Owned keyed morph differs from native replay")
    return value


def compare(fixture, outcomes, captures):
    attack = validate_attack(fixture, captures["target"], captures["attack"])
    before = checkpoint(captures["before"], "before attack", outcomes["initial"])
    hit = checkpoint(captures["hit"], "after attack", outcomes["hit"])
    restored = checkpoint(captures["restored"], "after save and reload", outcomes["hit"])
    require(captures["before"]["session"] == captures["hit"]["session"] < captures["restored"]["session"] and
            before["incarnation"] == hit["incarnation"] < restored["incarnation"] and
            before["revision"] < hit["revision"],
            "Expected a newer committed state in the same world followed by a new LP load session")
    arm = keyed_value(captures["restoredMorph"], outcomes["hit"]["morphs"][HIT_MORPH], HIT_MORPH)
    report = {"attack": attack, "before": before, "hit": hit, "restored": restored,
              "restoredArmsFore": arm, "idle": None,
              "scope": "Correlation of exact target health, one native input and native LP replay. "
                       "The attack receipt may omit a matched engine hit event."}
    idle_fields = {"grace", "idle", "idleMorph", "idleClock"}
    if idle_fields & captures.keys():
        require(idle_fields <= captures.keys(), "Elapsed-idle evidence is incomplete")
        grace = checkpoint(captures["grace"], "after first gameplay wait", outcomes["grace"])
        elapsed = checkpoint(captures["idle"], "after gameplay wait", outcomes["idle"])
        clock = captures["idleClock"]
        require(all(number(clock.get(field), stage["day"], stage["day"]) for field, stage in
                    (("beforeDaysPassed", restored), ("afterFirstDaysPassed", grace),
                     ("afterDaysPassed", elapsed))),
                "Independent engine clock does not confirm the LP idle interval")
        waits = clock.get("waits")
        require(isinstance(waits, list) and len(waits) == 2 and
                all(isinstance(result, dict) and result.get("completed") is True and
                    type(result.get("hours")) is int and result["hours"] == 24
                    for result in waits), "Missing two completed engine wait receipts")
        require(captures["idle"]["session"] == captures["grace"]["session"] == captures["restored"]["session"] and
                elapsed["incarnation"] == grace["incarnation"] == restored["incarnation"] and
                elapsed["revision"] > grace["revision"] > restored["revision"],
                "Idle checkpoint must follow the restored actor in the same session")
        thigh = keyed_value(captures["idleMorph"], outcomes["idle"]["morphs"][IDLE_MORPH], IDLE_MORPH)
        report["idle"] = {"clock": clock, "gracePhysiology": grace, "physiology": elapsed, "ownedLegsThigh": thigh}
    return report


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("native", "resources", "fixture", "captures", "output"):
        parser.add_argument(f"--{name}", type=Path, required=True)
    args = parser.parse_args()
    fixture = read(args.fixture)
    settings = args.resources / "settings.json"
    profiles = sorted((args.resources / "profiles").glob("*.json"))
    paths = (args.native, args.fixture, args.captures, settings, *profiles)
    inputs = [pin(path) for path in paths]
    outcomes = native_outcomes([str(args.native.resolve())],
                               {"settings": read(settings), "profiles": [read(path) for path in profiles]},
                               fixture["day"])
    report = compare(fixture, outcomes, read(args.captures))
    require(inputs == [pin(path) for path in paths], "An evidence input changed during replay")
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps({**report, "inputs": inputs}, indent=2, allow_nan=False) + "\n",
                           encoding="utf-8")


if __name__ == "__main__":
    main()
