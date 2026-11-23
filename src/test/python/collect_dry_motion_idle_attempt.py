"""Check original SE dry-movement, co-save, idle physiology and morph evidence."""

import argparse
from hashlib import sha256
import json
from pathlib import Path
import subprocess

from build_checkpoint_steps import PLAYER
from build_dry_motion_idle_steps import HOLD_IDS, MORPHS, SAVE_TAG, WAIT_IDS, build
from collect_actor_scope_attempt import verify_staged_resources
from collect_swim_attempt import reject_extra_actions, verify_inspect_admission
from collect_swim_movement import PROVIDER, decode
from compare_dry_motion_idle import compare
from compare_live_meal import require
from compare_save_checkpoint import digest, verify_pair
from dry_motion_archive_evidence import verify_motion_archive
from inventory_runtime_evidence import QASMOKE, one, same, verify_runtime_startup
from scenario_receipts import accepted_response
from stock_pacing import read
from swim_idle_wait_evidence import verify_wait
from swim_morph_storage import verify_storage


def only(rows, predicate, label):
    matches = [(line, row) for line, row in rows if predicate(row)]
    require(len(matches) == 1, "Expected one original " + label)
    return matches[0]


def tool(rows, name, args, response):
    return only(rows, lambda row: row.get("kind") == "tool" and row.get("tool") == name
                and same(row.get("args"), args) and same(row.get("result"), response), name + " tool result")[0]


def dry_sample(rows, state, response, identity, last_sample, observer_pin):
    raw = response["result"]
    provider = response["evidence"]["provider"]
    cursor = provider["sample"]
    handle, epoch = identity
    require(provider.get("identifier") == PROVIDER and provider["module"]["sha256"] == observer_pin
            and same(cursor.get("game"), state["game"]) and cursor.get("worldGeneration") == 1
            and cursor.get("epoch") == epoch and raw.get("protocol") == "player-locomotion/1"
            and raw.get("edition") == "se" and raw.get("runtimeVersion") == "1.7.104.0" and raw.get("available") is True
            and raw["process"]["pid"] == state["game"]["pid"] and raw["process"]["createdFileTime100ns"] == state["game"]["birth"]
            and raw["player"]["formId"] == PLAYER["reference"] and raw["player"]["baseFormId"] == PLAYER["base"]
            and raw["player"]["runtimeHandle"] == handle and raw["player"]["loaded3D"] is True
            and raw["cell"]["formId"] == QASMOKE["formId"]
            and same(raw["locomotion"], {"moving": False, "swimming": False})
            and all(raw["ui"].get(field) is False for field in ("paused", "blockingMenu", "freezeTime")),
            "Dry sample belongs to another world/player or is moving, swimming or blocked")
    sample = raw["sample"]
    current = (sample["sequence"], sample["producerMonotonicNs"])
    require(current == (cursor["sequence"], cursor["clock"])
            and (last_sample is None or all(a > b for a, b in zip(current, last_sample, strict=True))),
            "Dry sample was replayed or its chronology changed")
    native, _ = only(rows, lambda row: row.get("kind") == "tool" and row.get("tool") == "inspect"
                     and row["args"].get("kind") == PROVIDER and row["args"].get("requestNonce") == sample["requestNonce"]
                     and same(row.get("result"), raw), "native dry sample")
    returned, marker = one(rows, "test-extension-returned")
    require(native < returned and same(marker.get("extension"), response["extension"])
            and same(marker.get("evidence"), response["evidence"]), "Dry sample changed after its original native reply")
    return returned, current


def verify_save(state, observations, rows, ess, skse):
    saved = observations[SAVE_TAG + "-owned-pair"]
    record = state["ownedSaves"][SAVE_TAG]
    hashes = verify_pair(saved, ess, skse)
    with skse.open("rb") as data:
        require(data.read(4) == b"SKSE", "Invalid Skyrim SKSE co-save header")
    require(set(state["ownedSaves"]) == {SAVE_TAG} and not state.get("ownedLoadHistory")
            and same(observations[SAVE_TAG + "-save"], saved) and same(record["sourceGame"], state["game"])
            and record["sourceWorldGeneration"] == 1 and same(record["cell"], QASMOKE) and same(saved["save"]["cell"], QASMOKE)
            and record["completed"] is True and record["ownedByAttempt"] is True and record["stem"] == saved["save"]["stem"]
            and same(record["files"], {ext: {"sha256": hashes[ext + "Sha256"], "bytes": path.stat().st_size}
                     for ext, path in (("ess", ess), ("skse", skse))}), "Trained save pair differs from its original owned world")
    line, _ = only(rows, lambda row: row.get("kind") == "tool" and row.get("tool") == "game"
                   and row.get("args") == {"action": "save", "name": record["requestedStem"]}, "native trained save")
    return line, hashes


def collect(args):
    inputs = {}

    def original(path, size_limit=4 * 1024 * 1024):
        require(path.is_file() and 0 < path.stat().st_size <= size_limit, "Missing or oversized original " + path.name)
        data = path.read_bytes()
        checksum = sha256(data).hexdigest()
        require(inputs.setdefault(str(path), checksum) == checksum, "Original changed during collection " + path.name)
        return data

    run = args.run.resolve()
    state = decode(original(run / "state.json", 32 * 1024 * 1024))
    scenario = build()
    require(same(state["scenario"], scenario) and state.get("gameEdition") == "se"
            and state.get("ownedWorldGeneration") == 1 and not state.get("ownedLoadHistory"),
            "Run is outside the declared SE dry-movement subject or original world")
    motion = verify_motion_archive(run, state, args.executor_archive, original, HOLD_IDS)
    signals = [hold["nativeMovement"] for hold in motion["holds"]]
    handle, epoch = signals[0]["playerHandle"], signals[0]["observerEpoch"]
    require(all((hold["playerHandle"], hold["observerEpoch"]) == (handle, epoch) for hold in signals),
            "Original motion changed the player or observer epoch")
    journal = [(line, decode(row)) for line, row in enumerate(original(run / "steps.jsonl", 64 * 1024 * 1024).splitlines(), 1)]
    first, _ = only(journal, lambda row: row.get("kind") == "phase"
                    and row.get("name") == "scenario: baseline-scene", "dry-motion start")
    startup = verify_runtime_startup(state, scenario, journal, first, {
        "configuration": decode(original(args.configuration)), "directory": args.configuration.resolve().parent,
    }, args.profile, original(args.executor_archive, 16 * 1024 * 1024), tagged=True)
    anchor_line, anchor = one(journal[:first - 1], "fixture-anchor-prepared")
    require(anchor["snapshot"]["recipe"] == "qasmoke-west-navmesh-v1" and
            same(anchor["snapshot"], state.get("fixtureAnchor")), "Original western QASmoke anchor differs")
    modules = {"devbench.dll": args.devbench_dll, "livingphysique.dll": args.lp_dll,
               "livingphysiquereadbackse.dll": args.lp_reader_dll}
    verify_inspect_admission(state, state["game"], 1, modules)
    observer_pin = digest(args.observer_dll)
    require(observer_pin == state["configuration"]["se_motion"]["locomotionSha256"],
            "Original native dry observer differs from the declared module")
    settings = args.resources / "settings.json"
    profiles = sorted((args.resources / "profiles").glob("*.json"))
    for path in (*modules.values(), args.observer_dll, settings, *profiles, args.native, args.inspector, args.ess, args.skse):
        inputs[str(path)] = digest(path)
    verify_staged_resources(state, {path.relative_to(args.resources).as_posix().casefold(): inputs[str(path)]
                                    for path in (settings, *profiles)})

    observations, originals, scoped, waits, keyed = {}, {}, {}, [], {}
    by_receipt = {}
    for line, row in journal:
        context = row.get("scenarioStep", {})
        if context.get("section") == "steps":
            by_receipt.setdefault(context["receiptId"], []).append((line, row))
    previous, last_sample = first - 1, None
    for index, step in enumerate(scenario["steps"]):
        name, tool_name, request = (step[key] for key in ("name", "tool", "args"))
        result, context, receipt, payload = accepted_response(run, state, index, original)
        scoped[name] = by_receipt.get(context["receiptId"], [])
        accepted = [(line, row) for line, row in scoped[name] if same(row.get("scenarioStep"), context)]
        if tool_name == "test-extension":
            line, last_sample = dry_sample(accepted, state, result, (handle, epoch), last_sample, observer_pin)
        else:
            line = tool(accepted, tool_name, request, result)
        require(previous < line, "Original step replies are out of order")
        previous = line
        observations[name] = result
        originals[name] = {"receipt": receipt.name, "response": payload.name, "line": line}
        if name.endswith("-scene"):
            raw_line = tool(accepted, "inspect", {"kind": "scene"}, result["scene"])
            require(raw_line < line and result["world"]["ready"] is True
                    and all(result["scene"]["cell"].get(key) == value for key, value in QASMOKE.items()),
                    "Original scene has no unpaused QASmoke player")
        if name in WAIT_IDS:
            waits.append(verify_wait(scoped[name], state, request, result, context, QASMOKE["formId"]))
        if name in MORPHS:
            _, keyed[MORPHS[name]] = verify_storage(accepted, context, request, result, MORPHS[name], handle)

    require(set(state["gameWaitAttempts"]) == set(WAIT_IDS), "Unexpected game wait during the dry-motion attempt")
    save_line, hashes = verify_save(state, observations, scoped[SAVE_TAG + "-save"], args.ess, args.skse)
    subject = journal[first - 1:previous]
    wait_lines = {wait["lines"]["native"] for wait in waits}
    require({line for line, row in subject if row.get("kind") in {"tool", "tool-error"} and row.get("tool") == "wait"} == wait_lines,
            "Unexpected native wait in the original gameplay interval")
    input_lines = {hold[edge] for hold in signals for edge in ("downLine", "upLine")}
    motion_reads = {line for hold in motion["holds"] for line, row in by_receipt[hold["receiptId"]]
                    if row.get("kind") == "tool" and row.get("tool") == "papyrus"
                    and row["scenarioStep"].get("requestAttempt") == 1
                    and line < hold["nativeMovement"]["baselineLine"]}
    require(len(motion_reads) == 4 * len(HOLD_IDS), "Unexpected native movement control reads")
    reject_extra_actions(subject, input_lines, {save_line}, storage_reads=True, motion_reads=motion_reads)
    decoded = decode(subprocess.run([str(args.inspector.resolve()), str(args.skse.resolve()), "--player-replay"],
                                    capture_output=True, check=True, timeout=20).stdout)
    config = {"settings": read(settings), "profiles": [read(path) for path in profiles]}
    replay = compare(observations, decoded, waits, [str(args.native.resolve())], config, keyed)
    require(all(digest(Path(path)) == pin for path, pin in inputs.items()), "Original input changed while collecting")
    return {"runId": state["id"], "startup": {**startup, "anchorLine": anchor_line}, "motion": motion,
            "waits": waits, "savePair": hashes, "originals": originals, "inputs": inputs, "replay": replay}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("run", "configuration", "executor-archive", "ess", "skse", "native", "inspector",
                 "devbench-dll", "lp-dll", "lp-reader-dll", "observer-dll", "resources", "output"):
        parser.add_argument("--" + name, required=True, type=Path)
    parser.add_argument("--profile", required=True)
    args = parser.parse_args()
    report = collect(args)
    with args.output.open("x", encoding="utf-8") as output:
        output.write(json.dumps(report, indent=2, allow_nan=False) + "\n")


if __name__ == "__main__":
    main()
