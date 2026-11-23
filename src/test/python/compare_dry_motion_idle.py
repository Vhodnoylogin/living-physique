"""Compare committed leg loading and three ordinary idle waits against native LP."""

from build_checkpoint_steps import EPSILON
from compare_live_meal import number, require, stationary_scenes
from compare_observed_activity import (MORPH_TOLERANCE, WAIT_DAY_TOLERANCE, assert_monotone_morph,
                                       checkpoint, saved_player)
from compare_player_activity_capture import observed_keyed_value
from compare_save_checkpoint import check_snapshot
from compare_swim_idle import check_saved_snapshot
from live_modes.projection_oracle import REGIONS
from stock_pacing import exchange
from swim_idle_wait_evidence import HOURS, MAX_MONOTONIC, TOLERANCE_GAME_HOURS, same


WAIT_NUMBERS = (1, 2, 3)
MORPHS = ("LegsThigh", "LegsCalfSize")
LEG_INDEX = REGIONS.index("legs")
IDLE_LEG_MAXIMUM = -.05
IDLE_MORPH_MAXIMUM = -.004
PLAYER_STEPS = ("baseline-player", "trained-player", *(f"idle-day-{i}-player" for i in WAIT_NUMBERS),
                "idle-after-morph-player")
SCENE_STEPS = ("baseline-scene", "trained-scene", "pre-idle-scene", *(
    f"idle-day-{i}-{point}-scene" for i in WAIT_NUMBERS for point in ("before", "after")), "final-idle-scene")


def verify_wait_brackets(waits, scenes, players):
    require(type(waits) is list and len(waits) == len(WAIT_NUMBERS), "Expected three original dry 24-hour waits")
    require(all(type(wait.get("actionId")) is str and wait["actionId"] and type(wait.get("commandId")) is str
                and wait["commandId"] for wait in waits) and
            all(len({wait[key] for wait in waits}) == len(waits) for key in ("actionId", "commandId")),
            "Original idle waits must have three distinct action and command identities")
    world = waits[0].get("world")
    require(type(world) is dict and bool(world) and all(same(wait.get("world"), world) for wait in waits),
            "Dry idle waits must use the same owned process and world")
    cell = scenes["pre-idle-scene"]["cell"]["formId"]
    previous_end = None
    elapsed_days = []
    for index, wait in zip(WAIT_NUMBERS, waits, strict=True):
        before_scene, after_scene = (scenes[f"idle-day-{index}-{point}-scene"]["daysPassed"] for point in ("before", "after"))
        start, end = wait.get("startDay"), wait.get("endDay")
        require(wait.get("cellFormId") == cell and number(start, before_scene, after_scene) and
                number(end, start, after_scene) and start < end, "Dry wait escaped its original scene clock bracket")
        before, after = wait.get("beforeRequestedAtMonotonic"), wait.get("afterReceivedAtMonotonic")
        require(number(before, 0, MAX_MONOTONIC) and number(after, before, MAX_MONOTONIC) and before < after and
                (previous_end is None or previous_end < before), "Dry wait receipt time overlaps an earlier wait")
        previous_end = after
        elapsed = (end - start) * 24
        hours = wait.get("elapsedGameHours")
        require(abs(elapsed - HOURS) <= TOLERANCE_GAME_HOURS and number(hours, 0, 2 * HOURS) and
                abs(hours - elapsed) <= 1e-9, "Dry idle wait did not observe 24 game hours")

        following_scene = f"idle-day-{index + 1}-before-scene" if index < len(waits) else "final-idle-scene"
        actual_day = players[f"idle-day-{index}-player"]["day"]
        # The after-wait scene and the committed LP read can straddle one another
        # within the observed interval. The independently timed wait sets the lower bound.
        require(end - WAIT_DAY_TOLERANCE <= actual_day <= scenes[following_scene]["daysPassed"],
                "Committed LP checkpoint did not cover its original observed wait")
        elapsed_days.append(end - start)
    return elapsed_days


def compare(observations, decoded, waits, native, config, morph_rows):
    settings = config["settings"]
    require(settings["maleProfile"] == "himbo" and settings["nutrition"]["mode"] == "standalone",
            "Dry motion and idle comparison requires standalone HIMBO settings")
    epsilon = settings.get("morphEpsilon")
    require(number(epsilon, 0, 1) and epsilon > 0, "Expected a valid RaceMenu application deadband")
    players = {name: checkpoint(observations[name], name) for name in PLAYER_STEPS}
    scenes = {name: observations[name]["scene"] for name in SCENE_STEPS}
    for scene in scenes.values():
        stationary_scenes(scene, scene)
    require(scenes["baseline-scene"]["cell"]["formId"] == scenes["trained-scene"]["cell"]["formId"],
            "Dry movement changed the gameplay cell")
    for name in SCENE_STEPS[2:]:
        stationary_scenes(scenes["trained-scene"], scenes[name])
    scene_days = [scene["daysPassed"] for scene in scenes.values()]
    require(scene_days == sorted(scene_days), "Original dry scene clocks are out of order")

    baseline, trained = (players[name] for name in PLAYER_STEPS[:2])
    before_morph, after_morph = (players[name] for name in PLAYER_STEPS[-2:])
    days = [player["day"] for player in players.values()]
    revisions = [player["revision"] for player in players.values()]
    require(len({observations[name]["session"] for name in PLAYER_STEPS}) == 1 and
            len({player["incarnation"] for player in players.values()}) == 1 and
            days == sorted(days) and all(a < b for a, b in zip(revisions[:4], revisions[1:5], strict=True)) and
            revisions[-2] <= revisions[-1], "Dry motion and idle did not advance one original LP player cache")
    require(all(value == 0 for value in baseline["conditions"]), "Dry motion requires a neutral pre-movement muscle baseline")
    require(trained["conditions"][LEG_INDEX] > EPSILON, "Dry motion needs a positive committed leg change")
    require(scenes["baseline-scene"]["daysPassed"] <= trained["day"] and
            after_morph["day"] <= scenes["final-idle-scene"]["daysPassed"], "LP endpoints escaped the independent game calendar")
    elapsed_days = verify_wait_brackets(waits, scenes, players)

    player, origin, origin_day, pending = saved_player(decoded)
    committed = player["playerReplay"]["state"]
    common = {"schema": 1, "config": config, "profile": "himbo"}
    expected, = exchange(native, [{**common, "op": "evaluate", "state": committed}])
    check_saved_snapshot(player, expected)
    legs = expected["regions"]["legs"]
    require(trained["day"] <= player["day"] <= origin_day <= scenes["pre-idle-scene"]["daysPassed"] and
            max(baseline["day"], scenes["baseline-scene"]["daysPassed"]) <= legs["lastActiveDay"] <= trained["day"],
            "Trained co-save does not bind the original movement and pre-idle calendar")
    require(legs["dailyLoad"] > 0 and legs["condition"] > EPSILON and
            abs(legs["condition"] - trained["conditions"][LEG_INDEX]) <= EPSILON,
            "Exact saved leg load and condition do not confirm the committed gain")
    if trained["day"] == player["day"]:
        check_snapshot(trained, expected, "trained player and co-save")

    final_names = PLAYER_STEPS[2:]
    projected = exchange(native, [{**common, "op": "advance", "state": origin, "day": players[name]["day"]}
                                  for name in final_names])
    for name, target in zip(final_names, projected, strict=True):
        check_snapshot(players[name], target, name)
    require(all(value < 0 for player in (before_morph, after_morph) for value in player["conditions"]),
            "Ordinary idle time did not lower all regions below the neutral baseline")
    require(all(player["conditions"][LEG_INDEX] <= IDLE_LEG_MAXIMUM for player in (before_morph, after_morph)),
            "Final committed leg condition did not reach the three-day idle cutoff")

    require(type(morph_rows) is dict and set(morph_rows) == set(MORPHS), "Expected the two original leg morph storage reads")
    keyed = {}
    for name in MORPHS:
        assert_monotone_morph(config, name, "legs")
        upper = projected[-2]["morphs"][name]
        lower = projected[-1]["morphs"][name]
        value = observed_keyed_value(morph_rows[name], name)
        require(lower <= upper <= IDLE_MORPH_MAXIMUM and upper < -epsilon and
                value <= IDLE_MORPH_MAXIMUM and value < -epsilon,
                f"{name} did not reach the three-day negative storage cutoff beyond the application deadband")
        # A previously written value can lag a monotonically decreasing target
        # by one normal deadband. It cannot be more negative than the later target.
        require(lower - MORPH_TOLERANCE <= value <= upper + epsilon + MORPH_TOLERANCE,
                f"{name} keyed morph lies outside the passive native interval and deadband")
        keyed[name] = {"observed": value, "nativeInterval": [lower, upper], "deadband": epsilon}
    return {"pass": True, "profile": "himbo", "nativeWaitElapsedDays": elapsed_days,
            "observedCheckpointDays": dict(zip(PLAYER_STEPS, days, strict=True)),
            "trainedLeg": {"coSaveDailyLoad": legs["dailyLoad"], "coSaveCondition": legs["condition"],
                           "committedCondition": trained["conditions"][LEG_INDEX], "lastActiveDay": legs["lastActiveDay"]},
            "coSave": {"committedDay": player["day"], "effectiveDay": origin_day, "pendingPassiveCommands": len(pending)},
            "idleConditions": dict(zip(REGIONS, after_morph["conditions"], strict=True)), "idleRaceMenuStorage": keyed,
            "scope": "Native leg loading, passive physiology and keyed RaceMenu storage. Input duration, gait and visible geometry need separate evidence."}
