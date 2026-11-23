"""Check original BHUNP idle calendar, projected physiology and paired photo evidence."""

import argparse
from hashlib import sha256
import json
from pathlib import Path, PureWindowsPath
import subprocess
from zipfile import ZipFile

from bhunp_photo_archive_evidence import ARCHIVE_SHA as STRICT_ARCHIVE_SHA, REVISION as STRICT_REVISION, verify as verify_photo
from build_bhunp_idle_photo_steps import (
    CALF_BONES, CELL, CELL_FORM, FAMILY, MORPHS, OUTFIT_EDITOR_ID, PHOTO_IDS, WAIT_IDS, build, verify_photo_budget,
)
from build_checkpoint_steps import PLAYER
from collect_actor_scope_attempt import verify_staged_resources
from compare_live_meal import require, stationary_scenes
from compare_observed_activity import saved_player
from compare_player_photo_series import IDLE_STAGES, REQUIRED_BONES, checkpoint, compare, stock_config
from compare_save_checkpoint import check_snapshot, digest
from inventory_runtime_evidence import frozen_initial, one, original_lifecycle, same
from scenario_receipts import collect_accepted_steps
from stock_pacing import exchange
from swim_idle_wait_evidence import TOLERANCE_GAME_HOURS, verify_wait


PRODUCERS = {"907f4f0fdbbc9019a5f2e47b3c22b7ee97a2c3593968568e531aa39b8ae5ea77":
             "2bf8edceb0c30517bbc6e4a1fbda899197c0d8ad", STRICT_ARCHIVE_SHA: STRICT_REVISION}
POSE = {"bones": sorted(REQUIRED_BONES | CALF_BONES), "translationTolerance": .5,
        "rotationTolerance": .01, "scaleTolerance": .005}


def equipped(result):
    require(result.get("owner", {}).get("formId") == PLAYER["reference"] and result.get("truncated") is False
            and result.get("count") == result.get("returned") == len(result["items"]),
            "Equipped armor observation is incomplete or from another actor")
    worn = [row for row in result["items"] if row.get("equipped") is True]
    require(len(worn) == 1 and worn[0].get("editorId") == OUTFIT_EDITOR_ID
            and int(worn[0]["formId"], 16) & 0xfff == 0x815,
            "Player must wear the declared Hinterland Pants without other armor")
    return worn[0]


def replay_elapsed(captures, decoded, waits, bounds, config, native):
    """Replay passive off-mode state from the real fixture, using observed dates."""
    player, origin, origin_day, pending = saved_player(decoded)
    require(not pending and all(row["condition"] == 0 and row["dailyLoad"] == 0 for row in player["regions"])
            and config["settings"]["nutrition"]["mode"] == "off",
            "Use a neutral BHUNP fixture with a settled off-mode co-save and no daily load")
    require([row.get("actionId") for row in waits] == list(WAIT_IDS)
            and len({row["commandId"] for row in waits}) == len(waits)
            and all(same(row["world"], waits[0]["world"]) and row["cellFormId"] == CELL_FORM for row in waits),
            "Expected all fourteen distinct native waits in one owned world")
    total_hours, previous = 0., bounds["neutral"][1]
    previous_clock = -1
    for row in waits:
        start, end = row["startDay"], row["endDay"]
        require(previous <= start < end <= bounds["rested"][0]
                and previous_clock < row["beforeRequestedAtMonotonic"] < row["afterReceivedAtMonotonic"]
                and abs(row["elapsedGameHours"] - 24.) <= TOLERANCE_GAME_HOURS
                and abs(row["elapsedGameHours"] - (end - start) * 24) <= 1e-9,
                "A native wait escaped the photo brackets or its observed game clock")
        total_hours += row["elapsedGameHours"]
        previous, previous_clock = end, row["afterReceivedAtMonotonic"]
    require(abs(total_hours - 336.) <= len(waits) * TOLERANCE_GAME_HOURS,
            "Observed waits do not cover fourteen game days")
    tagged = [(item["stage"], checkpoint(item[side], item["stage"], PLAYER))
              for item in captures for side in ("lpBefore", "lpAfter")]
    require(all(bounds[stage][0] <= observed["day"] <= bounds[stage][1] and origin_day <= observed["day"]
                for stage, observed in tagged), "LP checkpoint escaped the photographed game calendar")
    common = {"schema": 1, "op": "advance", "state": origin, "profile": FAMILY, "config": config}
    projected = exchange(native, [{**common, "day": observed["day"]} for _, observed in tagged])
    for (stage, observed), target in zip(tagged, projected, strict=True):
        check_snapshot(observed, target, f"{stage} observed passive projection")
    return {"totalObservedHours": total_hours, "fixtureDay": origin_day,
            "readbackDays": [state["day"] for _, state in tagged],
            "projectedSoleus": [row["morphs"]["Soleus"] for row in projected], "waits": waits}


def collect(options):
    run = options.run.resolve()
    pins = {}

    def original(path, maximum=64 * 1024 * 1024):
        path = Path(path).resolve()
        require(path.is_file() and 0 < path.stat().st_size <= maximum, "Missing or oversized original " + path.name)
        data = path.read_bytes()
        pin = sha256(data).hexdigest()
        require(pins.setdefault(path, pin) == pin, "Original changed while collecting " + path.name)
        return data

    def pin(path):
        data = original(path)
        return {"path": str(path.resolve()), "sha256": sha256(data).hexdigest()}

    archive = pin(options.executor_archive)
    checksum = archive["sha256"]
    require(checksum in PRODUCERS, "Expect the reviewed Autotest photo producer archive")
    strict = checksum == STRICT_ARCHIVE_SHA
    state = json.loads(original(run / "state.json"))
    scenario = json.loads(original(run / "scenario.json"))
    calf = strict and same(scenario, build(scenario["fixture"], "calf"))
    require(pins[run / "scenario.json"] == state["scenarioHash"] and same(state["scenario"], scenario)
            and (calf or same(scenario, build(scenario["fixture"]))) and state["gameEdition"] == "se"
            and state.get("ownedWorldGeneration") == 1 and not state.get("ownedLoadHistory"),
            "Attempt differs from the exact same-world BHUNP idle photo scenario")
    if strict:
        runtime_config = state["configuration"]
        verify_photo_budget(runtime_config)
        photo_config = runtime_config["photography"]
        policy = photo_config.get("seReadback", {})
        require(photo_config.get("captureProvider") == "openshaders" and same(policy.get("pose"), POSE)
                and (not calf or policy.get("regionProjection") == "bone-segment-aabb/1"),
                "Expected the reviewed strict renderer and calibrated BHUNP pose policy")
    with ZipFile(options.executor_archive) as vendor:
        sources = {Path(name).name: sha256(vendor.read(name)).hexdigest() for name in vendor.namelist()
                   if name.startswith("skyrim_autotest/") and name.count("/") == 1
                   and Path(name).suffix in (".py", ".h", ".json")}
    require(same(sources, state["executorHashes"]) and
            all(sha256(original(run / "executor-source" / name)).hexdigest() == value for name, value in sources.items()),
            "Original executor catalogue differs from the reviewed portable")
    fixture = scenario["fixture"]
    for path, extension, prefix in ((options.ess, "ess", b"TESV_SAVEGAME"), (options.skse, "skse", b"SKSE")):
        require(path.name == f'{fixture["saveStem"]}.{extension}' and original(path, 256 * 1024 * 1024).startswith(prefix)
                and pins[path.resolve()] == fixture[extension + "Sha256"], "Original fixture pair differs from the declaration")
    journal = [(index, json.loads(raw)) for index, raw in enumerate(original(run / "steps.jsonl").splitlines(), 1)]
    steps = {step["name"]: step for step in scenario["steps"]}
    observations, originals, scopes, contexts = collect_accepted_steps(run, state, scenario["steps"], journal, original)
    first = observations["neutral-scene-before"]["line"]
    bootstrap = [(line, row) for line, row in journal if line < first]
    initial_line, initial = frozen_initial(state, bootstrap, mode="fixture")
    lifecycle = original_lifecycle(state, bootstrap, initial_line, initial, tagged=True)
    intent = state["initialFixtureLoadIntent"]
    intent_line, announcement = one(bootstrap, "initial-fixture-load-intent")
    skip_line, skipped = one(bootstrap, "gameplay-cell-transition-skipped")
    ready_line, ready = one(bootstrap, "gameplay-ready")
    calls = [(line, row) for line, row in bootstrap if row.get("tool") == "game" and row.get("args", {}).get("action") == "load"]
    require(same(state.get("fixture"), fixture) and same(intent.get("fixture"), fixture)
            and same(intent.get("game"), state["game"]) and intent.get("requestAttempted") is True
            and intent.get("acknowledged") is True and intent["receipt"].get("name") == fixture["saveStem"]
            and intent["receipt"].get("queued") is True
            and same(announcement["intent"], {key: value for key, value in {**intent, "acknowledged": False}.items()
                                             if key != "receipt"})
            and len(calls) == 1 and intent_line < calls[0][0] < skip_line < initial_line < ready_line
            and calls[0][1].get("kind") == "tool" and calls[0][1]["args"] == {"action": "load", "name": fixture["saveStem"]}
            and same(calls[0][1].get("result"), intent["receipt"])
            and skipped.get("cell") == CELL and ready["scene"]["cell"]["formId"] == CELL_FORM
            and state["gameplayBootstrap"].get("loadedFixture") is True
            and not any(row.get("tool") == "console" and row.get("args", {}).get("action") == "exec" for _, row in bootstrap)
            and initial["scene"]["cell"]["formId"] == CELL_FORM and initial["scene"]["cell"]["editorId"] == CELL
            and [event["data"].get("event", event["data"].get("type")) for event in initial["events"]
                 if event["topic"] == "lifecycle"] == ["preLoadGame", "postLoadGame"],
            "The owned run does not begin with the pinned neutral fixture in QASmoke")
    settings = options.resources / "settings.json"
    profiles = sorted((options.resources / "profiles").glob("*.json"))
    verify_staged_resources(state, {path.relative_to(options.resources).as_posix().casefold(): pin(path)["sha256"]
                                    for path in (settings, *profiles)})
    config = stock_config(options.resources)
    waits = [verify_wait(scopes[name], state, steps[name]["args"], observations[name]["response"], contexts[name], CELL_FORM)
             for name in WAIT_IDS]
    require(set(state["gameWaitAttempts"]) == set(WAIT_IDS), "Original attempt contains other native waits")
    idle_start = observations["neutral-scene-after"]["line"]
    idle_end = observations["rested-scene-before"]["line"]
    wait_lines = {line for row in waits for line in (row["lines"]["native"], row["lines"]["platform"])}
    for line, row in journal:
        if idle_start < line < idle_end and row.get("kind") in ("tool", "tool-error"):
            tool = row.get("tool")
            require(row["kind"] == "tool" and (tool in {"inspect", "menu"} or line in wait_lines)
                    and (tool != "menu" or row["args"] == {"action": "list"}
                         or row["args"] == {"action": "list", "includeFlags": True}),
                    "Unexpected gameplay command between the photographs")

    def response(name):
        return observations[name]["response"]

    def photographed_scene(name):
        platform = response(name)
        original_scene = platform["scene"]
        reads = [line for line, row in scopes[name] if row.get("kind") == "tool" and row.get("tool") == "inspect"
                 and row.get("args") == {"kind": "scene"} and same(row.get("result"), original_scene)
                 and same(row.get("scenarioStep"), contexts[name])]
        require(len(reads) == 1 and reads[0] < observations[name]["line"] and platform["world"]["ready"] is True,
                "Photo calendar needs an original independent playable scene observation")
        return original_scene

    stages, bounds, keeper = [], {}, None
    reference_scene = photographed_scene("neutral-scene-before")
    for stage in IDLE_STAGES:
        scene_before = reference_scene if stage == "neutral" else photographed_scene(f"{stage}-scene-before")
        scene_after = photographed_scene(f"{stage}-scene-after")
        for scene in (scene_before, scene_after):
            stationary_scenes(reference_scene, scene)
            require(scene["cell"]["formId"] == CELL_FORM, "Photographed player left QASmoke")
        bounds[stage] = (scene_before["daysPassed"], scene_after["daysPassed"])
        for name in (f"{stage}-equipped", f"{stage}-equipped-after"):
            worn = equipped(response(name))
            require(keeper is None or same(keeper, worn), "Equipped pants changed during the same-player photo series")
            keeper = worn
        require(response(f"{stage}-actor")["actor"]["weight"] == 100, "Photographed actor did not have weight 100")
        artifact = response(f"{stage}-original")["artifact"]
        filename = f"photo-{PHOTO_IDS[stage]}.json"
        metadata = pin(run / filename)
        png = pin(run / "photography-artifacts" / "photography" / "original" / (PHOTO_IDS[stage] + ".png"))
        require(artifact.get("metadataName") == filename and artifact.get("metadataSha256") == metadata["sha256"]
                and artifact.get("sha256") == png["sha256"] and PureWindowsPath(artifact["image"]).name == Path(png["path"]).name
                and same({key: value for key, value in artifact.items() if key not in ("metadataName", "metadataSha256")},
                         json.loads(original(Path(metadata["path"]))))
                and same(artifact, state["photography"]["photos"][PHOTO_IDS[stage]]),
                "PNG and sidecar differ from the original accepted photography receipt")
        require(all(artifact[key]["actor"]["weight"] == 100 for key in ("before", "after"))
                and artifact["runId"] == state["id"] and same(artifact["gameIdentity"], state["game"])
                and artifact["captureIntent"]["worldGeneration"] == 1 and artifact["captureIntent"]["port"] == state["port"]
                and all(response(f"{stage}-restore")[key]["restored"] is True for key in ("camera", "hud")),
                "Photography, camera restoration, or weight was not observed in the original owned world")
        stages.append({"stage": stage, "metadata": metadata, "original": png,
                       "lpBefore": response(f"{stage}-lp-before"), "lpAfter": response(f"{stage}-lp-after"),
                       "keyedReadsBefore": {name: originals[f"{stage}-morph-before-{name.lower()}"][1] for name in MORPHS},
                       "keyedReadsAfter": {name: originals[f"{stage}-morph-after-{name.lower()}"][1] for name in MORPHS}})
    native, inspector = pin(options.native), pin(options.inspector)
    decoded = json.loads(subprocess.run([inspector["path"], str(options.skse.resolve()), "--player-replay"],
                                        check=True, capture_output=True, timeout=20).stdout)
    timing = replay_elapsed(stages, decoded, waits, bounds, config, [native["path"]])
    official = None
    if strict:
        official = verify_photo(run, original(options.executor_archive), {
            "state": state, "scenario_sha": pins[run / "scenario.json"], "journal_sha": pins[run / "steps.jsonl"],
            "captures": stages, "framing": "calf" if calf else "full-body", "observations": observations,
            "scopes": scopes, "contexts": contexts, "original": original,
        })
    photo = compare({"schemaVersion": 1, "family": FAMILY, "player": PLAYER, "native": native,
                     "producer": {"archive": archive, "revision": PRODUCERS[checksum]},
                     "posePolicy": POSE, "captures": stages}, config, [native["path"]], idle_pair=True, calf_frame=calf)
    require(all(digest(path) == expected for path, expected in pins.items()), "Original photograph input changed")
    return {"runId": state["id"], "fixture": fixture, "initialLifecycleLines": lifecycle, "outfit": keeper,
            "appearanceEvidence": photo, "passiveReplay": timing,
            **({"officialPhotoArchive": official} if strict else {}),
            "visualAssessmentPending": True, "mo2AssetWinnersPending": True,
            "inputs": {str(path): checksum for path, checksum in pins.items()}}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("run", "ess", "skse", "native", "inspector", "resources", "executor-archive", "output"):
        parser.add_argument("--" + name, type=Path, required=True)
    options = parser.parse_args()
    report = collect(options)
    with options.output.open("x", encoding="utf-8") as stream:
        json.dump(report, stream, indent=2, allow_nan=False)
        stream.write("\n")


if __name__ == "__main__":
    main()
