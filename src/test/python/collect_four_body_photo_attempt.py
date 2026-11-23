"""Collect six original Skyrim SE photos and their Living Physique witnesses."""

import argparse
from hashlib import sha256
from io import BytesIO
import json
from pathlib import Path
import re
from zipfile import ZipFile

import actor_scope_guarded_evidence as guarded
from bhunp_photo_archive_evidence import bind_step, verified_group
from build_bhunp_idle_photo_steps import CELL, CELL_FORM
from build_checkpoint_steps import PLAYER
from collect_actor_scope_attempt import verify_staged_resources
from compare_live_meal import number, require, stationary_scenes
from four_body_photo_guards import verify_guards
from four_body_photo_projection import verify_projection
from inventory_movie_evidence import PHOTO_PLAN_ARCHIVE_SHA, PHOTO_PLAN_EXECUTOR_REVISION
from inventory_readback_admissions import PROVIDER
from scenario_receipts import canonical, collect_accepted_steps
from swim_idle_wait_evidence import verify_wait
from swim_morph_storage import verify_storage


CASE = re.compile(r"(himbo|cbbe|3ba|bhunp)-w(0|50|100)-(body|hinterland)", re.ASCII)
STAGES = ("neutral", "trained", "rested")
ANGLES = ("front", "side")
WAIT_IDS = tuple(f"training-day-{day}" for day in range(1, 22)) + tuple(f"idle-day-{day}" for day in range(22, 43))
ACTIVITY_IDS = tuple(f"training-day-{day}-{name}" for day in range(1, 22, 2)
                     for name in ("swim", "melee", "powerattack", "run"))
PHOTO_EXECUTORS = {PHOTO_PLAN_ARCHIVE_SHA: PHOTO_PLAN_EXECUTOR_REVISION,
                   "5c4a4dfdf119707771585e8fd18d53b0b8d812c8893b558a496c552819eecf85":
                       "bcca6f6620db7b6dc78a52ff7211626926db3319"}


class EvidenceFiles:
    def __init__(self):
        self.hashes = {}

    def read(self, path, maximum=64 * 1024 * 1024):
        path = path.resolve()
        require(path.is_file() and 0 < path.stat().st_size <= maximum, "Missing or oversized input: " + path.name)
        data = path.read_bytes()
        digest = sha256(data).hexdigest()
        require(self.hashes.setdefault(path, digest) == digest, "Input changed while collecting: " + path.name)
        return data

    def verify(self):
        for path in self.hashes:
            self.read(path, 256 * 1024 * 1024)


def verify_declaration(scenario, state, reviewed, case, pair, files):
    fixture = scenario["fixture"]
    placeholder = reviewed["fixture"]
    require(scenario["name"] == f"LP four-body reference photography {case}" and scenario["cell"] == CELL and
            state.get("gameEdition") == "se" and state.get("fixture") == fixture and
            canonical(state["scenario"]) == canonical(scenario) == canonical({**reviewed, "fixture": fixture}),
            "Archived scenario differs from the reviewed full-body declaration")
    require(set(fixture) == {"saveStem", "essSha256", "skseSha256"} and
            isinstance(fixture.get("saveStem"), str) and fixture["saveStem"] and
            not fixture["saveStem"].startswith("STATIC_NONPLAYABLE_"),
            "A real owned save pair must replace the nonplayable static fixture")
    for path, ext, header in zip(pair, ("ess", "skse"), (b"TESV_SAVEGAME", b"SKSE"), strict=True):
        data = files.read(path, 256 * 1024 * 1024)
        require(path.name == f"{fixture['saveStem']}.{ext}" and data.startswith(header) and
                files.hashes[path.resolve()] == fixture[ext + "Sha256"] != placeholder[ext + "Sha256"],
                "Original fixture does not match the exact review-bound " + ext.upper() + " file")


def verify_executor(run, state, archive, original):
    revision = PHOTO_EXECUTORS.get(sha256(archive).hexdigest())
    require(revision is not None, "Expected a reviewed four-body Autotest portable")
    with ZipFile(BytesIO(archive)) as vendor:
        sources = {Path(name).name: sha256(vendor.read(name)).hexdigest() for name in vendor.namelist()
                   if name.startswith("skyrim_autotest/") and name.count("/") == 1
                   and Path(name).suffix in (".py", ".h", ".json")}
    require(sources == state.get("executorHashes") and all(
        sha256(original(run / "executor-source" / name)).hexdigest() == digest for name, digest in sources.items()
    ), "Execution source catalogue differs from the pinned Autotest portable")
    return revision


def capture_paths(group, phase):
    photo_id = f"{group}-{phase}"
    return (photo_id, f"photography-artifacts/photography/original/{photo_id}.png", f"photo-{photo_id}.json")


def capture_morphs(step, prefix, artifact, shot, observations, scopes, context):
    declared = step["args"]["request"]["configuration"]
    names = declared["morphs"]
    require(declared["morphKey"] == artifact["morphKey"] == "LivingPhysique.Morphs" and
            set(artifact["morphs"]) == set(artifact["morphsAfter"]) == set(names),
            "The renderer receipt did not sample the declared LP morphs")
    scoped = [(line, row) for line, row in scopes if row.get("scenarioStep") == context and
              row.get("kind") == "tool" and row.get("tool") == "papyrus"]
    for name in names:
        bracket = [observations[f"{prefix}-morph-{side}-{name.lower()}"] for side in ("before", "after")]
        wire = [(line, row["result"].get("returned")) for line, row in scoped
                if row["args"].get("script") == "NiOverride" and row["args"].get("function") == "GetBodyMorph" and
                row["args"].get("action") == "call" and
                row["args"].get("args") == [{"form": PLAYER["reference"]}, name, declared["morphKey"]]]
        require(len(wire) == 2 and bracket[0]["line"] < wire[0][0] < shot["captureLine"] < wire[1][0]
                < observations[f"{prefix}-original"]["line"] < bracket[1]["line"],
                "The original in-capture RaceMenu readings do not bracket the render: " + name)
        for (_, value), metadata, separate in zip(wire, ("morphs", "morphsAfter"), bracket, strict=True):
            require(number(value, -1, 1) and value == artifact[metadata][name] and
                    abs(value - separate["response"]["morph"]["value"]) <= 1e-6 and
                    separate["response"]["incarnation"] == artifact["before"]["incarnation"],
                    "The in-capture and separate RaceMenu readings disagree: " + name)


def bind_group(proof, state, case, angle, weight, scenario_sha, journal_sha, observations, scopes, contexts,
               run, original):
    """Join the executor verdict back to the exact LP brackets and originals."""
    group = f"lp-{case}-{angle}"
    world = proof["world"]
    require(proof["schemaVersion"] == 1 and proof["scope"] == "native-se-strict-photography"
            and proof["status"] == "verified" and proof["terminalRunResult"] == "passed"
            and proof["runId"] == state["id"] and proof["section"] == "steps" and proof["group"] == group
            and proof["scenarioSha256"] == scenario_sha and proof["journalSha256"] == journal_sha
            and world["game"] == state["game"] and world["port"] == state["port"] and world["worldGeneration"] == 1
            and proof["pairedComparison"] is True and proof["renderedContentVerified"] is False,
            "Strict photo group has a different run, angle, world or original inputs")
    require(len(proof["frames"]) == len(proof["photographs"]) == len(STAGES),
            "Each angle must have three separately framed original photographs")
    captures = {}
    for stage, frame, shot in zip(STAGES, proof["frames"], proof["photographs"], strict=True):
        prefix = f"{stage}-{angle}"
        frame_step, capture_step = f"{prefix}-frame", f"{prefix}-original"
        bind_step(frame, frame_step, frame["line"], "photography-frame-ready",
                  state, observations, scopes, contexts, original)
        bind_step(shot, capture_step, shot["captureLine"], "tool", state, observations, scopes, contexts, original)
        frame_request = state["scenario"]["steps"][contexts[frame_step]["index"]]["args"]["request"]
        photo_id, png, metadata = capture_paths(group, stage)
        artifact = observations[capture_step]["response"]["artifact"]
        metadata_wire = original(run / metadata)
        image_digest = sha256(original(run / png)).hexdigest()
        sidecar_digest = sha256(metadata_wire).hexdigest()
        wire = dict(scopes[capture_step])[shot["captureLine"]]
        require(canonical(frame["framing"]) == canonical(frame_request["framing"]) and frame["region"] is None
                and shot["region"] == {} and shot["cellFormId"] == CELL_FORM and shot["photoId"] == photo_id
                and wire["tool"] == "capture" and wire["args"]["checkpointId"] == photo_id
                and wire["args"]["requireProviderEvent"] is True,
                "Original photo was not captured with the declared strict framing and identity")
        require(shot["artifact"] == {"file": png, "sha256": image_digest,
                                    "metadataFile": metadata, "metadataSha256": sidecar_digest}
                and artifact == state["photography"]["photos"][photo_id]
                and artifact == {**json.loads(metadata_wire), "metadataName": metadata, "metadataSha256": sidecar_digest}
                and artifact["sha256"] == image_digest and artifact["actorSelector"] == PLAYER
                and all(number(artifact[key]["actor"]["weight"], weight, weight) for key in ("before", "after")),
                "Evidence refers to a different PNG, sidecar, actor or weight")
        require(observations[frame_step]["line"] < observations[f"{prefix}-lp-before"]["line"]
                < shot["captureLine"] < observations[capture_step]["line"]
                < observations[f"{prefix}-lp-after"]["line"] < observations[f"{prefix}-restore"]["line"]
                and all(observations[f"{prefix}-restore"]["response"][part]["restored"] is True
                        for part in ("camera", "hud")), "Original capture is outside the LP bracket or HUD/camera restoration")
        step = state["scenario"]["steps"][contexts[capture_step]["index"]]
        capture_morphs(step, prefix, artifact, shot, observations, scopes[capture_step], contexts[capture_step])
        captures[prefix] = {"photoId": photo_id, "image": png, "sha256": image_digest, "metadata": metadata,
                            "receipt": shot["receipt"]["receiptId"], "gameJournalLine": shot["captureLine"],
                            "raster": shot["original"]}
    return captures


def verify_history(state, steps, observations, scopes, contexts, journal):
    wait_names = [name for name, step in steps.items()
                  if step["args"].get("request", {}).get("action") == "wait_game_hours"]
    activity_names = [name for name, step in steps.items() if step["tool"] == "papyrus"]
    require(tuple(wait_names) == WAIT_IDS and tuple(activity_names) == ACTIVITY_IDS,
            "Expected the reviewed 21 training waits, 21 idle waits and 44 explicit activity calls")
    require(set(state["gameWaitAttempts"]) == set(WAIT_IDS), "Unplanned native wait in the attempt")
    waits = [verify_wait(scopes[name], state, steps[name]["args"], observations[name]["response"],
                         contexts[name], CELL_FORM) for name in wait_names]
    for name in activity_names:
        raw = observations[name]["response"]
        require(raw.get("called") is True and raw.get("returned") is True, "Original activity was refused: " + name)
    for index, before, after in ((0, "neutral", "trained"), (21, "trained", "rested")):
        start = observations[f"{before}-side-scene-after"]["response"]["scene"]["daysPassed"]
        end = observations[f"{after}-front-scene-before"]["response"]["scene"]["daysPassed"]
        block = waits[index:index + 21]
        clocks = [position for wait in block for position in (wait["startDay"], wait["endDay"])]
        require(start <= clocks[0] and clocks == sorted(clocks) and clocks[-1] <= end,
                "Original camera brackets do not enclose the monotonic native wait calendar")
    idle_start = observations["trained-side-scene-after"]["line"]
    idle_end = observations["rested-front-scene-before"]["line"]
    idle_calls = {wait["lines"][kind] for wait in waits[21:] for kind in ("native", "platform")}
    for line, row in journal:
        if idle_start < line < idle_end and row.get("kind") in ("tool", "tool-error"):
            tool = row.get("tool")
            require(row["kind"] == "tool" and (line in idle_calls or tool == "inspect" or
                    tool == "menu" and row.get("args") in ({"action": "list"}, {"action": "list", "includeFlags": True})),
                    "Unexpected native command in the declared idle interval")
    return {"waits": waits, "explicitActivities": {name: observations[name]["line"] for name in activity_names},
            "ordinaryActivityDeliveryVerified": False}


def collect(options):
    case = CASE.fullmatch(options.case)
    require(case is not None, "Expected a body family, weight and outfit from the four-body matrix")
    family, weight, mode = case[1], int(case[2]), case[3]
    run, files = options.run.resolve(), EvidenceFiles()
    original = files.read
    scenario = json.loads(original(run / "scenario.json"))
    state = json.loads(original(run / "state.json"))
    require(json.loads(original(run / "result.json"))["result"] == "passed", "Expected a passed original owned SE attempt")
    scenario_sha = files.hashes[run / "scenario.json"]
    require(state["scenarioHash"] == scenario_sha, "Archived scenario digest differs from its final state")
    pair = options.ess, options.skse
    verify_declaration(scenario, state, json.loads(original(options.reviewed_scenario)), options.case, pair, files)
    original_config = state["configuration"]
    reference = json.loads(original(options.reviewed_config))
    for setting in ("photography", "inspect_dependencies"):
        require(canonical(original_config[setting]) == canonical(reference[setting]),
                "Archive does not use the reviewed " + setting + " policy")
    build = json.loads(original(options.build_proof))
    modules = reference["inspect_dependencies"][PROVIDER]["modules"]
    expected = build["nativeOutputHashes"][0]
    require(build["nativeByteIdentical"] is True and modules["LivingPhysique.dll"] == expected["native/Release/LivingPhysique.dll"]
            and sha256(original(options.native)).hexdigest() == expected["native/Release/living-physique-workbench-cli.exe"],
            "Native oracle and loaded LP specification must belong to the same reviewed build")
    archive = original(options.executor_archive)
    executor_revision = verify_executor(run, state, archive, original)
    resources = [options.resources / "settings.json", *sorted((options.resources / "profiles").glob("*.json"))]
    verify_staged_resources(state, {p.relative_to(options.resources).as_posix().casefold(): sha256(original(p)).hexdigest()
                                    for p in resources})
    journal = [(line, json.loads(raw)) for line, raw in enumerate(original(run / "steps.jsonl").splitlines(), 1)]
    journal_sha = files.hashes[run / "steps.jsonl"]
    observations, _, scopes, contexts = collect_accepted_steps(run, state, scenario["steps"], journal, original)
    first = next(iter(observations.values()))["line"]
    bootstrap, request_ids = guarded.bootstrap_admission(
        run, state, journal, first, {"cellEditorId": CELL, "cell": CELL_FORM}, pair, modules, original,
    )
    steps = {step["name"]: step for step in scenario["steps"]}
    responses = {name: observation["response"] for name, observation in observations.items()}
    wardrobe = verify_guards(scenario["steps"], observations, scopes, contexts, family=family, weight=weight, mode=mode)
    history = verify_history(state, steps, observations, scopes, contexts, journal)
    admission_hash = sha256(canonical(state["inspectDependencyAdmission"])).hexdigest()
    reference_scene = responses["neutral-front-scene-before"]["scene"]
    storage_incarnation = None
    for name, step in steps.items():
        args, raw = step["args"], responses[name]
        if args.get("kind") == PROVIDER:
            guarded.guarded_read(scopes[name], state, args, contexts[name], observations[name]["line"],
                                 admission_hash, request_ids)
        if args.get("request", {}).get("quantity") == "body-morph-storage":
            incarnation = raw["incarnation"]
            sex = "male" if family == "himbo" else "female"
            verify_storage(scopes[name], contexts[name], args, raw, args["request"]["morph"],
                           incarnation["runtimeHandle"], identity=PLAYER, sex=sex)
            if storage_incarnation is None:
                storage_incarnation = incarnation
            require(incarnation == storage_incarnation, "RaceMenu readbacks cross actor incarnations")
        if args.get("operation") == "state.read":
            stationary_scenes(reference_scene, raw["scene"])
    guarded.verify_initial_world_progress(state, journal, max(item["line"] for item in observations.values()))
    require(set(state["photography"]["photos"]) == {f"lp-{options.case}-{angle}-{stage}"
                                                   for angle in ANGLES for stage in STAGES},
            "Expected exactly the six planned originals in the completed run")
    captures = {}
    for angle in ANGLES:
        proof = verified_group(run, archive, f"lp-{options.case}-{angle}", reviewed_hashes=PHOTO_EXECUTORS)
        captures.update(bind_group(proof, state, options.case, angle, weight, scenario_sha, journal_sha,
                                   observations, scopes, contexts, run, original))
    projection = {stage: verify_projection(stage, family, PLAYER, weight, responses, options.native, options.resources)
                  for stage in STAGES}
    lp_identities = {(sample["session"], sample["incarnation"], sample["baseFormId"])
                     for result in projection.values() for shot in result["shots"].values()
                     for sample in (shot["before"], shot["after"])}
    require(len(lp_identities) == 1, "LP readbacks cross actor or session identities")
    files.verify()
    return {"schemaVersion": 1, "runId": state["id"], "case": options.case, "nativeRevision": build["nativeRevision"],
            "autotestRevision": executor_revision,
            "fixture": bootstrap["fixture"], "readbackAdmission": bootstrap["reader"], "wardrobe": wardrobe,
            "activityHistory": history, "captures": captures, "projection": projection,
            "raceMenuIncarnation": storage_incarnation, "renderedContentVerified": False,
            "mo2AssetWinnersPending": True, "gameQualified": False,
            "inputs": {str(path): digest for path, digest in files.hashes.items()}}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--case", required=True)
    for name in ("run", "reviewed-scenario", "reviewed-config", "build-proof", "ess", "skse", "executor-archive",
                 "native", "resources", "output"):
        parser.add_argument("--" + name, type=Path, required=True)
    options = parser.parse_args()
    try:
        result = collect(options)
    except (KeyError, TypeError, AttributeError, IndexError, OSError, ValueError) as error:
        parser.exit(2, f"{error}\n")
    with options.output.open("x", encoding="utf-8") as stream:
        json.dump(result, stream, indent=2, allow_nan=False)
        stream.write("\n")


if __name__ == "__main__":
    main()
