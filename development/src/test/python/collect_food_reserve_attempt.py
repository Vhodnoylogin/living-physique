"""Collect original Skyrim SE Inventory, waiting and food-reserve reload observations."""

import argparse
from hashlib import sha256
from itertools import combinations
import json
from pathlib import Path

from build_checkpoint_steps import APPLE, MORPH, PLAYER
from build_food_reserve_series import IDLE_DAYS, LEAN_MORPH, MEALS, build
from collect_actor_scope_attempt import verify_staged_resources
from collect_swim_attempt import verify_inspect_admission
from collect_swim_idle import unique, verify_bootstrap, verify_executor
from collect_swim_movement import decode, integer, same
from compare_live_meal import require
from compare_save_checkpoint import digest, verify_owned_load
from melee_hit_evidence import phase_tool
from scenario_receipts import accepted_response
from swim_fenced_hold import RECEIPT_REVISION
from swim_idle_wait_evidence import verify_wait
from swim_morph_storage import verify_storage
from swim_save_evidence import verify_owned_save


SAVE_TAGS = ("food-reserve-fed", "food-reserve-lean")
SAVE_STEPS = ("food-fed-save", "food-lean-save")
STORAGE_STEPS = {"food-fed-belly": MORPH, "food-lean-belly": MORPH, "food-lean-shape": LEAN_MORPH,
                 SAVE_TAGS[0] + "-restored-" + MORPH: MORPH, SAVE_TAGS[1] + "-restored-" + MORPH: MORPH,
                 SAVE_TAGS[1] + "-restored-" + LEAN_MORPH: LEAN_MORPH}


def check_inventory_sample(raw, count, cell):
    require(type(raw) is dict and raw.get("contract") == "devbench.inventory_menu" and
            same(raw.get("schemaVersion"), 1) and raw.get("phase") == "skse_ui_task" and
            integer(raw.get("sampleId")), "Expected a fresh original UI-queue Inventory sample")
    inventory, item = raw.get("inventory", {}), raw.get("item", {})
    require(type(inventory) is dict and inventory.get("open") is True and raw.get("worldPaused") is True and
            inventory.get("inputBlocked") is False and inventory.get("pausesGame") is True and
            type(inventory.get("freezeFramePause")) is bool and raw.get("worldCellFormId") == cell,
            "Original Inventory sample was closed, unpaused, blocked or outside the gameplay cell")
    require(type(item) is dict and item.get("formId") == APPLE and item.get("ownerFormId") == PLAYER["reference"] and
            item.get("formType") == "ALCH" and item.get("food") is True and item.get("poison") is False and
            same(item.get("count"), count), "Original Inventory sample does not show the expected player apple count")
    return raw["sampleId"]


def collect_meal(phase, step, context, line, response, state, ordinal, cell, previous_sample=0):
    request = step["args"]["request"]
    record = state["seInventoryActions"][request["actionId"]]
    require(record.get("status") == "completed" and record.get("inputState") == "acknowledged" and
            record.get("keyboardNeutral") is True and same(record.get("request"), request) and
            same(record.get("result"), response), "Missing exact original Inventory consumption action")
    taps = [(n, row) for n, row in phase if row.get("kind") in ("tool", "tool-error") and row.get("tool") == "input" and
            row.get("args", {}).get("action") not in {"status", "capabilities"}]
    tap = phase_tool(taps, context, "input", record["input"], record["inputReceipt"], "original ordinary food input")
    require(len(taps) == 1 and record["input"].get("action") == "tapUi" and
            same(record["inputReceipt"], response["inputReceipt"]) and
            same(record["beforeDispatchObservation"], response["beforeObservation"]),
            "One original food tap is required between paused Inventory observations")
    native_args = {"itemFormId": APPLE}
    before, after = (response[name] for name in ("beforeObservation", "afterObservation"))
    start = phase_tool(phase, context, "inventory_menu", {**native_args, "navigation": True},
                       before.get("providerObservation"), "Inventory UI read before the apple tap")
    end = phase_tool(phase, context, "inventory_menu", native_args, after.get("providerObservation"),
                     "Inventory UI read after the apple tap")
    require(start < tap < end < line, "Original Inventory witness and tap are out of order")

    earlier_count = MEALS - ordinal + 1
    witnesses = []
    for at, row in phase:
        if not start <= at <= end or row.get("tool") != "inventory_menu":
            continue
        require(row.get("kind") == "tool" and same(row.get("scenarioStep"), context) and
                same(row.get("args"), {**native_args, "navigation": True} if at < tap else native_args),
                "An intervening Inventory sample failed or crossed the accepted apple input")
        count = earlier_count - int(at == end)
        sample = check_inventory_sample(row.get("result"), count, cell)
        require(sample > previous_sample, "Original Inventory witness reused a stale sample")
        witnesses.append({"line": at, "sampleId": sample, "count": count})
        previous_sample = sample

    for observed in (before, after):
        raw = observed["providerObservation"]
        projected = {key: raw[key] for key in ("sampleId", "worldCellFormId", "worldPaused", "item")}
        projected.update({key: raw["inventory"].get(key) for key in
                          ("open", "inputBlocked", "pausesGame", "freezeFramePause", "selection")})
        require(all(same(observed["menu"].get(key), value) for key, value in projected.items()),
                "Accepted Inventory result disagrees with its original native sample")
    require(same(before["providerObservation"]["inventory"]["selection"], {"status": "selected", "formId": APPLE}),
            "The apple was not selected in the original paused pre-input Inventory")
    return {"tapLine": tap, "samples": witnesses}


def verify_food_loads(state, phases, cell, first_generation, pairs):
    game = state["game"]
    require(set(state["ownedSaves"]) == set(SAVE_TAGS) and len(state["ownedLoadHistory"]) == 2,
            "Expected distinct owned fed and lean saves and reloads")
    result = {}
    for ordinal, (tag, name, transition, pair) in enumerate(
            zip(SAVE_TAGS, SAVE_STEPS, state["ownedLoadHistory"], pairs, strict=True), 1):
        saved, loading = phases[name], phases[tag + "-load"]
        lifecycle = phases[tag + "-lifecycle"]["response"]
        require(same(loading["response"], lifecycle), "Independent LP food lifecycle observation changed")
        receipt = saved["response"]
        record = state["ownedSaves"][tag]
        verify_owned_save(record, receipt, *pair, producer_revision=RECEIPT_REVISION, game=game,
                          world_generation=first_generation, destination_cell=cell)
        generation = verify_owned_load(transition, lifecycle["lifecycle"], receipt["save"], tag=tag, label=tag)
        require(generation == first_generation + ordinal and same(transition["beforeGame"], game) and
                same(transition.get("destinationCell"), cell), "Food reload crossed its owned world or destination cell")
        intent = transition["loadIntent"]
        save_line, _ = unique(game_commands(saved["phase"]), lambda row: row.get("kind") == "tool" and
            row.get("args") == {"action": "save", "name": record["requestedStem"]} and
            same(row.get("scenarioStep"), saved["context"]), "original food checkpoint save")
        load_line = phase_tool(game_commands(loading["phase"]), loading["context"], "game", {
            "action": "load", "name": record["stem"], "dir": intent["directory"]}, intent["receipt"], "original food reload")
        done, _ = unique(loading["phase"], lambda row: row.get("kind") == "owned-load-completed" and
                         same(row.get("transition"), transition) and same(row.get("scenarioStep"), loading["context"]),
                         "original food reload completion")
        require(save_line < saved["line"] < load_line < done < loading["line"], "Food save/load journal order changed")
        storage_prefix = tag + "-restored-"
        result[tag] = {"ess": str(pair[0]), "skse": str(pair[1]), "saveReceipt": receipt, "transition": transition,
                       "lifecycle": lifecycle, "restoredPlayer": phases[tag + "-restored-player"]["response"],
                       "restoredScene": phases[tag + "-scene"]["response"]["scene"],
                       "restoredStorage": {morph: phases[step]["row"] for step, morph in STORAGE_STEPS.items()
                                           if step.startswith(storage_prefix)}}
    return result


def game_commands(phase):
    return [(line, row) for line, row in phase if row.get("kind") in ("tool", "tool-error") and
            row.get("tool") == "game" and row.get("args", {}).get("action") != "list"]


def validate_phase(name, phase):
    load_names = tuple(tag + "-load" for tag in SAVE_TAGS)
    allowed_input = name.startswith(("select-apple-", "consume-apple-")) or name in (
        "food-inventory-open", "food-inventory-close", *load_names)
    require(len(game_commands(phase)) == int(name in (*SAVE_STEPS, *load_names)),
            "Unexpected native game command count in " + name)
    for _, row in phase:
        if row.get("kind") not in ("tool", "tool-error"):
            continue
        name_in_tool, args = row.get("tool"), row.get("args", {})
        action, script = args.get("action"), args.get("script", "").casefold()
        lp_reads = script not in {"livingphysique", "nioverride"} or (
            name in STORAGE_STEPS and action == "call" and args.get("function") == "GetBodyMorph")
        require(name_in_tool not in {"console", "driver"} and
                (name_in_tool != "input" or action in {"capabilities", "status"} or allowed_input) and
                (name_in_tool != "wait" or name.startswith("lp-food-idle-day-")) and
                (name_in_tool != "papyrus" or lp_reads), "Unlisted food reserve mutation in " + name)


def collect(run, declaration, initial, pairs, resources, modules, archive):
    pins = {path: digest(path) for path in (*initial, *pairs[0], *pairs[1], *modules.values())}
    require(all(not left.samefile(right) for triplet in zip(initial, *pairs, strict=True)
                for left, right in combinations(triplet, 2)), "Initial, fed and lean files must be distinct")

    def original(path, limit=4 * 1024 * 1024):
        require(path.is_file() and 0 < path.stat().st_size <= limit, "Missing or oversized original " + path.name)
        data = path.read_bytes()
        checksum = sha256(data).hexdigest()
        require(pins.setdefault(path, checksum) == checksum, "Food reserve evidence changed while reading " + path.name)
        return data

    state = decode(original(run / "state.json", 32 * 1024 * 1024))
    scenario = decode(original(declaration))
    mode = scenario["nutritionMode"]
    require(state.get("gameEdition") == "se" and state.get("scenarioHash") == pins[declaration] and
            same(state["scenario"], scenario) and same(scenario, build(scenario["cell"], scenario["fixture"], mode,
                scenario["skyuiCategoryFlag"], fixture_day=scenario.get("fixtureDay"))), "Need the original LP food reserve declaration")
    game, first = state["game"], state["initialWorldTransition"]["worldGeneration"]
    require(integer(game["pid"]) and integer(game["birth"]) and integer(first) and integer(state["port"]) and
            game["path"].replace("\\", "/").casefold().endswith("/skyrimse.exe") and state["ownedWorldGeneration"] == first + 2,
            "Expected one SE game process and both owned food checkpoint reloads")
    verify_executor(run, state, archive, original)
    files = [resources / "settings.json", *sorted((resources / "profiles").glob("*.json"))]
    require(len(files) > 1 and decode(original(files[0]))["nutrition"]["mode"] == mode,
            "Use the installed food-mode settings and exact profile files")
    for file in files[1:]:
        original(file)
    verify_staged_resources(state, {file.relative_to(resources).as_posix().casefold(): pins[file] for file in files})
    journal = [(line, decode(data)) for line, data in enumerate(
        original(run / "steps.jsonl", 64 * 1024 * 1024).splitlines(), 1)]
    phases = [(line, row) for line, row in journal if row.get("kind") == "phase"]
    steps = scenario["steps"]
    starts = [unique(phases, lambda row: row.get("name") == "scenario: " + item["name"], item["name"] + " phase")[0]
              for item in steps]
    require(starts == sorted(set(starts)), "Food reserve phases are out of order")
    previous = {**state, "ownedWorldGeneration": first}
    form = verify_bootstrap(previous, journal[:starts[0] - 1], *initial)
    cell = {"editorId": scenario["cell"], "formId": form}
    accepted = {}
    for index, (start, item) in enumerate(zip(starts, steps, strict=True)):
        name = item["name"]
        end = next((line for line, _ in phases if line > start), len(journal) + 1)
        require(index == len(steps) - 1 or end == starts[index + 1], "Unlisted phase in food reserve scenario")
        phase = journal[start:end - 1]
        validate_phase(name, phase)
        response, context, receipt, reply = accepted_response(run, state, index, original)
        line = phase_tool(phase, context, item["tool"], item["args"], response, name + " accepted results")
        if item["args"] == {"operation": "state.read"}:
            scene = response["scene"]
            scene_line = phase_tool(phase, context, "inspect", {"kind": "scene"}, scene, name + " independent scene")
            require(scene_line < line and scene.get("playerLoaded") is True and
                    all(scene["cell"].get(key) == value for key, value in cell.items()), "Food reserve scene changed its gameplay cell")
        if name in STORAGE_STEPS:
            verify_storage(phase, context, item["args"], response, STORAGE_STEPS[name], response["incarnation"]["runtimeHandle"])
        accepted[name] = {"step": item, "phase": phase, "context": context, "line": line, "response": response,
                          "row": journal[line - 1][1], "files": [receipt.name, reply.name]}
    for offset, tag in enumerate(("", *SAVE_TAGS)):
        generation = first + offset
        n, record = unique(journal, lambda row: row.get("kind") == "inspect-dependencies-admitted" and
                           row["context"].get("worldGeneration") == generation, "reader admission for the food world")
        full = {key: record[key] for key in ("context", "modules", "providers")}
        verify_inspect_admission({**state, "inspectDependencyAdmission": full}, game, generation, modules)
        if not tag:
            require(n < starts[0], "LP reader must be admitted before food collection")
        else:
            require(accepted[tag + "-load"]["line"] < n < accepted[tag + "-lifecycle"]["line"],
                    "LP reader was not readmitted after the food checkpoint load")
    verify_inspect_admission(state, game, first + 2, modules)
    meals, waits = [], []
    previous_sample = 0
    for ordinal in range(1, MEALS + 1):
        meal = accepted[f"consume-apple-{ordinal}"]
        inventory = collect_meal(meal["phase"], meal["step"], meal["context"], meal["line"], meal["response"],
                                 state, ordinal, form, previous_sample)
        previous_sample = inventory["samples"][-1]["sampleId"]
        meals.append({"consume": meal["response"], "player": accepted[f"committed-apple-{ordinal}"]["response"],
                      "inventoryWitness": inventory})
    require(set(state["gameWaitAttempts"]) == {f"lp-food-idle-day-{index}" for index in range(1, IDLE_DAYS + 1)},
            "Expected exactly the declared ordinary food depletion waits")
    for day in range(1, IDLE_DAYS + 1):
        wait = accepted[f"lp-food-idle-day-{day}"]
        verify_wait(wait["phase"], previous, wait["step"]["args"], wait["response"], wait["context"], form)
        waits.append(wait["row"])
    checkpoints = verify_food_loads(state, accepted, cell, first, pairs)
    require(all(digest(path) == expected for path, expected in pins.items()), "An original food reserve input changed")
    return {"nutritionMode": mode, "beforePlayer": accepted["food-before-player"]["response"], "meals": meals,
            "fedPlayer": accepted["food-fed-player"]["response"], "leanPlayer": accepted["food-lean-player"]["response"],
            "scenes": {key: accepted["food-scene-" + label]["response"]["scene"] for key, label in [
                ("beforeInventory", "before-inventory"), ("afterInventory", "after-inventory"), ("afterWait", "after-waits")]},
            "waits": waits, "fedMorph": accepted["food-fed-belly"]["row"], "leanMorph": accepted["food-lean-belly"]["row"],
            "leanShape": accepted["food-lean-shape"]["row"], "checkpoints": checkpoints,
            "collection": {"runId": state["id"], "gameQualified": False, "inputs": {str(path): sha for path, sha in pins.items()},
                           "receipts": {name: {"line": item["line"], "files": item["files"]} for name, item in accepted.items()}}}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("run", "scenario", "initial-ess", "initial-skse", "fed-ess", "fed-skse", "lean-ess", "lean-skse", "resources",
                 "devbench", "lp-dll", "lp-reader", "executor-archive", "output"):
        parser.add_argument("--" + name, required=True, type=lambda value: Path(value).resolve())
    args = parser.parse_args()
    modules = {"devbench.dll": args.devbench, "livingphysique.dll": args.lp_dll, "livingphysiquereadbackse.dll": args.lp_reader}
    result = collect(args.run, args.scenario, (args.initial_ess, args.initial_skse),
                     ((args.fed_ess, args.fed_skse), (args.lean_ess, args.lean_skse)), args.resources, modules, args.executor_archive)
    with args.output.open("x", encoding="utf-8") as output:
        output.write(json.dumps(result, indent=2, allow_nan=False) + "\n")


if __name__ == "__main__":
    main()
