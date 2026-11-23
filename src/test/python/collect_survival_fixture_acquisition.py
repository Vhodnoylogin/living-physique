"""Export two usable Survival fixture descriptors from one owned acquisition run."""

import argparse
from hashlib import sha256
import json
from pathlib import Path
import re
import subprocess

from build_checkpoint_steps import PLAYER, validate_category_flag
from build_survival_fixture_acquisition import NORMALIZED_MARGIN, ROLES, WAIT_NAME, build, save_tag
from build_survival_meal_steps import build_receipt_scenario
from collect_actor_scope_attempt import verify_staged_resources
from collect_survival_meal_attempt import verify_fixture
from compare_live_meal import require, stationary_scenes, validate_checkpoint
from compare_save_checkpoint import digest, verify_pair
from compare_survival_capture import band, official
from compare_survival_meal_replay import saved_player
from inventory_load_archive_evidence import verify_loads
from inventory_movie_evidence import (
    FENCED_PROVIDER_ARCHIVE_SHA, PHOTO_ARCHIVE_SHA, PHOTO_PLAN_ARCHIVE_SHA, RESTART_ARCHIVE_SHA, reviewed_executor,
)
from inventory_readback_admissions import verify_admissions, verify_observations
from inventory_runtime_evidence import same
from scenario_receipts import canonical, collect_accepted_steps
from swim_idle_wait_evidence import TOLERANCE_GAME_HOURS, verify_wait


def verify_band(raw, role, calibration, label):
    cached = validate_checkpoint(raw, label, paused=False)
    observed = official(raw, label)
    require(raw["nutritionMode"] == cached["nutritionSource"] == 2 and raw["admittedMeals"] == 0
            and "lastAdmittedMeal" not in raw and cached["baseFormId"] == PLAYER["base"]
            and all(value == 0 for value in cached["conditions"]) and
            all(observed["raw"][key] == calibration[key] for key in ("maximum", "stage1")),
            f"{label}: expected the neutral Survival player and observed calibration without LP meals")
    require(observed["band"] == role and abs(observed["hunger"] - observed["wellFedThreshold"]) >= NORMALIZED_MARGIN,
            f"{label}: expected a clear {role} Survival band before export")
    return {"survival": observed, "day": cached["day"], "session": raw["session"], "incarnation": cached["incarnation"]}


def verify_transition(before, after, waiting, role_scenes):
    """Confirm the crossing from independent scenes in the original food-free world."""
    source, hungry = role_scenes
    stationary_scenes(source, hungry)
    require(source["daysPassed"] <= waiting["startDay"] < waiting["endDay"] <= hungry["daysPassed"] and
            before["day"] <= waiting["startDay"] and after["day"] >= waiting["endDay"] - TOLERANCE_GAME_HOURS / 24 and
            (before["session"], before["incarnation"]) == (after["session"], after["incarnation"]) and
            before["survival"]["hunger"] < after["survival"]["hunger"],
            "The same-player hunger increase must be bracketed by the original ordinary wait")


def scene(name, replies, scopes, contexts, cell):
    outer = replies[name]["response"]
    matches = [(line, row) for line, row in scopes[name] if row.get("kind") == "tool"
               and row.get("tool") == "inspect" and row.get("args") == {"kind": "scene"}
               and same(row.get("result"), outer["scene"]) and same(row.get("scenarioStep"), contexts[name])]
    require(len(matches) == 1 and matches[0][0] < replies[name]["line"]
            and outer["world"]["ready"] is True
            and all(outer["scene"]["cell"].get(key) == value for key, value in cell.items()),
            "Donor scene does not preserve the original playable cell")
    return outer["scene"]


def verify_guarded_read(step, name, raw, line, context, scope, state, admission_sha):
    witnesses = [(number, row) for number, row in scope if row.get("kind") == "inspect-dependency-observed"
                 and same(row.get("scenarioStep"), context)]
    require(len(witnesses) == 1 and line < witnesses[0][0],
            f"{name}: missing the original scoped guarded readback")
    row = witnesses[0][1]
    expected = {"transitionKey": "initialWorldTransition", "game": state["game"],
                "port": state["port"], "worldGeneration": 1}
    require(row.get("kindName") == "living_physique_actor_v1"
            and row.get("admissionSha256") == admission_sha
            and row.get("requestSha256") == sha256(canonical(step["args"])).hexdigest()
            and row.get("replySha256") == sha256(canonical(raw)).hexdigest()
            and all(same({key: row[side][key] for key in expected}, expected) for side in ("before", "after"))
            and type(row["before"].get("cursor")) is int and type(row["after"].get("cursor")) is int
            and 0 <= row["before"]["cursor"] <= row["after"]["cursor"],
            f"{name}: guarded readback does not bind the declared same-process world")


def collect(options):
    run = options.run.resolve()
    pins = {}

    def original(path):
        path = Path(path).resolve()
        data = path.read_bytes()
        checksum = sha256(data).hexdigest()
        require(pins.setdefault(path, checksum) == checksum,
                "Original donor evidence changed while reading " + path.name)
        return data

    state = json.loads(original(run / "state.json"))
    result = json.loads(original(run / "result.json"))
    scenario_path = run / "scenario.json"
    scenario = json.loads(original(scenario_path))
    calibration = scenario["survivalCalibration"]
    require(state["scenarioHash"] == pins[scenario_path] and same(state["scenario"], scenario) and
            same(scenario, build(scenario["cell"], scenario["fixture"], calibration, scenario["waitHours"]))
            and state["gameEdition"] == "se" and state["ownedWorldGeneration"] == 3,
            "Expected the exact acquisition scenario and two original owned reloads")
    archive, archive_sha = reviewed_executor(options.executor_archive, run, state, original)
    current = archive_sha == FENCED_PROVIDER_ARCHIVE_SHA
    require(current or archive_sha in (RESTART_ARCHIVE_SHA, PHOTO_ARCHIVE_SHA, PHOTO_PLAN_ARCHIVE_SHA),
            "Donor acquisition requires an exact reviewed guarded readback archive")
    steps = {item["name"]: item for item in scenario["steps"]}
    journal = [(line, json.loads(raw)) for line, raw in enumerate(original(run / "steps.jsonl").splitlines(), 1)]
    replies, _, scopes, contexts = collect_accepted_steps(run, state, scenario["steps"], journal, original)
    original_fixture = verify_fixture(state, [(line, row) for line, row in journal if line < replies["male-himbo-donor"]["line"]],
                                      (options.donor_ess, options.donor_skse), tagged=True)
    cell = original_fixture["cell"]
    settings = options.resources / "settings.json"
    profiles = sorted((options.resources / "profiles").glob("*.json"))
    verify_staged_resources(state, {path.relative_to(options.resources).as_posix().casefold():
                                    sha256(original(path)).hexdigest() for path in (settings, *profiles)})
    config = json.loads(original(settings))
    require(config["nutrition"]["mode"] == "survival" and config["maleProfile"] == "himbo",
            "Checkpoints require the actual staged HIMBO Survival resources")
    tags = tuple(save_tag(role) for role in ROLES)
    require(set(state["ownedSaves"]) == set(tags) and [item["saveTag"] for item in state["ownedLoadHistory"]] == list(tags),
            "Original acquisition must save and reload exactly the two declared branches")
    pairs = {}
    for tag in tags:
        stem = state["ownedSaves"][tag]["stem"]
        require(type(stem) is str and re.fullmatch(r"[A-Za-z0-9_-]+", stem), "Invalid owned fixture save stem")
        pair = tuple(run / "test-profile" / "saves" / f"{stem}.{extension}" for extension in ("ess", "skse"))
        save_receipt = replies[tag + "-owned-pair"]["response"]
        require(same(save_receipt, replies[tag + "-save"]["response"]), "Original owned save receipts changed")
        verify_pair(save_receipt, *pair)
        require(original(pair[1]).startswith(b"SKSE"), "Expected an original SKSE co-save")
        pairs[tag] = pair
    loads = verify_loads(run, state, options.executor_archive, original, pairs,
                         readback_steps={save_tag(role): f"{role}-restored-player" for role in ROLES})
    checkpoints = {1: (original_fixture["readyLine"], replies["male-himbo-donor"]["line"], None)}
    for generation, tag in enumerate(tags, 2):
        name = tag + "-loaded-lifecycle"
        checkpoints[generation] = (replies[tag + "-load"]["line"], replies[name]["line"], contexts[name])
    admissions = verify_admissions(state, result, journal, checkpoints,
        state["configuration"]["inspect_dependencies"]["living_physique_actor_v1"]["modules"], load_tags=tags,
        require_current_fences=current)
    if current:
        admissions["observations"] = verify_observations(
            state, scenario["steps"], replies, scopes, contexts, admissions, executor_archive=archive)
    initial_admission = journal[admissions["worlds"][0]["admissionLine"] - 1][1]
    admission_sha = sha256(canonical({key: initial_admission[key] for key in ("context", "providers", "modules")})).hexdigest()
    waiting = verify_wait(scopes[WAIT_NAME], state, steps[WAIT_NAME]["args"], replies[WAIT_NAME]["response"],
                          contexts[WAIT_NAME], cell["formId"], expected_hours=scenario["waitHours"], world_generation=1)
    require(set(state["gameWaitAttempts"]) == {WAIT_NAME}, "Original acquisition contains an unlisted wait")
    expected_scope = {context["receiptId"]: name for name, context in contexts.items()}
    owned_edges = {proof[side]["dispatchLine"] for proof in loads.values() for side in ("save", "load")}
    end = replies["hungry-restored-scene-after"]["line"]
    for line, row in journal:
        if not original_fixture["readyLine"] < line <= end or row.get("kind") not in ("tool", "tool-error"):
            continue
        tool, args = row.get("tool"), row.get("args", {})
        action = args.get("action")
        scope_name = expected_scope.get(row.get("scenarioStep", {}).get("receiptId"))
        if tool == "game" and action != "list":
            require(line in owned_edges and row["kind"] == "tool", "Unexpected native save/load during donor acquisition")
        elif tool == "wait":
            require(line == waiting["lines"]["native"] and row["kind"] == "tool", "Unexpected native donor wait")
        elif tool == "input" and action not in ("status", "capabilities"):
            require(action == "tapUi" and scope_name in {tag + "-load" for tag in tags},
                    "Unexpected keyboard or controller input during donor acquisition")
        elif tool == "papyrus" and action == "call":
            require((args.get("script"), args.get("function")) in {
                ("ActorBase", "GetSex"), ("ActorBase", "GetRace"), ("ActorBase", "GetWeight"),
                ("Utility", "GetINIString"), ("Game", "IsMovementControlsEnabled")},
                "Unexpected Papyrus mutation during donor acquisition")
        else:
            require(tool not in {"console", "driver"} and (tool != "menu" or action == "list"),
                    "Unexpected world, menu or calendar mutation during donor acquisition")

    observations, fixtures = {}, {}
    for generation, role in enumerate(ROLES, 2):
        tag = save_tag(role)
        checkpoints = {}
        for phase in ("before-save", "after-save", "restored"):
            name = f"{role}-{phase}"
            first = scene(name + "-scene-before", replies, scopes, contexts, cell)
            last = scene(name + "-scene-after", replies, scopes, contexts, cell)
            stationary_scenes(first, last)
            key = name + "-player"
            observation = replies[key]["response"]
            if phase != "restored":
                verify_guarded_read(steps[key], key, observation, replies[key]["line"], contexts[key], scopes[key],
                                    state, admission_sha)
            checked = verify_band(observation, role, calibration, key)
            require(first["daysPassed"] - 1e-4 <= checked["day"] <= last["daysPassed"],
                    "Donor LP read escaped its independent game calendar")
            checkpoints[phase] = {"beforeScene": first, "afterScene": last, "original": observation, **checked}
        before, after, restored = (checkpoints[key] for key in ("before-save", "after-save", "restored"))
        for item in (after, restored):
            stationary_scenes(before["beforeScene"], item["beforeScene"])
        lifecycle = replies[tag + "-loaded-lifecycle"]["response"]["lifecycle"]
        require(lifecycle["worldGeneration"] == loads[tag]["load"]["worldGeneration"] == generation
                and before["session"] == after["session"] < restored["session"]
                and before["incarnation"] == after["incarnation"] < restored["incarnation"],
                "Donor readback did not advance the original player session on reload")
        decoded = json.loads(subprocess.run([str(options.inspector.resolve()), str(pairs[tag][1]), "--player-replay"],
                                            capture_output=True, check=True, timeout=20).stdout)
        player, _, sample, prefix = saved_player(decoded, before["survival"]["wellFedThreshold"], tag)
        effective_day = prefix[-1]["day"] if prefix else player["day"]
        require(player["baseId"] == int(PLAYER["base"], 16)
                and all(item["condition"] == 0 and item["dailyLoad"] == 0 for item in player["regions"])
                and before["day"] <= effective_day <= min(restored["day"], after["day"])
                and band(sample["hunger"], sample["wellFedThreshold"]) == role,
                "Archived fixture does not retain neutral Survival physiology in the correct band")
        observations[role] = {"checkpoints": checkpoints, "savedPlayerDay": effective_day, "storedSample": sample}
        fixtures[role] = {"cell": cell["editorId"], "fixture": {"saveStem": pairs[tag][0].stem,
            **{extension + "Sha256": pins[path] for extension, path in zip(("ess", "skse"), pairs[tag], strict=True)}}}
    before = observations["well-fed"]["checkpoints"]["after-save"]
    after = observations["hungry"]["checkpoints"]["before-save"]
    verify_transition(before, after, waiting, (before["afterScene"], after["beforeScene"]))
    require(all(digest(path) == pin for path, pin in pins.items()), "Original fixture acquisition input changed")
    validate_category_flag(options.skyui_category_flag)
    meals = {role: build_receipt_scenario(value["cell"], value["fixture"], options.skyui_category_flag, role)
             for role, value in fixtures.items()}
    return {"runId": state["id"], "originalFixture": original_fixture, "wait": waiting, "loads": loads,
            "readbackAdmissions": admissions, "observations": observations, "fixtures": fixtures,
            "mealSubjects": meals, "inputs": {str(path): value for path, value in pins.items()}}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("run", "donor-ess", "donor-skse", "executor-archive", "resources", "inspector", "output"):
        parser.add_argument("--" + name, type=Path, required=True)
    parser.add_argument("--skyui-category-flag", type=int, required=True)
    options = parser.parse_args()
    report = collect(options)
    with options.output.open("x", encoding="utf-8") as output:
        json.dump(report, output, indent=2, allow_nan=False)
        output.write("\n")


if __name__ == "__main__":
    main()
