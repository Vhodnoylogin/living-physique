"""Collect the owned standalone Inventory/A-B evidence from one SE attempt."""

import argparse
from collections import defaultdict
from hashlib import sha256
import json
from pathlib import Path

from build_checkpoint_steps import APPLE, PLAYER, POTION
from collect_actor_scope_attempt import verify_staged_resources
from compare_live_meal import require, stationary_scenes, validate_checkpoint, validate_consumption, validate_pair
from compare_save_checkpoint import digest, verify_owned_load, verify_pair
from inventory_checkpoint_replay import verify_checkpoints
from inventory_movie_evidence import D17_ARCHIVE_SHA, EFFECT_ARCHIVE_SHA, JOURNAL_EXECUTORS, collect_movie
from scenario_receipts import accepted_response, canonical


def collect(run, scenario, pairs, *, executor_archive=None, inspector=None, native=None, resources=None,
            runtime_config=None, source_profile=None):
    """Read originals only. Preserve every accepted checkpoint and its journal line."""
    replay_inputs = (inspector, native, resources)
    require(all(replay_inputs) or not any(replay_inputs), "Checkpoint replay requires the inspector, native Workbench and staged resources")
    require(bool(runtime_config) == bool(source_profile) and (not runtime_config or executor_archive is not None),
            "Runtime evidence requires the original configuration, source profile and reviewed executor archive")
    pins = {}

    def original(path):
        data = path.read_bytes()
        checksum = sha256(data).hexdigest()
        require(pins.setdefault(path, checksum) == checksum, "An original evidence input changed while reading " + path.name)
        return data

    state = json.loads(original(run / "state.json"))
    declaration = json.loads(original(scenario))
    require(state.get("gameEdition") == "se" and state.get("scenarioHash") == pins[scenario] and
            canonical(declaration) == canonical(state.get("scenario")), "Expected the original SE scenario bytes")
    run_id = state["id"]
    steps = declaration["steps"]
    names = [step["name"] for step in steps]
    require(len(set(names)) == len(steps), "Expected unique standalone Inventory step names")
    log = defaultdict(list)
    journal_rows = []
    for line, text in enumerate(original(run / "steps.jsonl").splitlines(), start=1):
        row = json.loads(text)
        journal_rows.append((line, row))
        context = row.get("scenarioStep", {})
        if context.get("section") == "steps":
            log[context.get("receiptId")].append((line, row))

    observations = {}
    accepted_rows = {}
    journals = {}
    accepted_contexts = {}
    previous_line = 0
    for index, step in enumerate(steps):
        name = step["name"]
        args = step["args"]
        response, context, receipt_path, response_path = accepted_response(run, state, index, original)
        receipt_id = context["receiptId"]
        journal = [(line, row) for line, row in log[receipt_id] if canonical(row["scenarioStep"]) == canonical(context)]
        accepted = [(line, row) for line, row in journal if row.get("kind") == "tool" and row.get("tool") == step["tool"]
                    and canonical(row.get("args")) == canonical(args)]
        require(len(accepted) == 1 and previous_line < accepted[0][0] and
                canonical(accepted[0][1].get("result")) == canonical(response), f"No unique accepted journal row for {name}")
        previous_line = accepted[0][0]
        observations[name] = {"response": response, "file": str(response_path), "receipt": str(receipt_path), "line": previous_line}
        accepted_rows[name] = accepted[0]
        journals[name] = log[receipt_id]
        accepted_contexts[name] = context

    def reply(name):
        return observations[name]["response"]

    def consumption(item_name, item_id, food):
        name = f"consume-exact-selected-{item_name}"
        before = f"lp-before-paused-{item_name}"
        action_id = f"standalone-{item_name}"
        consume = reply(name)
        validate_consumption(consume, item_id)
        action = state["seInventoryActions"][action_id]
        request = steps[names.index(name)]["args"]["request"]
        require(request.get("actionId") == action_id and request.get("itemFormId") == item_id and
                request.get("action") == "inventory-consume-selected" and request.get("skyUi") is True and
                action.get("status") == "completed" and action.get("inputState") == "acknowledged" and
                action.get("keyboardNeutral") is True and canonical(action.get("request")) == canonical(request) and
                canonical(action.get("result")) == canonical(consume), "Missing the acknowledged SkyUI Inventory action")
        for observed, count in ((consume["beforeObservation"], 1), (consume["afterObservation"], 0)):
            menu = observed["menu"]
            item = menu["item"]
            require(menu.get("open") is True and menu.get("worldPaused") is True and item.get("formId") == item_id and
                    item.get("ownerFormId") == PLAYER["reference"] and item.get("food") is food and item.get("poison") is False and
                    type(item.get("count")) is int and item["count"] == count,
                    f"Native Inventory observation does not match the consumed {item_name} and pause")
        taps = [(line, row) for line, row in journals[name] if row.get("tool") == "input" and
                row.get("args", {}).get("action") == "tapUi"]
        require(len(taps) == 1 and taps[0][1].get("kind") == "tool" and
                canonical(taps[0][1]["scenarioStep"]) == canonical(accepted_contexts[name]) and
                observations[before]["line"] < taps[0][0] < observations[name]["line"] and
                canonical(taps[0][1].get("args")) == canonical(action["input"]) and
                canonical(taps[0][1].get("result")) == canonical(action["inputReceipt"]) == canonical(consume["inputReceipt"]) and
                canonical(action["beforeDispatchObservation"]) == canonical(consume["beforeObservation"]),
                "No unique native UI tap with the original input receipt")
        return action, taps[0][0]

    action, tap_line = consumption("apple", APPLE, True)
    validate_pair(reply("lp-before-paused-apple"), reply("lp-committed-paused-apple"), APPLE, True, observed_clock=True)
    scenes = [reply(f"scene-{when}-inventory")["scene"] for when in ("before", "after")]
    stationary_scenes(*scenes)
    meal_day = reply("lp-committed-paused-apple")["cached"]["day"]
    require(scenes[0]["daysPassed"] <= meal_day <= scenes[1]["daysPassed"], "Committed meal day is outside the scene clock bracket")

    history = state["ownedLoadHistory"]
    require([load.get("saveTag") for load in history] == ["baseline", "fed"], "Expected only the two ordered owned loads")
    saves = {}
    paired_hashes = {}
    for offset, (tag, transition) in enumerate(zip(("baseline", "fed"), history, strict=True), start=1):
        ess, skse = pairs[tag]
        receipt = reply(f"{tag}-owned-pair")
        paired_hashes[tag] = verify_pair(receipt, ess, skse)
        pins[ess], pins[skse] = (paired_hashes[tag][ext + "Sha256"] for ext in ("ess", "skse"))
        load_name = f"{tag}-load"
        lifecycle = reply(f"{tag}-loaded-lifecycle")["lifecycle"]
        generation = verify_owned_load(transition, lifecycle, receipt["save"], tag=tag, label=tag)
        bound = [(line, row) for line, row in journals[load_name] if row.get("kind") == "owned-load-completed"]
        require(len(bound) == 1 and bound[0][0] < observations[load_name]["line"] and bound[0][1].get("runId") == run_id and
                canonical(bound[0][1]["scenarioStep"]) == canonical(accepted_contexts[load_name]) and
                canonical(bound[0][1]["transition"]) == canonical(transition) and
                transition["beforeGame"] == action["game"] and generation == action["worldGeneration"] + offset,
                f"Missing original same-world journal binding for the {tag} load")
        saves[tag] = {"ess": str(ess), "skse": str(skse), "transition": transition, "line": bound[0][0]}
    require(saves["baseline"]["ess"] != saves["fed"]["ess"], "The A/B evidence must contain two distinct save pairs")
    report = {"contract": "living_physique.inventory_attempt/1", "runId": run_id, "observations": observations,
              "nativeUiTapLine": tap_line, "saves": saves}
    if "inventory_movie" in state.get("configuration", {}) or executor_archive is not None:
        require("inventory_movie" in state.get("configuration", {}) and executor_archive is not None,
                "Movie-enabled Inventory attempts require the reviewed portable executor archive and movie pin")
        report["inventoryMovieEvidence"] = collect_movie(
            executor_archive, run, state, steps, observations, journal_rows, journals, accepted_contexts, original)
    if "consume-exact-selected-potion" in observations:
        potion_action, potion_tap = consumption("potion", POTION, False)
        before, after, closed = (reply(label) for label in
                                 ("lp-before-paused-potion", "lp-after-paused-potion", "lp-after-potion-closed"))
        validate_pair(before, after, POTION, False)
        settled = validate_checkpoint(closed, "closed after potion", paused=False)
        fed = reply("fed-lp-after-morph")
        validate_checkpoint(fed, "fed restore before potion", paused=False)
        alchemy = reply("verify-fixture-nonfood-potion-form")["alchemy"]
        closed_menu = reply("verify-no-potion-after-inventory")["menu"]
        closed_item = closed_menu["item"]
        require(alchemy.get("runtimeId") == POTION and alchemy.get("food") is False and alchemy.get("poison") is False and
                closed_menu.get("open") is False and closed_menu.get("worldPaused") is False and
                closed_item.get("formId") == POTION and closed_item.get("ownerFormId") == PLAYER["reference"] and
                type(closed_item.get("count")) is int and closed_item["count"] == 0,
                "Nonfood control lacks the exact independent form or closed-menu item count")
        require(potion_action["game"] == action["game"] and
                potion_action["worldGeneration"] == saves["fed"]["transition"]["worldGeneration"] and
                observations["fed-lp-after-morph"]["line"] < observations["lp-before-paused-potion"]["line"] < potion_tap <
                observations["lp-after-paused-potion"]["line"] < observations["lp-after-potion-closed"]["line"] and
                all(value["session"] == fed["session"] and value["cached"]["incarnation"] == fed["cached"]["incarnation"] and
                    value["nutritionMode"] == 1 and value["admittedMeals"] == 0 and "lastAdmittedMeal" not in value
                    for value in (before, after, closed)), "Nonfood control did not stay in the restored actor and food-free session")
        start, end = before["cached"], after["cached"]
        require(-1 < start["reserve"] < 1 and start["reserve"] == end["reserve"] and
                settled["reserve"] <= end["reserve"] + 1e-6 and end["day"] <= settled["day"],
                "Nonfood control changed reserve in pause or added reserve after closing Inventory")
        require(all(current <= prior + 1e-12 for current, prior in zip(settled["conditions"], end["conditions"])),
                "Nonfood control acquired muscle load after closing Inventory")
        stationary_scenes(*(reply(f"scene-{when}-potion-inventory")["scene"] for when in ("before", "after")))
        report["nonfoodControl"] = {"itemFormId": POTION, "nativeUiTapLine": potion_tap,
                                    "reserveBefore": start["reserve"], "reserveWhilePausedAfter": end["reserve"],
                                    "reserveAfterClose": settled["reserve"], "admittedMealsAfterClose": closed["admittedMeals"]}
    if all(replay_inputs):
        settings = resources / "settings.json"
        profiles = sorted((resources / "profiles").glob("*.json"))
        config = {"settings": json.loads(original(settings)), "profiles": [json.loads(original(file)) for file in profiles]}
        verify_staged_resources(state, {file.relative_to(resources).as_posix().casefold(): pins[file]
                                        for file in (settings, *profiles)})
        pins[inspector], pins[native] = digest(inspector), digest(native)
        report["checkpointReplay"] = verify_checkpoints(accepted_rows, pairs, paired_hashes, inspector, native, config)
    if runtime_config:
        from inventory_readback_admissions import verify_admissions
        from inventory_run_finish import verify_finish
        from inventory_runtime_evidence import verify_runtime_saves, verify_runtime_startup

        movie = report["inventoryMovieEvidence"]
        archive_sha = movie["archiveSha256"]
        require(archive_sha in JOURNAL_EXECUTORS, "Runtime evidence needs a reviewed journal-enabled executor")
        archive_bytes = original(executor_archive)
        deployment = {"configuration": json.loads(original(runtime_config)), "directory": runtime_config.parent}
        result = json.loads(original(run / "result.json"))
        first = observations[names[0]]["line"]
        startup = verify_runtime_startup(state, declaration, journal_rows, first, deployment, source_profile, archive_bytes,
                                         tagged=archive_sha in (D17_ARCHIVE_SHA, EFFECT_ARCHIVE_SHA))
        generation = startup["worldGeneration"]
        require(type(state.get("ownedWorldGeneration")) is int and state["ownedWorldGeneration"] == generation + 2,
                "Archived Inventory run must finish in the second original owned reload")
        checkpoints = {generation: (startup["readyLine"], first, None)}
        for offset, tag in enumerate(("baseline", "fed"), 1):
            name = f"{tag}-loaded-lifecycle"
            checkpoints[generation + offset] = (observations[f"{tag}-load"]["line"], observations[name]["line"], accepted_contexts[name])
        readers = verify_admissions(state, result, journal_rows, checkpoints, startup["expectedModules"])
        save_runtime = verify_runtime_saves(state, observations, pairs, paired_hashes, generation)
        finish = verify_finish(run, state, result, journal_rows, original)
        require(finish["launch"]["admittedLine"] < startup["nativeCalls"][0]["line"]
                and previous_line < finish["terminationLine"],
                "Original startup or subject observations are outside the owned game process lifetime")
        report["runtimeEvidence"] = {"startup": startup, "readbackAdmissions": readers, "saves": save_runtime, "finish": finish}
    require(all(digest(path) == expected for path, expected in pins.items()), "An original evidence file changed during collection")
    report["inputs"] = {str(path): value for path, value in pins.items()}
    return report


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for field in ("run", "scenario", "baseline-ess", "baseline-skse", "fed-ess", "fed-skse", "output"):
        parser.add_argument(f"--{field}", type=Path, required=True)
    parser.add_argument("--executor-archive", type=Path, help="Reviewed portable for movie-enabled Inventory attempts")
    parser.add_argument("--runtime-config", type=Path, help="Original deployment configuration for archived runtime evidence")
    parser.add_argument("--source-profile", help="Original MO2 profile name for archived runtime evidence")
    for field in ("inspector", "native", "resources"):
        parser.add_argument(f"--{field}", type=Path, help="Required together for native A/B co-save replay")
    args = parser.parse_args()
    pairs = {"baseline": (args.baseline_ess.resolve(), args.baseline_skse.resolve()),
             "fed": (args.fed_ess.resolve(), args.fed_skse.resolve())}
    archive = args.executor_archive.resolve() if args.executor_archive else None
    inputs = {field: getattr(args, field).resolve() for field in ("inspector", "native", "resources") if getattr(args, field)}
    if inputs and len(inputs) != 3:
        parser.error("Supply --inspector, --native and --resources together for A/B replay")
    if bool(args.runtime_config) != bool(args.source_profile) or args.runtime_config and not archive:
        parser.error("Supply --runtime-config, --source-profile and --executor-archive for archived runtime evidence")
    result = collect(args.run.resolve(), args.scenario.resolve(), pairs, executor_archive=archive, **inputs,
                     runtime_config=args.runtime_config.resolve() if args.runtime_config else None, source_profile=args.source_profile)
    with args.output.open("x", encoding="utf-8") as output:
        output.write(json.dumps(result, indent=2, allow_nan=False) + "\n")


if __name__ == "__main__":
    main()
