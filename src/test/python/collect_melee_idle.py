"""Collect Living Physique's ordinary hit, owned reload and two game waits from one run."""

import argparse
from hashlib import sha256
import json
from pathlib import Path

from build_checkpoint_steps import PLAYER
from build_player_activity_steps import HIT_MORPH, IDLE_MORPH, NATIVE_WAIT_IDS, SAVE
from collect_actor_scope_attempt import verify_staged_resources
from collect_swim_attempt import verify_inspect_admission
from collect_swim_idle import unique, verify_bootstrap, verify_executor
from collect_swim_movement import decode, integer, same
from compare_live_meal import require
from compare_observed_activity import IDLE_CLOCK_FIELDS, attack_witness
from compare_save_checkpoint import digest, verify_owned_load, verify_pair
from melee_hit_evidence import phase_tool, verify_capture
from scenario_receipts import accepted_response
from stock_pacing import read
from swim_fenced_hold import RECEIPT_REVISION
from swim_idle_wait_evidence import verify_wait
from swim_morph_storage import verify_storage
from swim_save_evidence import verify_owned_save


PLAYER_ROWS = {"before": "neutral-before-attack", "hit": "committed-one-melee-workload",
               "restored": "restored-one-melee-workload", "afterRestoredMorph": "restored-after-owned-arm-morph",
               "grace": "settled-after-first-ordinary-wait", "idle": "settled-two-game-days-idle",
               "afterIdleMorph": "idle-after-owned-thigh-morph"}
IDLE_SCENES = ("scene-before-first-ordinary-wait", "scene-after-first-ordinary-wait", "scene-before-second-ordinary-wait",
               "scene-after-second-ordinary-wait", "scene-after-idle-application")
ATTACK = "ordinary-attack-exact-target"
SAVE_STEP = "lp-after-melee-save"
PAIR = "lp-after-melee-owned-pair"
RELOAD = "reload-melee-checkpoint"
LIFECYCLE = "reload-kept-process-and-invalidated-old-fixtures"
TARGET = "prepare-one-damage-target"
RESTORED_MORPH = "restored-owned-arm-morph"
IDLE_APPLIED = "owned-thigh-below-start"
CORE_STEPS = ("equipped-manual-melee-weapon", TARGET, "draw-observed-weapon", PLAYER_ROWS["before"],
              "scene-before-attack", ATTACK, "scene-after-attack", PLAYER_ROWS["hit"], SAVE_STEP, PAIR,
              RELOAD, LIFECYCLE, PLAYER_ROWS["restored"], RESTORED_MORPH, PLAYER_ROWS["afterRestoredMorph"], IDLE_SCENES[0])
IDLE_STEPS = (NATIVE_WAIT_IDS[0], IDLE_SCENES[1], PLAYER_ROWS["grace"], IDLE_SCENES[2], NATIVE_WAIT_IDS[1],
              IDLE_SCENES[3], PLAYER_ROWS["idle"], IDLE_APPLIED, PLAYER_ROWS["afterIdleMorph"], IDLE_SCENES[4])


def capture_payload(row, state, ess, skse, *, idle):
    fields = ("before", "hit", "restored", "afterRestoredMorph", "grace", "idle", "afterIdleMorph") if idle else (
        "before", "hit", "restored", "afterRestoredMorph")
    captures = {field: row(PLAYER_ROWS[field])["result"] for field in fields}
    captures.update(target=row(TARGET)["result"], attack=row(ATTACK)["result"],
                    loadObservation=row(LIFECYCLE)["result"], loadTransition=state["ownedLoadTransition"],
                    restoredMorph=row(RESTORED_MORPH))
    captures["scenes"] = {label: row(name)["result"]["scene"] for label, name in (
        ("beforeAttack", "scene-before-attack"), ("afterAttack", "scene-after-attack"))}
    if idle:
        scenes = {field: row(name)["result"]["scene"] for field, name in zip(IDLE_CLOCK_FIELDS, IDLE_SCENES, strict=True)}
        captures["idleClock"] = {field: scene["daysPassed"] for field, scene in scenes.items()}
        captures["idleClock"].update(scenes=scenes, waits=[row(name) for name in NATIVE_WAIT_IDS])
        captures["idleMorph"] = row(IDLE_APPLIED)
    receipt = row(PAIR)["result"]
    verify_pair(receipt, ess, skse)
    captures["save"] = {"ess": str(ess), "skse": str(skse), "saveReceipt": receipt}
    return captures


def collect(run, ess, skse):
    state_path, log_path = (run / name for name in ("state.json", "steps.jsonl"))
    inputs = {path: digest(path) for path in (state_path, log_path, ess, skse)}
    state = read(state_path)
    steps = state["scenario"]["steps"]
    planned = {step["name"]: (index, step) for index, step in enumerate(steps)}
    require(len(planned) == len(steps), "Expected unique names in the executed LP scenario")
    phases = {}
    phase = None
    for line in log_path.read_text(encoding="utf-8").splitlines():
        row = json.loads(line)
        if row.get("kind") == "phase":
            name = row.get("name", "")
            phase = name.removeprefix("scenario: ") if name.startswith("scenario: ") else None
        if phase and row.get("kind") == "tool":
            phases.setdefault(phase, []).append(row)

    def original(name):
        require(name in planned, f"Missing planned LP step {name}")
        index, step = planned[name]
        snapshot = run / f"step-{index:03d}.json"
        inputs[snapshot] = digest(snapshot)
        result = read(snapshot)
        checks = [row for row in state["checks"] if row.get("name") == name]
        require(len(checks) == 1 and checks[0].get("result") == "passed" and checks[0].get("observation") == result,
                f"No matching completed checkpoint for {name}")
        candidates = [row for row in phases.get(name, ()) if row.get("tool") == step["tool"] and
                      row.get("args") == step["args"] and row.get("result") == result]
        require(len(candidates) == 1, f"Could not identify one original tool row for {name}")
        return candidates[0]

    captures = capture_payload(original, state, ess, skse, idle=True)
    require(all(digest(path) == expected for path, expected in inputs.items()), "An original evidence file changed during collection")
    captures["collection"] = {"runId": state["id"], "inputs": {str(path): value for path, value in inputs.items()}}
    return captures


def accepted_melee_steps(run, state, journal, original):
    steps = state["scenario"]["steps"]
    names = tuple(step["name"] for step in steps)
    require(names in (CORE_STEPS, CORE_STEPS + IDLE_STEPS), "Unexpected declared melee/idle step sequence")
    phases = [(line, row) for line, row in journal if row.get("kind") == "phase"]
    positions = [unique(phases, lambda row: row.get("name") == "scenario: " + name, name + " phase")[0] for name in names]
    require(positions == sorted(set(positions)), "Original melee scenario phases are out of order")
    accepted = {}
    for index, (name, step, start) in enumerate(zip(names, steps, positions, strict=True)):
        end = next((line for line, _ in phases if line > start), len(journal) + 1)
        require(index + 1 == len(positions) or end == positions[index + 1], "Unlisted phase inside melee scenario")
        phase = journal[start:end - 1]
        if name in PLAYER_ROWS.values():
            require(step["tool"] == "inspect" and step["args"] == {
                "kind": "living_physique_actor_v1", "actorFormId": PLAYER["reference"], "readSurvivalGlobals": False},
                "Melee physiology needs the pinned standalone player reader")
        response, context, receipt, reply = accepted_response(run, state, index, original)
        line = phase_tool(phase, context, step["tool"], step["args"], response, name + " accepted result")
        if name.startswith("scene-"):
            require(step["tool"] == "platform" and step["args"] == {"operation": "state.read"} and
                    response["world"].get("ready") is True and response["scene"].get("playerLoaded") is True,
                    "Melee timeline needs an independent ready scene")
            scene_line = phase_tool(phase, context, "inspect", {"kind": "scene"}, response["scene"], name + " native scene")
            require(scene_line < line, "Independent scene was read after the accepted result")
        for _, item in phase:
            if item.get("kind") not in ("tool", "tool-error"):
                continue
            tool, args = item.get("tool"), item.get("args", {})
            action = args.get("action")
            require(tool not in {"console", "driver"} and
                    (tool != "game" or action == "list" or name in (SAVE_STEP, RELOAD)) and
                    (tool != "wait" or name in NATIVE_WAIT_IDS) and
                    (tool != "engine_hits" or action == "capabilities" or name == ATTACK) and
                    (tool != "input" or action in {"status", "capabilities"} or
                     name in ("draw-observed-weapon", ATTACK, RELOAD)) and
                    (tool != "papyrus" or args.get("script") not in {"LivingPhysique", "NiOverride"} or
                     name in (RESTORED_MORPH, IDLE_APPLIED) and action == "call" and args.get("function") == "GetBodyMorph"),
                    "Unlisted game input or LP mutation in " + name)
        accepted[name] = {"row": journal[line - 1][1], "phase": phase, "line": line, "context": context, "step": step,
                          "files": [receipt.name, reply.name]}
    return accepted, positions[0]


def verify_reload(state, steps, captures, game, initial_generation, cell, ess, skse):
    require(set(state["ownedSaves"]) == {SAVE}, "Expected only the melee checkpoint save")
    record = state["ownedSaves"][SAVE]
    receipt = captures["save"]["saveReceipt"]
    verify_owned_save(record, receipt, ess, skse, producer_revision=RECEIPT_REVISION, game=game,
                      world_generation=initial_generation, destination_cell=cell)
    history = state["ownedLoadHistory"]
    require(len(history) == 1, "Expected exactly one owned melee checkpoint reload")
    transition = history[0]
    # Later lifecycle reads advance only the live cursor. The completed history
    # entry and event retain the original completion and its original cursor.
    require(same({key: value for key, value in transition.items() if key != "cursor"},
                 {key: value for key, value in captures["loadTransition"].items() if key != "cursor"}),
            "The later lifecycle read differs from the one completed load")
    captures["loadTransition"] = transition
    restored_generation = verify_owned_load(transition, captures["loadObservation"]["lifecycle"], receipt["save"],
                                           tag=SAVE, label="melee checkpoint")
    require(restored_generation == initial_generation + 1 == state["ownedWorldGeneration"] and
            same(transition["beforeGame"], game) and same(transition["destinationCell"], cell) and
            same(transition["loadIntent"]["destinationCell"], cell),
            "Owned reload changed process or destination, or skipped a world generation")
    require(same(steps[SAVE_STEP]["row"]["result"], receipt) and
            same(steps[RELOAD]["row"]["result"], captures["loadObservation"]),
            "Independent save or lifecycle observation differs from the completed operation")
    native = {}
    for phase, wire in ((SAVE_STEP, {"action": "save", "name": record["requestedStem"]}),
                        (RELOAD, {"action": "load", "name": record["stem"], "dir": transition["loadIntent"]["directory"]})):
        proof = steps[phase]
        requests = [(line, row) for line, row in proof["phase"] if row.get("kind") in ("tool", "tool-error") and
                    row.get("tool") == "game" and row.get("args", {}).get("action") in ("save", "load")]
        require(len(requests) == 1, "Original checkpoint phase needs exactly one native save or load")
        line, row = requests[0]
        require(row["kind"] == "tool" and same(row["args"], wire) and same(row.get("scenarioStep"), proof["context"]) and
                line < proof["line"] and (phase != RELOAD or same(row["result"], transition["loadIntent"]["receipt"])),
                "Native checkpoint command differs from its original phase and receipt")
        native[phase] = line
    completed, _ = unique(steps[RELOAD]["phase"], lambda row: row.get("kind") == "owned-load-completed" and
                          row.get("runId") == state["id"] and same(row.get("transition"), transition) and
                          same(row.get("scenarioStep"), steps[RELOAD]["context"]), "original owned-load completion")
    require(native[RELOAD] < completed < steps[RELOAD]["line"], "Original load acknowledgement did not precede completion")
    return native


def collect_modern(run, declaration, fixture_path, initial_ess, initial_skse, ess, skse, resources, modules, archive):
    paths = (initial_ess, initial_skse, ess, skse, *modules.values())
    inputs = {path: digest(path) for path in paths}

    def original(path, limit=4 * 1024 * 1024):
        require(path.is_file() and 0 < path.stat().st_size <= limit, "Missing or oversized original " + path.name)
        data = path.read_bytes()
        checksum = sha256(data).hexdigest()
        require(inputs.setdefault(path, checksum) == checksum, "Original changed during melee collection: " + path.name)
        return data

    require(not initial_ess.samefile(ess) and not initial_skse.samefile(skse), "Expected distinct initial and produced pairs")
    state = decode(original(run / "state.json", 32 * 1024 * 1024))
    scenario, fixture = (decode(original(path)) for path in (declaration, fixture_path))
    require(state.get("gameEdition") == "se" and same(state["scenario"], scenario) and
            state.get("scenarioHash") == inputs[declaration] and isinstance(scenario.get("fixture"), dict),
            "Expected the pinned SE melee scenario and saved fixture")
    game, generation = state["game"], state["ownedWorldGeneration"]
    first_generation = state["initialWorldTransition"]["worldGeneration"]
    require(integer(game["pid"]) and integer(game["birth"]) and integer(generation, 2) and
            integer(first_generation) and generation == first_generation + 1 and integer(state["port"]) and
            game["path"].replace("\\", "/").casefold().endswith("/skyrimse.exe"), "Missing owned SE process or single reload")
    verify_executor(run, state, archive, original)
    paths = [resources / "settings.json", *sorted((resources / "profiles").glob("*.json"))]
    require(len(paths) > 1, "Expected the installed candidate's body profiles")
    for path in paths:
        original(path)
    verify_staged_resources(state, {path.relative_to(resources).as_posix().casefold(): inputs[path] for path in paths})
    journal = [(line, decode(row)) for line, row in enumerate(
        original(run / "steps.jsonl", 64 * 1024 * 1024).splitlines(), 1)]
    steps, first = accepted_melee_steps(run, state, journal, original)
    idle = NATIVE_WAIT_IDS[0] in steps
    captures = capture_payload(lambda name: steps[name]["row"], state, ess, skse, idle=idle)
    combat = attack_witness(fixture, captures["target"], captures["attack"], require_engine_hit=True)
    bootstrap = journal[:first - 1]
    prior_state = {**state, "ownedWorldGeneration": first_generation}
    expected_cell = verify_bootstrap(prior_state, bootstrap, initial_ess, initial_skse)
    cell = {"editorId": scenario["cell"], "formId": expected_cell}
    for step_name, proof in steps.items():
        if step_name.startswith("scene-"):
            scene = proof["row"]["result"]["scene"]["cell"]
            require(all(scene.get(key) == value for key, value in cell.items()), "Melee observations changed gameplay cell")
    _, prior_row = unique(bootstrap, lambda row: row.get("kind") == "inspect-dependencies-admitted", "pre-hit reader admission")
    keys = ("context", "providers", "modules")
    prior = verify_inspect_admission({**prior_state, "inspectDependencyAdmission": {key: prior_row[key] for key in keys}},
                                     game, first_generation, modules)
    post = verify_inspect_admission(state, game, generation, modules)
    post_line, _ = unique(journal, lambda row: row.get("kind") == "inspect-dependencies-admitted" and
                          all(same(row.get(key), post[key]) for key in keys), "post-load reader admission")
    require(steps[RELOAD]["line"] < post_line < steps[LIFECYCLE]["line"],
            "Post-load LP reader was not admitted before its original lifecycle read")
    host = prior["modules"]["devbench.dll"]
    capability = state["engineHitCapability"]
    world = {"runId": state["id"], "game": game, "worldGeneration": first_generation, "port": state["port"]}
    require(state["configuration"]["engine_hit_witness"]["devbenchSha256"] == inputs[modules["devbench.dll"]] and
            same(capability.get("world"), world) and same(capability.get("module"), host) and
            same(capability.get("worldEpoch"), combat["engineHit"]["worldEpoch"]), "Engine hit capability differs from the admitted host/world")
    unique(bootstrap, lambda row: row.get("kind") == "engine-hit-capability" and
           all(same(row.get(key), value) for key, value in capability.items()), "engine hit capability before attack")
    hit = steps[ATTACK]
    attack_lines = verify_capture(hit["phase"], state, hit["step"], hit["context"], world, combat["reference"],
                                  fixture["weapon"]["runtimeId"], host, hit["line"], hit["row"]["result"])
    native = verify_reload(state, steps, captures, game, first_generation, cell, ess, skse)
    waits, storage = {}, {}
    for name in (RESTORED_MORPH, IDLE_APPLIED) if idle else (RESTORED_MORPH,):
        proof = steps[name]
        response = proof["row"]["result"]
        morph = HIT_MORPH if name == RESTORED_MORPH else IDLE_MORPH
        line, _ = verify_storage(proof["phase"], proof["context"], proof["step"]["args"], response,
                                 morph, response["incarnation"]["runtimeHandle"])
        storage[morph] = {"line": line, "incarnation": response["incarnation"]}
    if idle:
        require(same(storage[HIT_MORPH]["incarnation"], storage[IDLE_MORPH]["incarnation"]),
                "Player RaceMenu storage crossed an unexpected load")
        require(set(state["gameWaitAttempts"]) == set(NATIVE_WAIT_IDS), "Expected only two owned native waits")
        for name in NATIVE_WAIT_IDS:
            proof = steps[name]
            waits[name] = verify_wait(proof["phase"], state, proof["step"]["args"], proof["row"]["result"],
                                      proof["context"], expected_cell)
    require(all(digest(path) == value for path, value in inputs.items()), "An original melee evidence input changed")
    captures["collection"] = {"runId": state["id"], "gameQualified": False, "worldBefore": first_generation,
        "worldAfter": generation, "nativeAttack": attack_lines, "nativeSaveLoad": native, "nativeWaits": waits,
        "storage": storage, "receipts": {name: {"line": step["line"], "files": step["files"]} for name, step in steps.items()},
        "inputs": {str(path): checksum for path, checksum in inputs.items()}}
    return captures


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for field in ("run", "ess", "skse", "output"):
        parser.add_argument(f"--{field}", type=Path, required=True)
    modern = ("scenario", "fixture", "initial-ess", "initial-skse", "resources", "devbench", "lp-dll", "lp-reader",
              "executor-archive")
    for field in modern:
        parser.add_argument(f"--{field}", type=Path)
    args = parser.parse_args()
    options = {field: getattr(args, field.replace("-", "_")) for field in modern}
    if any(options.values()):
        if not all(options.values()):
            parser.error("Receipt-aware collection requires " + ", ".join("--" + key for key in modern))
        files = {key: path.resolve() for key, path in options.items()}
        modules = {"devbench.dll": files["devbench"], "livingphysique.dll": files["lp-dll"],
                   "livingphysiquereadbackse.dll": files["lp-reader"]}
        result = collect_modern(args.run.resolve(), files["scenario"], files["fixture"], files["initial-ess"],
                                files["initial-skse"], args.ess.resolve(), args.skse.resolve(), files["resources"],
                                modules, files["executor-archive"])
    else:
        result = collect(args.run.resolve(), args.ess.resolve(), args.skse.resolve())
    with args.output.open("x", encoding="utf-8") as output:
        output.write(json.dumps(result, indent=2, allow_nan=False) + "\n")


if __name__ == "__main__":
    main()
