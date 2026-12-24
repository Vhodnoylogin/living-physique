"""Replay the standalone Inventory meal through its two owned co-saves."""

import json
import subprocess

from build_checkpoint_steps import APPLE, EPSILON, PLAYER
from compare_live_meal import require, validate_checkpoint, validate_pair
from compare_save_checkpoint import check_snapshot, compare_checkpoint
from stock_pacing import exchange


TAGS = ("baseline", "fed")


def verify_apple_count(response, count):
    menu = response.get("menu", {})
    item = menu.get("item", {})
    require(menu.get("open") is False and menu.get("worldPaused") is False and item.get("formId") == APPLE
            and item.get("ownerFormId") == PLAYER["reference"] and type(item.get("count")) is int
            and item["count"] == count, "Expected the exact closed Inventory apple count for the checkpoint")
    if "providerObservation" in response:
        raw = response["providerObservation"]
        require(raw.get("contract") == "devbench.inventory_menu" and raw.get("phase") == "skse_ui_task"
                and raw.get("inventory", {}).get("open") is False and raw.get("worldPaused") is False
                and raw.get("item") == item, "Checkpoint apple count differs from its native Inventory observation")


def verify_checkpoints(rows, pairs, paired_hashes, inspector, native, config):
    def reply(name):
        return rows[name][1]["result"]

    names = ("verify-one-apple-before-inventory", "baseline-lp-before-save", "baseline-save", "baseline-owned-pair",
             "lp-before-paused-apple", "consume-exact-selected-apple", "lp-committed-paused-apple", "fed-lp-before-save",
             "fed-apple-before-save", "fed-save", "fed-owned-pair") + tuple(
        f"{tag}-{step}" for tag in TAGS for step in ("load", "loaded-lifecycle", "lp-restored", "apple-count-restored",
                                                    "owned-morph-restored", "lp-after-morph"))
    require(all(name in rows for name in names), "Missing an original standalone Inventory A/B checkpoint")
    sequence = [rows[name][0] for name in names]
    require(all(first < second for first, second in zip(sequence, sequence[1:])),
            "Standalone Inventory A/B checkpoints are out of order")
    require(all(not first.samefile(second) for first, second in zip(pairs["baseline"], pairs["fed"], strict=True)),
            "A/B replay requires distinct original ESS and SKSE files")

    names = ("baseline-lp-before-save", "lp-before-paused-apple", "lp-committed-paused-apple", "fed-lp-before-save")
    baseline, before, after, fed = (reply(name) for name in names)
    sample = validate_pair(before, after, APPLE, True, observed_clock=True)
    require(all(raw["nutritionMode"] == 1 and raw["session"] == baseline["session"] and raw["admittedMeals"] == meals
                and raw["cached"]["incarnation"] == baseline["cached"]["incarnation"]
                and raw["cached"]["baseFormId"] == PLAYER["base"] and raw["cached"].get("nutritionSource") == 1
                for raw, meals in zip((baseline, before, after, fed), (0, 0, 1, 1), strict=True))
            and "lastAdmittedMeal" not in baseline and "lastAdmittedMeal" not in before
            and fed.get("lastAdmittedMeal") == after["lastAdmittedMeal"],
            "The apple and both pre-save checkpoints must belong to one original player session")

    model = [str(native)]
    common = {"schema": 1, "config": config, "profile": "himbo"}

    def model_call(**request):
        return exchange(model, [{**common, **request}])[0]

    verify_apple_count(reply("verify-one-apple-before-inventory"), 1)
    verify_apple_count(reply("fed-apple-before-save"), 0)
    replays, saved_players, runtimes = {}, {}, []
    previous = fed
    for tag, count, pre_save in (("baseline", 1, baseline), ("fed", 0, fed)):
        _, skse = pairs[tag]
        require(reply(f"{tag}-save").get("save") == reply(f"{tag}-owned-pair").get("save"),
                "Save and subsequent read identify different bytes")
        verify_apple_count(reply(f"{tag}-apple-count-restored"), count)
        restored = reply(f"{tag}-lp-restored")
        require(restored["session"] > previous["session"]
                and restored["cached"]["incarnation"] > previous["cached"]["incarnation"],
                "Baseline and fed must restore two fresh, ordered LP player sessions")
        previous = restored
        process = subprocess.run([str(inspector), str(skse), "--player-replay"], capture_output=True, timeout=15)
        require(process.returncode == 0, f"{tag}: native inspector rejected the original SKSE co-save")
        decoded = json.loads(process.stdout)
        runtime = (decoded.get("skseVersion"), decoded.get("runtimeVersion"))
        require(all(type(version) is int and version > 0 for version in runtime), "Missing runtime identity in the SKSE co-save")
        runtimes.append(runtime)
        keys = {"native": model, "config": config, "applied": rows[f"{tag}-owned-morph-restored"][1],
                "after_morph": reply(f"{tag}-lp-after-morph")}
        checkpoint = compare_checkpoint(pre_save, restored, decoded, reply(f"{tag}-loaded-lifecycle"), replay=keys)
        replays[tag] = {**checkpoint, "appleCount": count, "savePair": paired_hashes[tag]}
        saved_players[tag] = next(actor for actor in decoded["actors"] if actor["id"] == 0x14)

    a, b = (saved_players[tag] for tag in TAGS)
    before_cache = validate_checkpoint(before, "before standalone apple", paused=True)
    after_cache = validate_checkpoint(after, "after standalone apple", paused=True)
    fed_cache = validate_checkpoint(fed, "before the fed save", paused=False)
    require(runtimes[0] == runtimes[1] and a["committedSequence"] < b["committedSequence"]
            and a["day"] <= before_cache["day"] <= after_cache["day"] <= fed_cache["day"] <= b["day"],
            "Owned co-saves do not bracket the original apple on the same runtime and ordered calendar")
    prefix = a["playerReplay"].get("pendingStandaloneAdvances")
    require(not a["pendingCommands"] or prefix["commands"][-1]["day"] <= before_cache["day"],
            "The saved baseline still has uncommitted advances at the pre-meal read")
    a_state = a["playerReplay"]["state"]
    food = model_call(op="describe")["nutrition"]["foodPortion"]
    before_meal = model_call(op="advance", state=a_state, day=before_cache["day"])
    check_snapshot(before_cache, before_meal, "baseline co-save to pre-meal cache")
    eaten = model_call(op="feed", state=before_meal["state"], day=after_cache["day"], portions=food, survival=sample)
    check_snapshot(after_cache, eaten, "single apple from the baseline co-save")
    checkpoint, stored, unfed_save, unfed_meal = exchange(model, [
        {**common, "op": "advance", "state": eaten["state"], "day": fed_cache["day"]},
        {**common, "op": "advance", "state": eaten["state"], "day": b["day"]},
        {**common, "op": "advance", "state": a_state, "day": b["day"]},
        {**common, "op": "advance", "state": a_state, "day": after_cache["day"]},
    ])
    check_snapshot(fed_cache, checkpoint, "single apple to pre-save fed cache")
    check_snapshot(replays["fed"]["persisted"], stored, "single apple to original fed co-save")
    without_meal_at_save = unfed_save["nutrition"]["reserve"]
    require(b["reserve"] - without_meal_at_save > EPSILON and
            replays["fed"]["keyedMorph"]["minimum"] > replays["baseline"]["keyedMorph"]["maximum"] + 2e-8,
            "The matched-clock reserve and keyed morph do not distinguish the fed save from baseline")
    return {"pass": True, "scope": "Owned co-save content, LP cache and keyed RaceMenu storage",
            "runtime": {"skseVersion": runtimes[0][0], "runtimeVersion": runtimes[0][1]},
            "meal": {"foodFormId": APPLE, "day": after_cache["day"], "observedReserve": after_cache["reserve"],
                     "reserveWithoutFood": unfed_meal["nutrition"]["reserve"]},
            "fedReserveWithoutFoodAtSave": without_meal_at_save, **replays}
