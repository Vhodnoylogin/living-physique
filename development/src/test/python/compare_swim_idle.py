"""Replay four witnessed quiet waits from the exact trained, dry HIMBO co-save."""

from compare_live_meal import number, require
from compare_observed_activity import MAX_DAY, WAIT_DAY_TOLERANCE, checkpoint, saved_player
from compare_save_checkpoint import check_snapshot
from live_modes.projection_oracle import REGIONS
from stock_pacing import exchange
from swim_morph_storage import compare_storage


def check_saved_snapshot(player, expected):
    check_snapshot({**player, "conditions": [row["condition"] for row in player["regions"]]}, expected,
                   "trained dry save")
    for region, row in zip(REGIONS, player["regions"], strict=True):
        native_region = expected["regions"][region]
        require(row["lastActiveDay"] == native_region["lastActiveDay"] and
                abs(row["dailyLoad"] - native_region["dailyLoad"]) <= 1e-12,
                "The dry save includes different activity or daily loads")


def compare(capture, dry_decoded, native, config, *, swim_decoded=None):
    settings = config["settings"]
    require(settings["maleProfile"] == "himbo" and settings["nutrition"]["mode"] == "standalone",
            "Expected standalone HIMBO fixtures")
    common = {"schema": 1, "config": config, "profile": "himbo"}
    dry, origin, origin_day, _ = saved_player(dry_decoded)
    require(capture["fixtureDay"] == origin_day, "Authored fixture day differs from the original dry co-save")
    require(all(row["condition"] > 0 for row in dry["regions"]), "Dry save is not trained in all six regions")
    final_swim_day = None
    if swim_decoded is not None:
        swim, swim_origin, swim_end, _ = saved_player(swim_decoded)
        last_active_days = {row["lastActiveDay"] for row in swim["regions"]}
        require(dry_decoded.get("runtimeVersion") == swim_decoded.get("runtimeVersion") and
                dry["committedSequence"] >= swim["committedSequence"] and swim_end <= dry["day"] and
                len(last_active_days) == 1 and all(row["condition"] > 0 for row in swim["regions"]),
                "Expected a trained swim co-save before the separate dry co-save")
        final_swim_day, = last_active_days
        linked, = exchange(native, [{**common, "op": "advance", "state": swim_origin, "day": dry["day"]}])
        check_saved_snapshot(dry, linked)

    checkpoints = capture["players"]
    days = capture["calendarDays"]
    waits = capture["waits"]
    require(isinstance(waits, list) and len(waits) == 4 and len(checkpoints["waits"]) == 4 and len(days["waits"]) == 4,
            "Missing four independently observed waits and settled checkpoints")
    labels = ("trained", "trainedAfterStorage", "wait1", "wait2", "wait3", "wait4", "idle", "idleAfterStorage")
    raw = [checkpoints["trained"], checkpoints["trainedAfterStorage"], *checkpoints["waits"],
           checkpoints["idle"], checkpoints["idleAfterStorage"]]
    observed = [checkpoint(row, name) for row, name in zip(raw, labels, strict=True)]
    times = [row["day"] for row in observed]
    revisions = [row["revision"] for row in observed]
    require(len({row["session"] for row in raw}) == len({row["incarnation"] for row in observed}) == 1 and
            times == sorted(times) and revisions == sorted(revisions) and
            all(revisions[index] > revisions[index - 1] for index in range(2, 6)),
            "Waits must advance the same loaded LP actor")

    all_scene_days = [days["start"], *(day for pair in days["waits"] for day in pair), days["end"]]
    require(all(number(day, 0, MAX_DAY) for day in all_scene_days) and all_scene_days == sorted(all_scene_days) and
            origin_day <= times[0] <= times[1] <= days["waits"][0][0] and times[-1] <= days["end"],
            "Dry co-save, LP cache and observed game clock disagree")
    elapsed_days = []
    previous_end = None
    for index, (wait, scene_pair) in enumerate(zip(waits, days["waits"], strict=True)):
        before, after = wait["before"], wait["after"]
        start, end = before["daysPassed"], after["daysPassed"]
        require(scene_pair[0] <= start < end <= scene_pair[1] and
                (previous_end is None or previous_end < before["requestedAtMonotonic"]),
                "A wait escaped its ordered scene bracket")
        elapsed = end - start
        require(abs(24 * elapsed - 24) <= wait["toleranceGameHours"], "Expected 24 observed game hours for each wait")
        later_day = days["waits"][index + 1][0] if index < 3 else days["end"]
        require(scene_pair[0] + elapsed - WAIT_DAY_TOLERANCE <= times[index + 2] <= later_day,
                "Settled LP checkpoint did not cover the independently witnessed wait")
        previous_end = after["receivedAtMonotonic"]
        elapsed_days.append(elapsed)

    native_states = exchange(native, [{**common, "op": "advance", "state": origin, "day": day} for day in times])
    for label, live, projected in zip(labels, observed, native_states, strict=True):
        check_snapshot(live, projected, label)
    require(all(value > 0 for row in observed[:2] for value in row["conditions"]) and
            all(value < 0 for row in observed[-2:] for value in row["conditions"]),
            "Ordinary elapsed idle time did not take all six regions below baseline")
    epsilon = settings["morphEpsilon"]
    return {
        "pass": True, "profile": "himbo", "finalSwimDay": final_swim_day,
        "nativeWaitElapsedDays": elapsed_days, "observedCheckpointDays": dict(zip(labels, times, strict=True)),
        "trainedConditions": dict(zip(REGIONS, observed[0]["conditions"], strict=True)),
        "idleConditions": dict(zip(REGIONS, observed[-1]["conditions"], strict=True)),
        "trainedRaceMenuStorage": compare_storage(capture["trainedStorage"], native_states[1]["morphs"], epsilon, sign=1),
        "idleRaceMenuStorage": compare_storage(capture["idleStorage"], native_states[-1]["morphs"], epsilon, sign=-1),
        "scope": "Native replay of cache and RaceMenu storage across four observed quiet waits. Optional swim co-save "
                 "comparison checks numerical continuity. The ordinary water exit and visible geometry require their own evidence.",
    }
