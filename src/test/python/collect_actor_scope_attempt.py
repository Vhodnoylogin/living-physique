"""Compare one owned SE actor-scope attempt against the native LP Workbench."""

import argparse
from hashlib import sha256
import json
from pathlib import Path

import actor_scope_guarded_evidence as guarded
from actor_scope_matrix import STARTUP, configurations
from actor_scope_workload import compare_observations, prepare_expectations, receipt_scenario
from collect_swim_attempt import verify_inspect_admission
from collect_swim_idle import EXECUTOR_ARCHIVE_SHA256, unique, verify_bootstrap, verify_executor
from collect_swim_movement import decode, integer, same
from compare_live_meal import number, require
from compare_save_checkpoint import digest
from inventory_movie_evidence import PHOTO_ARCHIVE_SHA, PHOTO_PLAN_ARCHIVE_SHA, REGIONAL_PHOTO_ARCHIVE_SHA, reviewed_executor
from scenario_receipts import accepted_response, canonical
from swim_morph_storage import STORAGE_READS, verify_storage


def verify_staged_resources(state, expected):
    root = "/skse/plugins/livingphysique/"
    rows = []
    for row in state["stagedPlugins"]:
        dest = row["destination"].replace("\\", "/").casefold()
        if root in dest:
            rows.append((dest.split(root, 1)[1], row["sha256"]))
    require(len(rows) == len(expected) and dict(rows) == expected,
            "Staged LP settings or profiles differ from the expected scope resources")


def startup_from_log(run, state, original):
    evidence = run / "evidence"
    raw = original(evidence / "manifest.json")
    require(state["finalCollectionCheckpoint"]["manifestSha256"] == sha256(raw).hexdigest() and
            state.get("collectionComplete") is True, "Expected the finalized pre-restoration evidence manifest")
    log = "LivingPhysique.log"
    _, entry = unique(enumerate(decode(raw)), lambda row: row.get("name") == log, "Living Physique log")
    data = original(evidence / log, 64 * 1024 * 1024)
    launch = state["launchIntents"]["game"]["at"]
    require(entry.get("kind") == "skse-log" and entry.get("fresh") is True and
            entry.get("bytes") == len(data) and entry.get("sha256") == sha256(data).hexdigest() and
            number(entry.get("mtime"), launch - 1, 2**63),
            "LP log is missing, stale or differs from the collected original")
    _, line = unique(enumerate(data.decode("utf-8-sig").splitlines()),
                     lambda text: STARTUP.search(text) is not None, "LP startup line")
    return line


def checked_rows(run, state, journal, original, fixture, expected, *, guarded_ids=None):
    steps = state["scenario"]["steps"]
    phases = [(line, row) for line, row in journal if row.get("kind") == "phase"]
    indices = [unique(phases, lambda row: row.get("name") == "scenario: " + step["name"], step["name"] + " phase")[0]
               for step in steps]
    require(indices == sorted(indices), "Original actor scope phases are out of order")
    rows, receipts, native_incarnations = [], {}, set()
    for index, step in enumerate(steps):
        name, tool, args = step["name"], step["tool"], step["args"]
        begin = indices[index]
        end = next((line for line, _ in phases if line > begin), len(journal) + 1)
        require(index + 1 == len(steps) or end == indices[index + 1],
                "Unexpected phase between declared actor scope steps")
        phase = journal[begin:end - 1]
        result, context, receipt, reply = accepted_response(run, state, index, original)
        accepted_line, accepted = unique(phase, lambda row: row.get("kind") == "tool" and row.get("tool") == tool and
            same(row.get("args"), args) and same(row.get("result"), result) and same(row.get("scenarioStep"), context),
            name + " accepted result")
        if guarded_ids is not None and tool == "inspect" and args.get("kind") == guarded.PROVIDER:
            admission_hash = sha256(canonical(state["inspectDependencyAdmission"])).hexdigest()
            guarded.guarded_read(phase, state, args, context, accepted_line, admission_hash, guarded_ids)
        if tool == "platform":
            role = name.split("-", 1)[0]
            incarnation = result["incarnation"]
            native_incarnations.add((incarnation["sessionId"], incarnation["loadGeneration"]))
            verify_storage(phase, context, args, result, args["request"]["morph"], incarnation["runtimeHandle"],
                           identity=fixture["actors"][role], sex=expected[role]["sex"])
        for line, row in phase:
            if row.get("kind") not in ("tool", "tool-error"):
                continue
            target, request = row.get("tool"), row.get("args", {})
            if target == "papyrus":
                allowed = line == accepted_line and tool == "papyrus"
                allowed = allowed or (tool == "platform" and request.get("action") == "call" and
                                      (request.get("script"), request.get("function")) in STORAGE_READS and
                                      row.get("scenarioStep", {}).get("receiptId") == context["receiptId"])
                require(allowed, "Unexpected Papyrus call during actor scope workload")
            elif target == "platform":
                require(tool == "platform" and same(request, args) and
                        row.get("scenarioStep", {}).get("receiptId") == context["receiptId"],
                        "Unexpected platform operation during actor scope workload")
            else:
                require(target in {"inspect", "game", "menu", "input"} and
                        (target not in {"game", "menu"} or request.get("action") == "list") and
                        (target != "input" or request.get("action") in {"status", "capabilities"}),
                        "Unexpected game mutation during actor scope workload")
        rows.append(accepted)
        receipts[name] = {"journalLine": accepted_line, "receipt": receipt.name, "response": reply.name}
    require(len(native_incarnations) == 1, "RaceMenu storage observations crossed an engine load")
    return rows, receipts, indices[0]


def collect(run, declaration, fixture_path, ess, skse, stock_resources, overlay_path, case, native, modules, archive):
    inputs = {path: digest(path) for path in (ess, skse, native, *modules.values())}

    def original(path, limit=4 * 1024 * 1024):
        require(path.is_file() and 0 < path.stat().st_size <= limit, "Missing or oversized original " + path.name)
        data = path.read_bytes()
        pin = sha256(data).hexdigest()
        require(inputs.setdefault(path, pin) == pin, "Original changed during collection: " + path.name)
        return data

    fixture, installed = (decode(original(path)) for path in (fixture_path, overlay_path))
    stock = decode(original(stock_resources / "settings.json"))
    profiles = sorted((stock_resources / "profiles").glob("*.json"))
    require(bool(profiles), "Expected packaged body profiles")
    cases = {name: (settings, selected) for name, settings, selected in configurations(stock)}
    overlay, selected = cases[case]
    require(same(installed, overlay), "Settings differ from the chosen independent actor switches")
    expected = prepare_expectations([str(native)], {"settings": stock, "profiles": [decode(original(p)) for p in profiles]},
                                    fixture)
    scenario = decode(original(declaration))
    state = decode(original(run / "state.json", 32 * 1024 * 1024))
    require(state.get("gameEdition") == "se" and same(scenario, receipt_scenario(fixture, case, expected, selected)) and
            same(state.get("scenario"), scenario) and state.get("scenarioHash") == inputs[declaration],
            "Run is not bound to the generated SE actor scope scenario")
    game, generation = state["game"], state["ownedWorldGeneration"]
    require(integer(game["pid"]) and integer(game["birth"]) and integer(generation) and integer(state["port"]) and
            game["path"].replace("\\", "/").casefold().endswith("/skyrimse.exe"), "Missing owned SE process")
    archive_sha = sha256(original(archive, 16 * 1024 * 1024)).hexdigest()
    guarded_archives = (REGIONAL_PHOTO_ARCHIVE_SHA, PHOTO_ARCHIVE_SHA, PHOTO_PLAN_ARCHIVE_SHA)
    require(archive_sha in (EXECUTOR_ARCHIVE_SHA256, *guarded_archives),
            "Expected an exact reviewed actor scope executor archive")
    modern = archive_sha in guarded_archives
    if modern:
        reviewed_executor(archive, run, state, original)
    else:
        verify_executor(run, state, archive, original)
    admission = verify_inspect_admission(state, game, generation, modules)
    verify_staged_resources(state, {"settings.json": inputs[overlay_path], **{
        path.relative_to(stock_resources).as_posix().casefold(): inputs[path] for path in profiles}})
    journal = [(line, decode(row)) for line, row in enumerate(
        original(run / "steps.jsonl", 64 * 1024 * 1024).splitlines(), 1)]
    proof = {}
    if modern:
        first, _ = unique(journal, lambda row: row.get("kind") == "phase" and
                          row.get("name") == "scenario: " + scenario["steps"][0]["name"], "first actor scope phase")
        evidence, request_ids = guarded.bootstrap_admission(run, state, journal, first, fixture, (ess, skse),
                                                            {name: inputs[path] for name, path in modules.items()}, original)
        rows, receipts, _ = checked_rows(run, state, journal, original, fixture, expected, guarded_ids=request_ids)
        guarded.verify_initial_world_progress(state, journal, max(item["journalLine"] for item in receipts.values()))
        proof["guardedEvidence"] = evidence
    else:
        rows, receipts, first = checked_rows(run, state, journal, original, fixture, expected)
        bootstrap = journal[:first - 1]
        require(verify_bootstrap(state, bootstrap, ess, skse) == fixture["cell"],
                "Loaded fixture did not reach the declared common cell")
        unique(bootstrap, lambda row: row.get("kind") == "inspect-dependencies-admitted" and
               all(same(row.get(key), value) for key, value in admission.items()), "LP reader admission before workload")
    capture = {"settingsSha256": inputs[overlay_path], "startupLine": startup_from_log(run, state, original), "rows": rows}
    comparison = compare_observations(capture, fixture, overlay, inputs[overlay_path], expected, selected, scenario["steps"])
    require(all(digest(path) == pin for path, pin in inputs.items()), "An original changed during verification")
    return {"schemaVersion": 1, "scopeCase": case, "runId": state["id"], "game": game, "worldGeneration": generation,
            "observed": comparison, "receipts": receipts, "capture": capture, "gameQualified": False,
            "inputs": {str(path): checksum for path, checksum in inputs.items()}, **proof,
            "scope": "Actor scope, one explicit API workload per role and original RaceMenu keyed storage observations."}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for arg in ("run", "scenario", "fixture", "ess", "skse", "resources", "settings", "native", "devbench",
                "lp-dll", "lp-reader", "executor-archive", "output"):
        parser.add_argument("--" + arg, required=True, type=lambda arg: Path(arg).resolve())
    parser.add_argument("--case", required=True, choices=[f"scope-{index:03b}" for index in range(8)])
    args = parser.parse_args()
    modules = {"devbench.dll": args.devbench, "livingphysique.dll": args.lp_dll, "livingphysiquereadbackse.dll": args.lp_reader}
    result = collect(args.run, args.scenario, args.fixture, args.ess, args.skse, args.resources, args.settings, args.case,
                     args.native, modules, args.executor_archive)
    with args.output.open("x", encoding="utf-8") as report:
        json.dump(result, report, indent=2, allow_nan=False)
        report.write("\n")


if __name__ == "__main__":
    main()
