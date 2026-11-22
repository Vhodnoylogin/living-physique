"""Bind an ordinary Survival meal to the samples in two owned co-saves."""

import json
import math
from pathlib import Path
import subprocess

from compare_live_meal import number, require, validate_checkpoint
from compare_save_checkpoint import digest, verify_pair
from live_modes.projection_oracle import REGIONS
from stock_pacing import exchange


TOLERANCE = 1e-6
MAX_DAY = math.nextafter(float(2**63), 0.0)


def portable(state):
    return isinstance(state, list) and len(state) == 192 and all(
        type(value) is int and 0 <= value <= 255 for value in state)


def saved_player(decoded, threshold, label):
    # The passive comparator shares this validation. Import at call time because
    # it also uses the meal capture's official Survival normalization.
    from compare_passive_survival import held_sample

    require(decoded.get("contract") == "living_physique.cosave_inspection" and
            type(decoded.get("schemaVersion")) is int and decoded["schemaVersion"] == 1 and
            decoded.get("actorFormat") == "LPDF" and decoded.get("actorCodecVersion") == 2 and
            decoded.get("inboxVersion") == 3 and type(decoded.get("pendingReceipts")) is int and
            decoded["pendingReceipts"] == 0 and number(decoded.get("clockOffset"), 0, 0) and
            type(decoded.get("runtimeVersion")) is int and decoded["runtimeVersion"] > 0,
            f"{label}: expected a current owned co-save without raw receipts or rebased offset")
    players = [actor for actor in decoded["actors"] if actor["id"] == 0x14]
    require(len(players) == 1, f"{label}: expected exactly one player record")
    player = players[0]
    pending = player.get("pendingCommands")
    require(player.get("active") is True and player.get("admissionActive") is True and
            type(player.get("baseId")) is int and 0 < player["baseId"] <= 0xFFFFFFFF and
            type(pending) is int and pending >= 0 and type(player.get("committedSequence")) is int and
            player["committedSequence"] >= 0 and number(player.get("day"), 0, MAX_DAY) and
            player.get("nutritionDay") == player["day"], f"{label}: invalid active player checkpoint")
    replay = player.get("playerReplay", {})
    require(portable(replay.get("state")), f"{label}: use the co-save inspector with --player-replay")
    sample = held_sample(replay.get("heldSurvival"), label)
    require(sample["wellFedThreshold"] == threshold, f"{label}: saved Survival calibration changed")
    prefix = replay.get("pendingAdvances")
    if not pending:
        require(prefix is None, f"{label}: unexpected passive prefix")
        return player, replay["state"], sample, []

    require(isinstance(prefix, dict) and portable(prefix.get("state")) and
            isinstance(prefix.get("commands"), list) and len(prefix["commands"]) == pending,
            f"{label}: pending commands are not an exact passive Survival prefix")
    day = player["day"]
    for command in prefix["commands"]:
        require(number(command.get("day"), day, MAX_DAY), f"{label}: queued advance moved backwards")
        day = command["day"]
        sample = held_sample(command.get("survival"), f"{label} queued advance")
        require(sample["wellFedThreshold"] == threshold, f"{label}: queued Survival calibration changed")
    require(sample == prefix.get("heldSurvival"), f"{label}: folded prefix has a different held sample")
    return player, prefix["state"], sample, prefix["commands"]


def match_cache(cached, result, label):
    require(result["nutrition"]["source"] == "survival" and
            cached["day"] == result["day"] and cached["nutritionDay"] == result["nutrition"]["day"] and
            cached["reserve"] == result["nutrition"]["reserve"] and
            cached["conditions"] == [result["regions"][region]["condition"] for region in REGIONS],
            f"{label}: paused cache differs from the exact native replay")


def compare_exact(before, after, admitted, saved_before, saved_after, native, config, profile):
    """Compare decoded saves after the caller has verified Inventory input and clocks."""
    from compare_passive_survival import held_sample
    from compare_survival_capture import official

    start = validate_checkpoint(before, "before meal", paused=True)
    end = validate_checkpoint(after, "after meal", paused=True)
    require(before["nutritionMode"] == after["nutritionMode"] == 2 and
            start.get("nutritionSource") == end.get("nutritionSource") == 2 and
            config["settings"]["nutrition"]["mode"] == "survival",
            "Exact meal replay requires the observed and configured Survival mode")
    meal = after.get("lastAdmittedMeal", {})
    day = end["day"]
    require(before["session"] == after["session"] and
            all(start[key] == end[key] for key in ("incarnation", "baseFormId")) and
            after["admittedMeals"] == before["admittedMeals"] + 1 and
            start["day"] <= day and meal.get("day") == day and meal.get("survival") == admitted,
            "Exact replay needs one identified meal in the same paused player session")
    admitted = held_sample(admitted, "admitted meal")
    first_official = official(before, "before meal")
    later_official = official(after, "after meal")
    threshold = admitted["wellFedThreshold"]
    require(first_official["wellFedThreshold"] == later_official["wellFedThreshold"] == threshold and
            all(first_official["raw"][key] == later_official["raw"][key] for key in ("maximum", "stage1")),
            "Official Survival calibration changed during the meal")
    latest = {**admitted, "hunger": later_official["hunger"]}
    origin, state, held, prefix = saved_player(saved_before, threshold, "before meal save")
    successor, _, _, trailing_prefix = saved_player(saved_after, threshold, "after meal save")
    require(saved_before["runtimeVersion"] == saved_after["runtimeVersion"] and
            origin["baseId"] == successor["baseId"] == int(start["baseFormId"], 16),
            "Co-saves differ in runtime or player identity")
    commits = successor["committedSequence"] - origin["committedSequence"] - len(prefix)
    meal_only = commits == 1 and successor["day"] == day
    later_advance = commits == 2 and successor["day"] > day
    require(meal_only or later_advance,
            "Co-saves must isolate the meal and at most one strictly later passive advance")
    after_replay = successor["playerReplay"]
    if meal_only:
        require(after_replay["heldSurvival"] == admitted,
                "After-meal co-save held a different sample than the admitted meal")

    base = {"schema": 1, "config": config, "profile": profile}
    previous, description = exchange(native, [
        {**base, "op": "evaluate", "state": state, "survival": held}, {**base, "op": "describe"}])
    match_cache(start, previous, "before meal")
    passive, using_admitted, using_latest = exchange(native, [
        {**base, "op": "advance", "day": day, "state": state, "survival": sample}
        for sample in (held, admitted, latest)])
    feed = {**base, "op": "feed", "day": day, "state": passive["state"],
            "portions": description["nutrition"]["foodPortion"], "survival": admitted}
    feeds = [feed]
    if threshold > 0:
        opposite_hunger = threshold if admitted["hunger"] < threshold else 0.
        feeds.append({**feed, "survival": {**admitted, "hunger": opposite_hunger}})
    fed, *opposite = exchange(native, feeds)
    match_cache(end, fed, "after meal")
    saved_result = fed
    if later_advance:
        saved_result, = exchange(native, [
            {**base, "op": "advance", "day": successor["day"], "state": fed["state"], "survival": admitted}])
    require(saved_result["state"] == after_replay["state"],
            "After-meal co-save differs from the full native replay")
    prior_reserve = passive["nutrition"]["reserve"]
    if_admitted = using_admitted["nutrition"]["reserve"]
    if_latest = using_latest["nutrition"]["reserve"]
    if_opposite = opposite[0]["nutrition"]["reserve"] if opposite else None
    return {"pass": True, "case": "exact-meal-with-later-advance" if later_advance else "exact-meal",
            "mealDay": day, "elapsedGameDaysBeforeMeal": day - start["day"],
            "heldSurvival": held, "admittedSurvival": admitted, "latestSurvival": latest,
            "beforeMealReserve": start["reserve"], "reserveAfterElapsedTime": prior_reserve,
            "afterMealReserve": end["reserve"], "mealReserveCredit": end["reserve"] - prior_reserve,
            "reserveIfAdmittedUsedForAdvance": if_admitted, "reserveIfLatestUsedForAdvance": if_latest,
            "reserveIfOppositeMealBand": if_opposite,
            "gateDistinguished": if_opposite is not None and abs(end["reserve"] - if_opposite) > TOLERANCE,
            "distinguishesHeldFromAdmittedSample": abs(prior_reserve - if_admitted) > TOLERANCE,
            "distinguishesHeldFromLatestSample": abs(prior_reserve - if_latest) > TOLERANCE,
            "savedClockOffset": saved_before["clockOffset"],
            "beforeQueuedAdvances": prefix, "afterQueuedAdvances": trailing_prefix,
            "committedCommandsAfterBeforePrefix": commits,
            "scope": "Exact numeric co-save replay. Keep the independent owned process, world, stationary, "
                     "menu and input evidence with this result."}


def compare_owned(before, after, admitted, captures, inspector, native, config, profile, *, capture_root=None):
    """Verify paired file receipts and compare the resulting player checkpoints."""
    root = Path(capture_root) if capture_root is not None else Path.cwd()
    inspector = Path(inspector).resolve()
    tools = (inspector, Path(native[0]).resolve())
    paths = {key: tuple((root / captures[key][field]).resolve() for field in ("ess", "skse"))
             for key in ("before", "after")}
    require(all(not first.samefile(second) for first, second in zip(paths["before"], paths["after"], strict=True)),
            "Use two distinct owned save pairs")
    inputs = {str(path): digest(path) for path in (*tools, *paths["before"], *paths["after"])}
    decoded = {}
    for key, pair in paths.items():
        verify_pair(captures[key]["saveReceipt"], *pair)
        process = subprocess.run([str(inspector), str(pair[1]), "--player-replay"],
                                 capture_output=True, check=True, timeout=15)
        decoded[key] = json.loads(process.stdout)
    result = compare_exact(before, after, admitted, decoded["before"], decoded["after"], native, config, profile)
    require(all(digest(Path(path)) == expected for path, expected in inputs.items()),
            "A pinned co-save replay input changed during the comparison")
    return {**result, "inputs": inputs}
