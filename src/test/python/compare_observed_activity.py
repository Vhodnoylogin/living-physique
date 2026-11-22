"""Verify a single ordinary melee action and subsequent idle time on the observed calendar."""

import argparse
import json
import math
from pathlib import Path
import re
import subprocess

from build_checkpoint_steps import EPSILON, PLAYER
from build_player_activity_steps import HIT_MORPH, IDLE_MORPH, selector
from compare_live_meal import number, require, stationary_scenes, validate_checkpoint
from compare_player_activity_capture import observed_keyed_value, validate_attack
from compare_save_checkpoint import check_snapshot, digest, verify_pair
from live_modes.projection_oracle import REGIONS
from stock_pacing import exchange, read


MORPH_TOLERANCE = 2e-8
WAIT_DAY_TOLERANCE = 1e-4


def checkpoint(raw, label):
    # Live snapshots expose the committed state even while the next passive
    # capture is queued. Any work retained in the actual save is checked below.
    pending = raw.get("cached", {}).get("pendingCommands")
    require(type(pending) is int and pending >= 0, f"{label}: invalid pending command count")
    values = validate_checkpoint(raw, label, paused=False, pending_commands=pending)
    require(raw["admittedMeals"] == 0 and "lastAdmittedMeal" not in raw and raw["nutritionMode"] == 1 and
            values.get("nutritionSource") == 1 and values["baseFormId"] == PLAYER["base"] and
            type(values.get("revision")) is int and values["revision"] >= 0,
            f"{label}: expected the standalone player and a committed revision without meals")
    return values


def attack_witness(fixture, target, attack, require_engine_hit=False):
    combat = validate_attack(fixture, target, attack)
    matched = combat.get("matchedPlayerHitObserved")
    require(type(matched) is bool and matched == ("engineHit" in combat), "Inconsistent matched engine hit witness")
    if matched:
        details = combat["engineHit"]
        event = details.get("event", {})
        require(event.get("causeForm") == PLAYER["reference"] and event.get("targetForm") == combat["reference"] and
                event.get("sourceForm") == fixture["weapon"]["runtimeId"] and event.get("projectileForm") == "0x00000000" and
                type(event.get("flags")) is int and event["flags"] == 0 and
                all(event.get(flag) is False for flag in ("powerAttack", "sneakAttack", "bashAttack", "blocked")),
                "Matched engine event is a different action, weapon or target")
        require(re.fullmatch(r"[0-9a-f]{32}", details.get("captureId", "")) is not None and
                type(event.get("sequence")) is int and event["sequence"] > 0 and
                all(type(value) is int and value > 0 for value in (details.get("pulseStartQpc"), event.get("qpcTicks"),
                                                                details.get("closedQpc"), details.get("qpcFrequency"))) and
                details["pulseStartQpc"] <= event["qpcTicks"] <= details["closedQpc"],
                "Matched engine event lacks a valid capture interval")
    require(matched or not require_engine_hit, "The bounded engine hit capture was required by this case")
    return combat


def saved_player(decoded):
    require(decoded.get("contract") == "living_physique.cosave_inspection" and type(decoded.get("schemaVersion")) is int and
            decoded["schemaVersion"] == 1 and
            decoded.get("actorFormat") == "LPDF" and decoded.get("actorCodecVersion") == 2 and
            decoded.get("inboxVersion") == 3 and type(decoded.get("pendingReceipts")) is int and
            decoded["pendingReceipts"] == 0 and type(decoded.get("clockOffset")) in (int, float) and decoded["clockOffset"] == 0,
            "Expected the current owned co-save with an unre-based clock and no pending observations")
    players = [actor for actor in decoded["actors"] if actor["id"] == int(PLAYER["reference"], 16)]
    require(len(players) == 1 and players[0]["baseId"] == int(PLAYER["base"], 16) and
            players[0]["admissionActive"] is True and players[0]["active"] is True,
            "No unambiguous active player in the owned co-save")
    player = players[0]
    replay = player.get("playerReplay", {})
    committed = replay.get("state")
    origin = committed
    origin_day = player["day"]
    commands = []
    if player["pendingCommands"]:
        prefix = replay.get("pendingStandaloneAdvances")
        require(isinstance(prefix, dict) and isinstance(prefix.get("commands"), list) and
                len(prefix["commands"]) == player["pendingCommands"],
                "Saved queue contains work other than passive standalone advancement")
        commands = prefix["commands"]
        origin, origin_day = prefix["state"], commands[-1]["day"]
    require(all(isinstance(state, list) and len(state) == 192 for state in (committed, origin)),
            "Use the matching native co-save inspector with --player-replay")
    return player, origin, origin_day, commands


def assert_monotone_morph(config, morph, region):
    # These stock holdouts depend on a single athletic region. Passive decline
    # can then bound a stored contribution between observed numerical samples.
    himbo = next(profile for profile in config["profiles"] if profile["id"] == "himbo")
    matrices = himbo["matrices"]
    require(himbo["schema"] == 2 and all(row["output"] != morph for row in matrices["nutrition"]["rows"]),
            f"{morph} must have only an athletic contribution")
    rows = [row for row in matrices["athletic"]["rows"] if row["output"] == morph]
    require(len(rows) == 1 and set(rows[0].get("above", {})) == set(rows[0].get("below", {})) == {region} and
            rows[0]["above"][region] > 0 > rows[0]["below"][region], f"{morph} must depend monotonically on {region}")


def morph_interval(raw, first, last, name):
    value = observed_keyed_value(raw, name)
    upper, lower = first["morphs"][name], last["morphs"][name]
    require(lower - MORPH_TOLERANCE <= value <= upper + MORPH_TOLERANCE,
            f"{name}: keyed morph lies outside the native clock interval")
    return {"name": name, "observed": value, "nativeInterval": [lower, upper]}


def compare_idle(captures, restored, restored_state, config, replay, origin):
    grace, idle, after_morph = (checkpoint(captures[name], name) for name in ("grace", "idle", "afterIdleMorph"))
    require(all(captures[name]["session"] == captures["restored"]["session"] and
                state["incarnation"] == restored["incarnation"] for name, state in
                (("grace", grace), ("idle", idle), ("afterIdleMorph", after_morph))) and
            restored["revision"] < grace["revision"] < idle["revision"] <= after_morph["revision"],
            "Idle checkpoints need a single restored player with advancing revisions")
    clock = captures["idleClock"]
    clock_fields = ("beforeDaysPassed", "afterFirstDaysPassed", "beforeSecondDaysPassed", "afterDaysPassed", "afterIdleMorphDaysPassed")
    start, first_end, second_start, second_end, last_day = (clock.get(field) for field in clock_fields)
    waits = clock.get("waits")
    require(isinstance(waits, list) and len(waits) == 2 and
            all(wait.get("completed") is True and type(wait.get("hours")) is int and wait["hours"] == 24 for wait in waits),
            "Missing two completed ordinary 24-hour wait receipts")
    require(all(number(clock.get(key), 0, math.nextafter(float(2**63), 0.0)) for key in clock_fields) and
            restored["day"] <= restored_state["day"] <= start < first_end <= second_start < second_end <= last_day and
            first_end - start >= 1 - WAIT_DAY_TOLERANCE and second_end - second_start >= 1 - WAIT_DAY_TOLERANCE,
            "Independent game calendar does not bracket the two ordinary waits")
    # Queue publication and the first raw scene read after a wait can occur in
    # either order. Both must follow a game day of observed elapsed time.
    require(start + 1 - WAIT_DAY_TOLERANCE <= grace["day"] <= second_start and
            second_start + 1 - WAIT_DAY_TOLERANCE <= idle["day"] <= after_morph["day"] <= last_day,
            "Idle checkpoints lie outside the two observed wait intervals")
    expected_grace, expected_idle, expected_last = replay(*[{
        "op": "advance", "state": origin, "day": row["day"]} for row in (grace, idle, after_morph)])
    for observed, expected, label in ((grace, expected_grace, "first wait"), (idle, expected_idle, "second wait"),
                                      (after_morph, expected_last, "after idle morph")):
        check_snapshot(observed, expected, label)
    require(all(value < 0 for value in idle["conditions"]), "After ordinary idle time, all six regions must be below baseline")
    assert_monotone_morph(config, IDLE_MORPH, "legs")
    keyed = morph_interval(captures["idleMorph"], expected_grace, expected_last, IDLE_MORPH)
    require(keyed["observed"] < -config["settings"]["morphEpsilon"], "Idle morph did not cross the normal write threshold")
    return {"clock": clock, "firstWait": expected_grace, "secondWait": expected_idle, "ownedThigh": keyed}


def compare(fixture, captures, decoded, native, config, *, require_engine_hit=False):
    selector(fixture["target"])
    selector(fixture["weapon"], "WEAP")
    evidence = attack_witness(fixture, captures["target"], captures["attack"], require_engine_hit)
    labels = ("before", "hit", "restored", "afterRestoredMorph")
    before, hit, restored, last = (checkpoint(captures[label], label) for label in labels)
    b, h, r, a = (captures[label]["session"] for label in labels)
    load = captures["loadObservation"]["lifecycle"]
    require(b == h < r == a and before["incarnation"] == hit["incarnation"] < restored["incarnation"] == last["incarnation"] and
            before["revision"] < hit["revision"] and restored["revision"] <= last["revision"] and
            load.get("worldReady") is True and load.get("pidChanged") is False and load.get("generationChanged") is True and
            load.get("oldReferenceTagsInvalidated") is True and type(load.get("worldGeneration")) is int and
            load["worldGeneration"] > 0, "Expected a same-process owned load with a fresh actor cache")

    settings = config["settings"]
    require(settings["maleProfile"] == "himbo" and settings["nutrition"]["mode"] == "standalone" and
            settings["activities"]["melee"]["regions"].get("legs", 0) == 0 and
            settings["activities"]["melee"]["regions"].get("arms", 0) > 0,
            "Use the standalone HIMBO melee profile that leaves the legs untrained")

    player, origin, origin_day, commands = saved_player(decoded)
    region_rows = dict(zip(REGIONS, player["regions"], strict=True))
    start_day, attack_day = (region_rows[name]["lastActiveDay"] for name in ("legs", "arms"))
    scene_before, scene_after = (captures["scenes"][key] for key in ("beforeAttack", "afterAttack"))
    stationary_scenes(scene_before, scene_after)
    scene_days = [scene["daysPassed"] for scene in (scene_before, scene_after)]
    # The event uses LP's most recent clock sample. It can lag the raw scene
    # before the button press, but must follow our committed pre-attack cache.
    require(start_day <= before["day"] <= attack_day <= hit["day"] <= player["day"] <= origin_day <= restored["day"] <= last["day"] and
            before["day"] <= scene_days[0] <= scene_days[1] and attack_day <= scene_days[1],
            "Saved activity day lies outside the witnessed chronological bracket")

    base = {"schema": 1, "config": config, "profile": "himbo"}

    def replay(*requests):
        return exchange(native, [{**base, **request} for request in requests])

    initial, = replay({"op": "initial", "day": start_day})
    background = {"op": "advance", "state": initial["state"]}
    trained, expected_before, no_attack = replay(
        {"op": "activity", "activity": "melee", "units": 1, "day": attack_day, "state": initial["state"]},
        {**background, "day": before["day"]}, {**background, "day": attack_day})
    energy = trained["effects"]["nutrition"]["energyPortions"]
    reserve_cost = no_attack["nutrition"]["reserve"] - trained["nutrition"]["reserve"]
    require(all(condition == 0 for condition in before["conditions"]) and
            trained["regions"]["arms"]["condition"] > 0 and energy > 0 and reserve_cost > 2 * EPSILON,
            "Expected fresh neutral physiology and a measurable one-hit energy cost beyond passive loss")
    check_snapshot(before, expected_before, "before attack")
    expected_hit, expected_save = replay(*[{"op": "advance", "day": day, "state": trained["state"]}
                                           for day in (hit["day"], player["day"])])
    check_snapshot(hit, expected_hit, "after attack")
    check_snapshot({**player, "conditions": [region_rows[name]["condition"] for name in REGIONS]}, expected_save, "owned co-save")
    require(all(region_rows[name]["lastActiveDay"] == expected_save["regions"][name]["lastActiveDay"] and
                abs(region_rows[name]["dailyLoad"] - expected_save["regions"][name]["dailyLoad"]) <= 1e-12
                for name in REGIONS), "Owned co-save does not retain the single melee signature and quotas")

    expected_restored, expected_last = replay(*[{"op": "advance", "day": state["day"], "state": origin}
                                               for state in (restored, last)])
    check_snapshot(restored, expected_restored, "restored cache")
    check_snapshot(last, expected_last, "after restored morph")
    assert_monotone_morph(config, HIT_MORPH, "arms")
    arm = morph_interval(captures["restoredMorph"], expected_save, expected_last, HIT_MORPH)
    require(arm["nativeInterval"][0] > MORPH_TOLERANCE and arm["nativeInterval"][1] < settings["morphEpsilon"],
            "The forced restore interval no longer distinguishes the small positive arm morph")

    idle_fields = {"grace", "idle", "afterIdleMorph", "idleMorph", "idleClock"}
    idle = None
    if idle_fields & captures.keys():
        require(idle_fields <= captures.keys(), "Elapsed-idle evidence is incomplete")
        idle = compare_idle(captures, restored, last, config, replay, origin)
    return {"pass": True, "attack": evidence, "attackDay": attack_day, "sceneDays": scene_days,
            "freshStateDay": start_day, "nativeEnergyPortions": energy, "nativeTrainingReserveCost": reserve_cost,
            "savedDay": player["day"], "savedPassiveCommands": commands, "cachedHit": hit, "restored": restored,
            "restoredArmsFore": arm, "idle": idle,
            "scope": "Correlated owned co-save, ordinary action and numerical readbacks. Preserve the independent process, "
                     "world, equipment and input provenance. A keyed morph measures storage; appearance requires a separate capture."}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("native", "inspector", "resources", "fixture", "captures", "output"):
        parser.add_argument(f"--{name}", type=Path, required=True)
    parser.add_argument("--require-engine-hit", action="store_true", help="Require the extra matched engine hit witness")
    args = parser.parse_args()
    captures = read(args.captures)
    pair = captures["save"]
    root = args.captures.resolve().parent
    ess, skse = ((root / pair[name]).resolve() for name in ("ess", "skse"))
    settings = args.resources / "settings.json"
    profiles = sorted((args.resources / "profiles").glob("*.json"))
    paths = (args.native, args.inspector, args.fixture, args.captures, settings, *profiles, ess, skse)
    pins = {str(path.resolve()): digest(path) for path in paths}
    require(str(args.output.resolve()) not in pins, "The report cannot replace a pinned input")
    verify_pair(pair["saveReceipt"], ess, skse)
    decoded = subprocess.run([str(args.inspector.resolve()), str(skse), "--player-replay"],
                             capture_output=True, check=True, timeout=15)
    config = {"settings": read(settings), "profiles": [read(path) for path in profiles]}
    result = compare(read(args.fixture), captures, json.loads(decoded.stdout), [str(args.native.resolve())], config,
                     require_engine_hit=args.require_engine_hit)
    require(all(digest(Path(path)) == expected for path, expected in pins.items()), "An evidence input changed during replay")
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps({**result, "inputs": pins}, indent=2, allow_nan=False) + "\n", encoding="utf-8")


if __name__ == "__main__":
    main()
