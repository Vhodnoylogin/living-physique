"""Bind an ordinary Survival meal to the samples in two owned co-saves."""

import json
import math
from pathlib import Path
import subprocess

from compare_live_meal import number, require, stationary_scenes, validate_checkpoint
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


def owned_reload(capture, save):
    """Bind the executor's actual same-process transition to the verified file pair."""
    tag = "survival-after"
    transition = capture["transition"]
    lifecycle = capture["lifecycle"]["lifecycle"]
    intent = transition["loadIntent"]
    game = transition["beforeGame"]
    events = transition["events"]
    phases = [row["data"].get("event", row["data"].get("type")) for row in events if row.get("topic") == "lifecycle"]
    require(transition.get("completed") is True and transition.get("saveTag") == intent.get("saveTag") == tag and
            type(game.get("pid")) is int and game["pid"] > 0 and game == transition["afterGame"] == intent["game"] and
            len(events) == 2 and phases == ["preLoadGame", "postLoadGame"] and
            intent.get("requestAttempted") is True and intent.get("acknowledged") is True and
            intent["receipt"].get("queued") is True and intent["receipt"].get("name") == intent.get("stem") == save["stem"] and
            all(intent["files"][ext].get("sha256") == save[f"{ext}Sha256"] for ext in ("ess", "skse")),
            "Owned load transition did not identify the exact after-meal save pair and process")
    generation = lifecycle.get("worldGeneration")
    require(lifecycle.get("worldReady") is True and lifecycle.get("pidChanged") is False and
            lifecycle.get("generationChanged") is True and lifecycle.get("oldReferenceTagsInvalidated") is True and
            type(generation) is int and generation > 0 and generation == transition["worldGeneration"],
            "Missing ready-world after-meal load lifecycle receipt")
    return generation


def compare_reload(closed, capture, saved_after, save, native, config, profile, item):
    """Compare the first settled post-load player to the already verified after-meal save."""
    from compare_survival_capture import official

    generation = owned_reload(capture, save)
    restored = capture["player"]
    pending = closed.get("cached", {}).get("pendingCommands")
    require(type(pending) is int and pending >= 0, "Invalid prior committed cache")
    previous = validate_checkpoint(closed, "before reload", paused=False, pending_commands=pending)
    current = validate_checkpoint(restored, "after reload", paused=False)
    require(closed["nutritionMode"] == restored["nutritionMode"] == 2 and config["settings"]["nutrition"]["mode"] == "survival" and
            previous.get("nutritionSource") == current.get("nutritionSource") == 2 and previous["baseFormId"] == current["baseFormId"] and
            closed["session"] < restored["session"] and previous["incarnation"] < current["incarnation"] and
            closed["admittedMeals"] == 1 and restored["admittedMeals"] == 0 and "lastAdmittedMeal" not in restored,
            "Reload must replace the player session without admitting the meal again")
    menu = capture["inventory"]["menu"]
    food = menu["item"]
    require(menu.get("open") is False and menu.get("worldPaused") is False and
            food.get("formId") == item and food.get("ownerFormId") == "0x00000014" and
            type(food.get("count")) is int and food["count"] == 0,
            "The exact consumed item was not observed absent after load")
    old_globals, new_globals = official(closed, "before reload"), official(restored, "after reload")
    require(all(old_globals["raw"][field] == new_globals["raw"][field] for field in ("maximum", "stage1")),
            "Official Survival calibration changed after reload")
    player, origin, held, commands = saved_player(saved_after, new_globals["wellFedThreshold"], "loaded after-meal save")
    require(player["baseId"] == int(current["baseFormId"], 16), "Reloaded player differs from the selected co-save")
    origin_day = commands[-1]["day"] if commands else player["day"]
    scenes = capture["scenes"]
    pre_load, first, last = (scenes[key] for key in ("preLoad", "restoredBefore", "restoredAfter"))
    stationary_scenes(first, last)
    require(pre_load.get("playerLoaded") is True and pre_load["cell"]["formId"] == first["cell"]["formId"] and
            number(pre_load.get("daysPassed"), max(origin_day, previous["day"]), MAX_DAY) and
            origin_day <= first["daysPassed"] <= last["daysPassed"] and origin_day <= current["day"] <= last["daysPassed"],
            "Saved passive prefix or restored cache lies outside the independent game calendar")

    base = {"schema": 1, "config": config, "profile": profile}
    fresh, = exchange(native, [{**base, "op": "initial", "day": player["day"]}])
    low, high, using_held, fresh_low, fresh_high = exchange(native, [
        {**base, "op": "advance", "state": state, "day": current["day"], "survival": {**held, "hunger": hunger}}
        for state, hunger in ((origin, 1.), (origin, 0.), (origin, held["hunger"]), (fresh["state"], 1.), (fresh["state"], 0.))])
    require(all(abs(current["conditions"][index] - using_held["regions"][region]["condition"]) <= TOLERANCE
                for index, region in enumerate(REGIONS)), "Restored muscle conditions differ from native passive replay")
    minimum, maximum, reset_minimum, reset_maximum = (row["nutrition"]["reserve"] for row in (low, high, fresh_low, fresh_high))
    reserve = current["reserve"]
    require(minimum - TOLERANCE <= reserve <= maximum + TOLERANCE, "Restored reserve lies outside the native saved-state bounds")
    return {"pass": True, "sessionBefore": closed["session"], "sessionAfter": restored["session"],
            "worldGenerationAfter": generation, "savedDay": player["day"], "savedPassiveCommands": len(commands),
            "replayedOriginDay": origin_day, "restoredDay": current["day"], "reserve": reserve,
            "savedStateReserveBounds": [minimum, maximum], "freshStateReserveBounds": [reset_minimum, reset_maximum],
            "reserveDiscriminatesFreshState": not reset_minimum - TOLERANCE <= reserve <= reset_maximum + TOLERANCE,
            "reserveIfSavedHungerHeld": using_held["nutrition"]["reserve"], "restoredOfficial": new_globals,
            "scope": "Same-process owned reload with passive reserve bounds. Independently retain the ordered run, "
                     "stationary behavior and exact provider. Intermediate hunger and visible morphs require separate evidence."}


def compare_owned(before, after, admitted, captures, inspector, native, config, profile, *, capture_root=None,
                  after_close=None, reload_capture=None):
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
    if reload_capture is not None:
        require(after_close is not None, "Reload needs the original settled after-close LP readback")
        result["reload"] = compare_reload(after_close, reload_capture, decoded["after"], captures["after"]["saveReceipt"]["save"],
                                          native, config, profile, after["lastAdmittedMeal"]["foodFormId"])
    require(all(digest(Path(path)) == expected for path, expected in inputs.items()),
            "A pinned co-save replay input changed during the comparison")
    return {**result, "inputs": inputs}
