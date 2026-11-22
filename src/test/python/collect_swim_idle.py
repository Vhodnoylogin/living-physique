"""Collect original stock HIMBO dry-idle evidence and replay it through native LP."""

import argparse
from hashlib import sha256
import json
from pathlib import Path
import re
import subprocess
from zipfile import ZipFile

from build_checkpoint_steps import PLAYER
from build_swim_idle_steps import WAIT_IDS, build
from collect_swim_attempt import verify_inspect_admission
from collect_swim_movement import PROVIDER, decode, integer, same
from compare_live_meal import number, require
from compare_observed_activity import MAX_DAY
from compare_save_checkpoint import digest
from compare_swim_idle import compare
from scenario_receipts import accepted_response
from swim_fenced_hold import RECEIPT_REVISION
from swim_idle_wait_evidence import verify_wait
from swim_morph_storage import STORAGE_READS, WITNESSES, verify_storage


EXECUTOR_ARCHIVE_SHA256 = "5ae7b304ba383f41b378bec377a8e63bc72bc2c37a26dcb851d778845b43e614"


def unique(rows, match, label):
    matches = [(line, row) for line, row in rows if match(row)]
    require(len(matches) == 1, f"Expected one original {label}")
    return matches[0]


def verify_bootstrap(state, rows, ess, skse):
    fixture = state["scenario"]["fixture"]
    cell = state["scenario"]["cell"]
    game, generation = state["game"], state["ownedWorldGeneration"]
    intent, transition = state["initialFixtureLoadIntent"], state["initialWorldTransition"]
    readiness = state["gameplayBootstrap"]
    require(same(state["fixture"], fixture) and same(intent["fixture"], fixture) and same(intent["game"], game) and
            intent.get("requestAttempted") is True and intent.get("acknowledged") is True and
            intent["receipt"].get("queued") is True and intent["receipt"].get("name") == fixture["saveStem"],
            "Original fixture load does not identify the pinned pair or owned process")
    for path, extension, magic in ((ess, "ess", b"TESV_SAVEGAME"), (skse, "skse", b"SKSE")):
        require(path.name == f"{fixture['saveStem']}.{extension}" and digest(path) == fixture[extension + "Sha256"],
                "Fixture bytes do not match the original loaded pair")
        with path.open("rb") as stream:
            require(stream.read(len(magic)) == magic, "Invalid pinned " + extension + " header")
    require(transition.get("mode") == "fixture" and transition.get("completed") is True and
            same(transition["beforeGame"], game) and same(transition["afterGame"], game) and
            transition["worldGeneration"] == generation and readiness.get("completed") is True and
            readiness.get("loadedFixture") is True and readiness.get("cell") == cell,
            "Native bootstrap did not complete the owned fixture load")
    loaded = [event["data"].get("event", event["data"].get("type")) for event in transition["events"]
              if event.get("topic") == "lifecycle"]
    require([name for name in loaded if name in ("preLoadGame", "postLoadGame", "newGame")] == ["preLoadGame", "postLoadGame"],
            "Expected one native pre/post fixture load")
    skipped, _ = unique(rows, lambda row: row.get("kind") == "gameplay-cell-transition-skipped" and row.get("cell") == cell,
                        "no-transfer fixture witness")
    ready, _ = unique(rows, lambda row: row.get("kind") == "initial-world-completed" and same(row.get("transition"), transition),
                      "completed native world transition")
    load, _ = unique(rows, lambda row: row.get("kind") == "tool" and row.get("tool") == "game" and
                     same(row.get("args"), {"action": "load", "name": fixture["saveStem"]}) and
                     same(row.get("result"), intent["receipt"]), "native fixture load call")
    require(load < skipped < ready and transition["scene"]["cell"]["editorId"] == cell and
            readiness["scene"]["cell"] == transition["scene"]["cell"] and
            not any(row.get("tool") == "console" for line, row in rows if load < line <= ready),
            "Pinned fixture was replaced by a cell transfer")
    return transition["scene"]["cell"]["formId"]


def verify_executor(run, state, archive, original):
    require(sha256(original(archive, 16 * 1024 * 1024)).hexdigest() == EXECUTOR_ARCHIVE_SHA256,
            "Expected the reviewed 4b29 executor archive")
    with ZipFile(archive) as package:
        require(package.comment.decode() == RECEIPT_REVISION, "Executor archive has the wrong source revision")
        source = {Path(name).name: sha256(package.read(name)).hexdigest() for name in package.namelist()
                  if name.startswith("skyrim_autotest/") and name.count("/") == 1 and Path(name).suffix in {".py", ".h", ".json"}}
    require(same(state.get("executorHashes"), source) and
            all(sha256(original(run / "executor-source" / name)).hexdigest() == value for name, value in source.items()),
            "Original attempt differs from the exact reviewed executor source")


def collect(run, ess, skse, modules, observer, executor_archive):
    inputs = {str(path): digest(path) for path in (ess, skse, *modules.values(), observer, executor_archive)}

    def original(path, limit=4 * 1024 * 1024):
        require(path.is_file() and 0 < path.stat().st_size <= limit, "Missing or oversized original " + path.name)
        data = path.read_bytes()
        pin = sha256(data).hexdigest()
        require(inputs.setdefault(str(path), pin) == pin, "Original changed while collecting " + path.name)
        return data

    state = decode(original(run / "state.json", 32 * 1024 * 1024))
    verify_executor(run, state, executor_archive, original)
    scenario = state["scenario"]
    require(state.get("gameEdition") == "se" and same(scenario, build(scenario["cell"], scenario["fixture"], scenario["fixtureDay"])),
            "Original attempt does not match the exact stock dry-idle scenario")
    game, generation = state["game"], state["ownedWorldGeneration"]
    require(integer(game["pid"]) and integer(game["birth"]) and integer(generation) and integer(state["port"]) and
            game["path"].replace("\\", "/").casefold().endswith("/skyrimse.exe"), "Missing owned SE process")
    admission = verify_inspect_admission(state, game, generation, modules)
    lines = original(run / "steps.jsonl", 64 * 1024 * 1024).splitlines()
    journal = [(line, decode(row)) for line, row in enumerate(lines, 1)]
    phases = [(line, row) for line, row in journal if row.get("kind") == "phase"]
    first, _ = unique(phases, lambda row: row.get("name") == "scenario: sceneIdleStart", "first idle phase")
    bootstrap_rows = [(line, row) for line, row in journal if line < first]
    cell = verify_bootstrap(state, bootstrap_rows, ess, skse)
    unique(bootstrap_rows, lambda row: row.get("kind") == "inspect-dependencies-admitted" and
           all(same(row.get(key), value) for key, value in admission.items()), "LP reader admission before idle")
    require(isinstance(cell, str) and re.fullmatch(r"0x[0-9A-F]{8}", cell) and cell != "0x00000000",
            "Dry fixture has no canonical cell")

    results, waits, storage, receipt_files = {}, {}, {}, {}
    previous_line, previous_sample, dry_identity = first - 1, None, None
    actor_handle = None
    for index, step in enumerate(scenario["steps"]):
        name, tool, args = (step[key] for key in ("name", "tool", "args"))
        begin, _ = unique(phases, lambda row: row.get("name") == "scenario: " + name, name + " phase")
        end = next((line for line, _ in phases if line > begin), len(journal) + 1)
        require(previous_line < begin, "Idle scenario phases are out of order")
        phase = journal[begin:end - 1]
        response, context, *paths = accepted_response(run, state, index, original)
        receipt_files[name] = [str(path) for path in paths]
        results[name] = response
        actual = [(line, row) for line, row in phase if same(row.get("scenarioStep"), context)]
        if tool == "test-extension":
            provider = response["evidence"]["provider"]
            raw = response["result"]
            sample = raw["sample"]
            cursor = provider["sample"]
            ident = (raw["player"]["runtimeHandle"], raw["cell"]["worldspaceFormId"], cursor["epoch"])
            actor_handle = ident[0]
            require(provider.get("identifier") == PROVIDER and provider["module"]["sha256"] == inputs[str(observer)] and
                    same(cursor.get("game"), game) and cursor.get("worldGeneration") == generation and
                    raw["process"]["pid"] == game["pid"] and raw["process"]["createdFileTime100ns"] == game["birth"] and
                    raw.get("protocol") == "player-locomotion/1" and raw.get("runtimeVersion") == "1.7.104.0" and
                    raw.get("available") is True and raw["player"]["formId"] == PLAYER["reference"] and
                    raw["player"]["baseFormId"] == PLAYER["base"] and raw["player"]["loaded3D"] is True and
                    raw["cell"]["formId"] == cell and integer(actor_handle) and
                    same(raw["locomotion"], {"moving": False, "swimming": False}) and
                    all(raw["ui"].get(field) is False for field in ("paused", "blockingMenu", "freezeTime")),
                    "Dry observation changed player, cell, process or motion state")
            current = (sample["sequence"], sample["producerMonotonicNs"])
            require(current == (cursor["sequence"], cursor["clock"]) and
                    (dry_identity is None or ident == dry_identity) and
                    (previous_sample is None or all(a > b for a, b in zip(current, previous_sample, strict=True))),
                    "Dry observations replayed or changed native actor identity")
            dry_identity, previous_sample = ident, current
            raw_line, _ = unique(actual, lambda row: row.get("tool") == "inspect" and row.get("kind") == "tool" and
                                 row["args"].get("kind") == PROVIDER and
                                 row["args"].get("requestNonce") == sample["requestNonce"] and same(row.get("result"), raw),
                                 "native dry observation")
            last, _ = unique(actual, lambda row: row.get("kind") == "test-extension-returned" and
                             same(row.get("extension"), response["extension"]) and
                             same(row.get("evidence"), response["evidence"]), "dry extension result")
            require(raw_line < last, "Native dry observation followed the returned response")
        else:
            last, _ = unique(actual, lambda row: row.get("kind") == "tool" and row.get("tool") == tool and
                             same(row.get("args"), args) and same(row.get("result"), response), name + " tool result")
        if name.startswith("scene"):
            unique(actual, lambda row: row.get("kind") == "tool" and row.get("tool") == "inspect" and
                   row.get("args") == {"kind": "scene"} and same(row.get("result"), response["scene"]), "idle scene read")
            require(response["world"]["ready"] is True and response["scene"].get("playerLoaded") is True and
                    response["scene"]["cell"]["formId"] == cell and number(response["scene"]["daysPassed"], 0, MAX_DAY),
                    "Idle scene changed cell or lacks playable calendar")
        if name in WAIT_IDS:
            waits[name] = verify_wait(phase, state, args, response, context, cell)
        if "-storage-" in name:
            morph = name.rsplit("-storage-", 1)[1]
            _, storage[name] = verify_storage(phase, context, args, response, morph, actor_handle)
        for line, row in journal[previous_line:last]:
            if row.get("kind") not in ("tool", "tool-error"):
                continue
            target, request = row.get("tool"), row.get("args", {})
            if target == "wait":
                require(name in WAIT_IDS and line == waits[name]["lines"]["native"], "Unlisted game wait")
            elif target == "papyrus":
                require((name == "maleHimboFixture" or "-storage-" in name) and request.get("action") == "call" and
                        (request.get("script"), request.get("function")) in STORAGE_READS, "Unlisted Papyrus call during idle")
            else:
                require(target not in {"console", "driver"} and (target not in {"game", "menu"} or request.get("action") == "list") and
                        (target != "input" or request.get("action") in {"status", "capabilities"}), "Unlisted idle mutation")
        previous_line = last

    require(set(state["gameWaitAttempts"]) == set(WAIT_IDS) and
            len({item["result"]["incarnation"]["sessionId"] for item in storage.values()}) == 1 and
            len({item["result"]["incarnation"]["loadGeneration"] for item in storage.values()}) == 1,
            "Unexpected game wait or native player load during the idle run")
    resource_root = "/skse/plugins/livingphysique/"
    resources = [(row["destination"].replace("\\", "/").casefold().split(resource_root)[1], row["sha256"])
                 for row in state["stagedPlugins"] if resource_root in row["destination"].replace("\\", "/").casefold()]
    require(len(dict(resources)) == len(resources), "Staged LP resources contain duplicate destinations")
    scene_day = lambda name: results[name]["scene"]["daysPassed"]
    capture = {"runId": state["id"], "game": game, "worldGeneration": generation, "cell": cell,
               "players": {"trained": results["trainedPlayer"], "trainedAfterStorage": results["trainedAfterStoragePlayer"],
                           "waits": [results[f"idleDay{index}Player"] for index in range(1, 5)],
                           "idle": results["idlePlayer"], "idleAfterStorage": results["idleAfterStoragePlayer"]},
               "calendarDays": {"start": scene_day("sceneIdleStart"), "end": scene_day("sceneIdleEnd"),
                                "waits": [[scene_day(f"sceneBeforeIdleDay{index}"), scene_day(f"sceneAfterIdleDay{index}")]
                                          for index in range(1, 5)]},
               "waits": [results[name]["wait"] for name in WAIT_IDS], "waitEvidence": waits,
               "trainedStorage": {name: storage["trained-storage-" + name] for name in WITNESSES},
               "idleStorage": {name: storage["idle-storage-" + name] for name in WITNESSES},
               "stepReceipts": receipt_files, "inputs": inputs, "stagedResourcePins": dict(resources),
               "fixture": scenario["fixture"], "fixtureDay": scenario["fixtureDay"]}
    require(all(digest(Path(path)) == pin for path, pin in inputs.items()), "An original idle input changed during collection")
    return capture


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("run", "ess", "skse", "lp-dll", "lp-reader-dll", "devbench-dll", "observer-dll", "executor-archive",
                 "native", "inspector", "resources", "output"):
        parser.add_argument("--" + name, required=True, type=Path)
    parser.add_argument("--swim-skse", type=Path,
                        help="Optional earlier swim co-save, to check only native numerical continuity")
    args = parser.parse_args()
    modules = {"devbench.dll": args.devbench_dll.resolve(), "livingphysique.dll": args.lp_dll.resolve(),
               "livingphysiquereadbackse.dll": args.lp_reader_dll.resolve()}
    capture = collect(args.run.resolve(), args.ess.resolve(), args.skse.resolve(), modules, args.observer_dll.resolve(),
                      args.executor_archive.resolve())
    settings = args.resources / "settings.json"
    profiles = sorted((args.resources / "profiles").glob("*.json"))
    require(capture["stagedResourcePins"] == {
        path.relative_to(args.resources).as_posix().casefold(): digest(path) for path in (settings, *profiles)},
        "Replay settings or profiles differ from the original attempt's staged LP resources")
    inputs = (settings, *profiles, args.native, args.inspector, *((args.swim_skse,) if args.swim_skse else ()))
    capture["inputs"].update({str(path.resolve()): digest(path) for path in inputs})

    def inspect(path):
        if path is None:
            return None
        return decode(subprocess.run([str(args.inspector.resolve()), str(path.resolve()), "--player-replay"],
                                     capture_output=True, check=True, timeout=15).stdout)

    config = {"settings": decode(settings.read_bytes()), "profiles": [decode(path.read_bytes()) for path in profiles]}
    result = compare(capture, inspect(args.skse), [str(args.native.resolve())], config, swim_decoded=inspect(args.swim_skse))
    require(all(digest(Path(path)) == pin for path, pin in capture["inputs"].items()), "Original idle evidence changed during replay")
    with args.output.open("x", encoding="utf-8") as report:
        json.dump({"report": result, "capture": capture}, report, indent=2, allow_nan=False)
        report.write("\n")


if __name__ == "__main__":
    main()
