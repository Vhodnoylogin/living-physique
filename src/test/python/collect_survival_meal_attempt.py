"""Collect one naturally enabled Survival meal and its original SE reload."""

import argparse
from hashlib import sha256
import json
from pathlib import Path

from build_checkpoint_steps import APPLE
from build_survival_meal_steps import build_receipt_scenario
from collect_actor_scope_attempt import verify_staged_resources
from compare_live_meal import require
from compare_save_checkpoint import digest, verify_owned_load, verify_pair
from compare_survival_capture import classify_capture, compare_observed, official, verify_after_close
from compare_survival_meal_replay import TOLERANCE, compare_owned
from inventory_checkpoint_replay import verify_apple_count
from inventory_load_archive_evidence import verify_loads
from inventory_movie_evidence import (
    FENCED_PROVIDER_ARCHIVE_SHA, JOURNAL_EXECUTORS, LOAD_PROVENANCE_ARCHIVES, TAGGED_LIFECYCLE_ARCHIVES, collect_movie,
)
from inventory_readback_admissions import verify_admissions, verify_observations
from inventory_runtime_evidence import frozen_initial, one, original_lifecycle, same
from scenario_receipts import collect_accepted_steps


def verify_fixture(state, bootstrap, pair, *, tagged):
    scenario, game = state["scenario"], state["game"]
    pinned = scenario["fixture"]
    intent = state["initialFixtureLoadIntent"]
    intent_line, announced = one(bootstrap, "initial-fixture-load-intent")
    recorded = announced["intent"]
    completion, frozen = frozen_initial(state, bootstrap, mode="fixture")
    raw_events = original_lifecycle(state, bootstrap, completion, frozen, tagged=tagged)
    require(same(state.get("fixture"), pinned) and same(intent.get("fixture"), pinned)
            and same(intent.get("game"), game) and intent.get("requestAttempted") is True
            and intent.get("acknowledged") is True and intent.get("transport") == "official game/load"
            and same(recorded, {key: value for key, value in {**intent, "acknowledged": False}.items() if key != "receipt"})
            and intent.get("cursor") == frozen["cursorBefore"], "Original fixture intent differs from the pinned Survival pair or process")
    for path, extension, magic in zip(pair, ("ess", "skse"), (b"TESV_SAVEGAME", b"SKSE"), strict=True):
        require(path.name == f"{pinned['saveStem']}.{extension}" and digest(path) == pinned[extension + "Sha256"],
                "Initial Survival fixture bytes do not match the declared pair")
        with path.open("rb") as stream:
            require(stream.read(len(magic)) == magic, f"Invalid pinned Survival fixture {extension} header")
    phases = [event["data"].get("event", event["data"].get("type")) for event in frozen["events"] if event["topic"] == "lifecycle"]
    require([phase for phase in phases if phase in ("newGame", "preLoadGame", "postLoadGame")] == ["preLoadGame", "postLoadGame"],
            "Initial Survival fixture lacks its unique native pre/post-load transition")
    calls = [(line, row) for line, row in bootstrap if row.get("tool") == "game"
             and row.get("args", {}).get("action") == "load"]
    skipped_line, skipped = one(bootstrap, "gameplay-cell-transition-skipped")
    ready_line, ready = one(bootstrap, "gameplay-ready")
    cell = {key: frozen["scene"]["cell"][key] for key in ("editorId", "formId")}
    receipt = intent["receipt"]
    require(len(calls) == 1 and intent_line < calls[0][0] < skipped_line < completion < ready_line
            and calls[0][1].get("kind") == "tool" and calls[0][1]["args"] == {"action": "load", "name": pinned["saveStem"]}
            and same(calls[0][1].get("result"), receipt) and receipt.get("queued") is True
            and receipt.get("name") == pinned["saveStem"] and skipped.get("cell") == scenario["cell"] == cell["editorId"]
            and ready["scene"].get("playerLoaded") is True and all(ready["scene"]["cell"].get(key) == value for key, value in cell.items())
            and state["gameplayBootstrap"].get("loadedFixture") is True
            and not any(row.get("tool") == "console" and row.get("args", {}).get("action") == "exec" for _, row in bootstrap),
            "Original Survival startup does not show a single pinned fixture load without a cell transfer")
    return {"worldGeneration": frozen["worldGeneration"], "cell": cell, "loadLine": calls[0][0],
            "readyLine": ready_line, "initialLifecycleLines": raw_events, "fixture": pinned}


def verify_saves(state, observations, pairs, fixture, journals, contexts):
    def reply(name):
        return observations[name]["response"]

    known = state.get("ownedSaves", {})
    require(set(known) == {"survival-before", "survival-after"}, "Expected only the two original Survival meal saves")
    shots = {}
    for name, pair in pairs.items():
        tag = f"survival-{name}"
        saved = reply(f"{tag}-owned-pair")
        hashes = verify_pair(saved, *pair)
        record = known[tag]
        require(same(saved, reply(f"{tag}-save")) and record.get("completed") is True
                and record.get("ownedByAttempt") is True and record.get("stem") == saved["save"]["stem"]
                and same(record.get("cell"), fixture["cell"]) and same(saved["save"].get("cell"), fixture["cell"])
                and same(record.get("sourceGame"), state["game"]) and record.get("sourceWorldGeneration") == fixture["worldGeneration"]
                and same(record.get("files"), {extension: {"sha256": hashes[extension + "Sha256"], "bytes": path.stat().st_size}
                         for extension, path in zip(("ess", "skse"), pair, strict=True)}),
                "Original Survival save record differs from the exact pair or fixture world")
        shots[name] = {"ess": str(pair[0]), "skse": str(pair[1]), "saveReceipt": saved}
    history = state["ownedLoadHistory"]
    require(len(history) == 1, "Expected exactly one Survival after-meal reload")
    transition = history[0]
    tag = "survival-after"
    lifecycle = reply(f"{tag}-loaded-lifecycle")
    generation = verify_owned_load(transition, lifecycle["lifecycle"], shots["after"]["saveReceipt"]["save"], tag=tag, label="Survival")
    load_name = f"{tag}-load"
    line, witness = one(journals[load_name], "owned-load-completed")
    require(line < observations[load_name]["line"] and witness.get("runId") == state["id"]
            and same(witness.get("scenarioStep"), contexts[load_name]) and same(witness.get("transition"), transition)
            and same(transition.get("beforeGame"), state["game"]) and same(transition.get("destinationCell"), fixture["cell"])
            and same(lifecycle["lifecycle"].get("destinationCell"), fixture["cell"])
            and generation == fixture["worldGeneration"] + 1 == state.get("ownedWorldGeneration"),
            "Survival reload does not identify the original after-meal pair and next world")
    inventory = reply(f"{tag}-apple-count-restored")
    verify_apple_count(inventory, 0)
    return shots, {"transition": transition, "lifecycle": lifecycle, "player": reply(f"{tag}-lp-restored"), "inventory": inventory,
                   "scenes": {key: reply(name)["scene"] for key, name in (
                       ("preLoad", "scene-before-survival-reload"), ("restoredBefore", "scene-before-survival-restored-read"),
                       ("restoredAfter", "scene-after-survival-restored-read"))}}


def verify_subject_commands(state, journal, observations, contexts, movie, ready_line):
    """Fence the declared scenario against changes to the official hunger inputs."""
    saves = state["ownedSaves"]
    expected_game = {tag + "-save": ("save", record["requestedStem"]) for tag, record in saves.items()}
    expected_game["survival-after-load"] = ("load", saves["survival-after"]["stem"])
    receipt_names = {context["receiptId"]: name for name, context in contexts.items()}
    native_taps = {line for action in movie["actions"] for line in action["inputLines"]}
    game_counts = dict.fromkeys(expected_game, 0)
    last = max(item["line"] for item in observations.values())
    for line, row in journal:
        if not ready_line < line <= last or row.get("kind") not in ("tool", "tool-error"):
            continue
        tool, args = row.get("tool"), row.get("args", {})
        name = receipt_names.get(row.get("scenarioStep", {}).get("receiptId"))
        action = args.get("action")
        require(tool not in ("console", "driver", "wait", "test-extension"), "Unlisted native command in Survival meal")
        if tool == "input" and action not in ("status", "capabilities"):
            require(line in native_taps or name == "survival-after-load" and action == "tapUi",
                    "Unlisted native input in Survival meal")
        if tool == "game" and action != "list":
            require(name in expected_game and same(contexts[name], row.get("scenarioStep")) and row["kind"] == "tool"
                    and (action, args.get("name")) == expected_game[name], "Unlisted native save or load in Survival meal")
            game_counts[name] += 1
        if tool == "papyrus" and action == "call":
            script, function, values = (args.get(key) for key in ("script", "function", "args"))
            safe_read = ((script, function, values) == ("Utility", "GetINIString", ["sLocalSavePath:General"])
                         or (script, function, values) == ("Game", "GetFormFromFile", [0x64B2E, "Skyrim.esm"]))
            preparation = (name == "supply-one-apple-to-fixture-player" and same(row["scenarioStep"], contexts[name])
                           and script == "ObjectReference" and function in ("GetItemCount", "AddItem", "RemoveItem")
                           and args.get("self") == {"form": "0x14"} and type(values) is list and values
                           and type(values[0]) is dict and str(values[0].get("form", "")).casefold() == APPLE.casefold())
            require(safe_read or preparation, "Unlisted Papyrus call in Survival meal")
    require(all(count == 1 for count in game_counts.values()), "Expected both native Survival saves and exactly one reload")


def evaluate_meal(observations, role, native, config, inspector, captures, reload):
    def reply(name):
        return observations[name]["response"]

    initial = official(reply("survival-fixture-ready"), "prepared Survival fixture")
    before, after, closed = (reply(name) for name in ("lp-before-paused-apple", "lp-committed-paused-apple", "read-official-survival-after-close"))
    consume = reply("consume-exact-selected-apple")
    classified = classify_capture(before, after, consume, APPLE, role)
    require(initial["band"] == role and abs(initial["hunger"] - initial["wellFedThreshold"]) >= .005
            and all(initial["raw"][key] == classified["beforeOfficial"]["raw"][key] for key in ("maximum", "stage1")),
            "Naturally prepared fixture must already show the declared Survival band and calibration")
    verify_apple_count(reply("no-apple-after-close"), 0)
    closed_official = verify_after_close(after, closed, observed_clock=True)
    scenes = tuple(reply(f"scene-{point}-inventory")["scene"] for point in ("before", "after"))
    bounded = compare_observed(before, after, classified, APPLE, scenes, native, config, "himbo")
    try:
        exact = compare_owned(before, after, classified["admittedSample"], captures, inspector, native, config, "himbo",
                              reload_capture=reload, after_close=closed)
    except ValueError as error:
        if "Co-saves must isolate the meal" not in str(error):
            raise
        exact = {"pass": False, "reason": str(error)}
    credit = exact.get("mealReserveCredit")
    measurable = (credit is not None and (credit > TOLERANCE if role == "well-fed" else abs(credit) <= TOLERANCE))
    return {"fixtureOfficial": initial, "capture": classified, "afterCloseOfficial": closed_official, "boundedReplay": bounded,
            "exactSavedReplay": exact, "supportsDeclaredMealBand": classified["coversDeclaredBand"] and measurable
                and exact.get("gateDistinguished", False), "restorationDistinguishedFromFresh":
                exact.get("reload", {}).get("reserveDiscriminatesFreshState", False)}


def collect(run, scenario, initial, pairs, *, executor_archive, deployment, resources, native, inspector):
    require(set(pairs) == {"before", "after"}, "Expected the original before and after Survival meal pairs")
    pins = {path: digest(path) for path in (*initial, *pairs["before"], *pairs["after"], native, inspector)}

    def original(path):
        data = path.read_bytes()
        value = sha256(data).hexdigest()
        require(pins.setdefault(path, value) == value, "Original Survival evidence changed during collection")
        return data

    state = json.loads(original(run / "state.json"))
    result = json.loads(original(run / "result.json"))
    declared = json.loads(original(scenario))
    role = declared["survivalBand"]
    require(state.get("gameEdition") == "se" and state.get("scenarioHash") == pins[scenario]
            and same(state.get("scenario"), declared) and same(declared, build_receipt_scenario(declared["cell"],
                declared["fixture"], declared["skyuiCategoryFlag"], role)), "Expected the exact SE Survival meal receipt scenario")
    expected = json.loads(original(deployment))
    observed = state["configuration"]
    for key in ("inspect_dependencies", "inventory_movie", "game_edition", "allow_owned_save_load"):
        require(key in expected and same(expected[key], observed.get(key)), f"Original Survival deployment differs at {key}")
    require(observed["allow_owned_save_load"] is True and observed.get("se_new_game_ui") is not True,
            "Survival meal subject must start from its owned fixture, with owned reload enabled")
    journal = [(line, json.loads(raw)) for line, raw in enumerate(original(run / "steps.jsonl").splitlines(), 1)]
    observations, _, journals, contexts = collect_accepted_steps(run, state, declared["steps"], journal, original)
    first = observations[declared["steps"][0]["name"]]["line"]
    movie = collect_movie(executor_archive, run, state, declared["steps"], observations, journal, journals, contexts, original)
    archive_sha = movie["archiveSha256"]
    require(archive_sha in JOURNAL_EXECUTORS, "Survival meal collector requires original reviewed native input and event journals")
    fixture = verify_fixture(state, [(line, row) for line, row in journal if line < first], initial,
                             tagged=archive_sha in TAGGED_LIFECYCLE_ARCHIVES)
    generation = fixture["worldGeneration"]
    loaded = "survival-after-loaded-lifecycle"
    current = archive_sha == FENCED_PROVIDER_ARCHIVE_SHA
    admissions = verify_admissions(state, result, journal, {generation: (fixture["readyLine"], first, None),
        generation + 1: (observations["survival-after-load"]["line"], observations[loaded]["line"], contexts[loaded])},
        expected["inspect_dependencies"]["living_physique_actor_v1"]["modules"], load_tags=("survival-after",),
        require_current_fences=current)
    if current:
        admissions["observations"] = verify_observations(
            state, declared["steps"], observations, journals, contexts, admissions, executor_archive=original(executor_archive))
    captures, reload = verify_saves(state, observations, pairs, fixture, journals, contexts)
    if archive_sha in LOAD_PROVENANCE_ARCHIVES:
        readback = {"survival-after": "survival-after-lp-restored"} if current else None
        reload["ownedLoadArchive"] = verify_loads(run, state, executor_archive, original, {"survival-after": pairs["after"]},
                                                  readback_steps=readback)
    verify_subject_commands(state, journal, observations, contexts, movie, fixture["readyLine"])
    settings = resources / "settings.json"
    profiles = sorted((resources / "profiles").glob("*.json"))
    config = {"settings": json.loads(original(settings)), "profiles": [json.loads(original(path)) for path in profiles]}
    verify_staged_resources(state, {file.relative_to(resources).as_posix().casefold(): pins[file] for file in (settings, *profiles)})
    require(config["settings"]["nutrition"]["mode"] == "survival" and config["settings"]["maleProfile"] == "himbo",
            "Use the staged HIMBO profile in Bethesda Survival mode")
    numeric = evaluate_meal(observations, role, [str(native)], config, inspector, captures, reload)
    require(all(digest(path) == value for path, value in pins.items()), "An input changed during Survival meal comparison")
    return {"scope": "Original Survival fixture, Inventory receipts and native replay", "runId": state["id"],
            "gameQualified": False, "fixture": fixture, "readbackAdmissions": admissions, "inventoryMovie": movie,
            "observations": observations, "ownedSaves": captures, "reload": reload, "numericalEvidence": numeric,
            "inputs": {str(path): value for path, value in pins.items()}}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("run", "scenario", "deployment", "executor-archive", "resources", "native", "inspector", "output",
                 "initial-ess", "initial-skse", "before-ess", "before-skse", "after-ess", "after-skse"):
        parser.add_argument(f"--{name}", type=Path, required=True)
    arguments = {name: path.resolve() for name, path in vars(parser.parse_args()).items()}
    output = arguments.pop("output")
    initial = tuple(arguments.pop("initial_" + ext) for ext in ("ess", "skse"))
    pairs = {name: tuple(arguments.pop(f"{name}_{ext}") for ext in ("ess", "skse")) for name in ("before", "after")}
    report = collect(arguments.pop("run"), arguments.pop("scenario"), initial, pairs, **arguments)
    with output.open("x", encoding="utf-8") as stream:
        stream.write(json.dumps(report, indent=2, allow_nan=False) + "\n")


if __name__ == "__main__":
    main()
