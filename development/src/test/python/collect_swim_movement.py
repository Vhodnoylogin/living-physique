"""Collect pinned SE locomotion observations into a conservative LP movement envelope.

This validates recorded samples and their original run custody. It neither delivers
input nor measures uninterrupted swimming or the LP sampler's admitted duration.
"""
import argparse
from hashlib import sha256
import json
import math
from pathlib import Path
import re

from compare_live_meal import number, require
from swim_fenced_hold import FENCED_REVISION, RECEIPT_REVISION, collect_hold, movement_read_lines


PROVIDER = "autotest_se_locomotion"
EXTENSION = "autotest.se-locomotion"
VERSION = "1.0.0"
METADATA_BASIS = "9e15b60e01e909488eff1122867eb7a7ca4910df"
MAX_INTEGER = 2**64 - 1
MIN_DISPLACEMENT = 5.0
MAX_SPEED = 1200.0


def integer(value, minimum=1):
    return type(value) is int and minimum <= value <= MAX_INTEGER


def canonical(value):
    return sha256(json.dumps(value, sort_keys=True, ensure_ascii=False, separators=(",", ":"),
                             allow_nan=False).encode("utf-8")).hexdigest()


def same(left, right):
    # Python equality conflates true/1 and 1/1.0; custody compares the JSON types.
    return canonical(left) == canonical(right)


def decode(data):
    def invalid(value):
        raise ValueError("Nonfinite JSON constant: " + value)
    return json.loads(data.decode("utf-8-sig"), parse_constant=invalid)


def collect(manifest_path):
    """Read only pinned originals; return a report suitable for immutable publication."""
    manifest_path = Path(manifest_path).resolve()
    require(manifest_path.is_file() and 0 < manifest_path.stat().st_size <= 65536, "Missing or oversized collection manifest")
    manifest_bytes = manifest_path.read_bytes()
    spec = decode(manifest_bytes)
    require(type(spec) is dict and type(spec.get("schemaVersion")) is int and spec["schemaVersion"] == 1,
            "Unsupported movement collection manifest")
    inputs = {str(manifest_path): sha256(manifest_bytes).hexdigest()}
    root = manifest_path.parent

    def pinned(label, limit=32*1024*1024, structured=True, pin=None):
        pin = spec[label] if pin is None else pin
        require(type(pin) is dict and type(pin.get("path")) is str and
                type(pin.get("sha256")) is str and re.fullmatch(r"[0-9a-f]{64}", pin["sha256"]),
                "Missing exact input pin: " + label)
        path = (root/pin["path"]).resolve()
        require(path.is_file() and 0 < path.stat().st_size <= limit, "Missing or oversized pinned input: " + label)
        data = path.read_bytes()
        require(sha256(data).hexdigest() == pin["sha256"], "Changed pinned input: " + label)
        inputs[str(path)] = pin["sha256"]
        return decode(data) if structured else data

    state, scenario = pinned("runState"), pinned("scenario")
    journal_bytes = pinned("journal", 64*1024*1024, False)
    observer, settings = pinned("observerManifest", 65536), pinned("settings", 1024*1024)
    dll = pinned("observerDll", structured=False)
    producer = spec["producer"]
    require(type(producer) is dict and type(producer.get("revision")) is str and
            re.fullmatch(r"[0-9a-f]{40}", producer["revision"]), "An exact producer revision is required")
    # The archive is a declared source/package pin, not proof of deployment.
    archive_pin = spec["producerArchive"]
    workout_mode = spec.get("workoutMode", "independent-series")
    require(workout_mode in ("independent-series", "fenced-hold", "fenced-series"), "Unsupported movement workout mode")
    multiple = workout_mode == "fenced-series"
    fenced = workout_mode in ("fenced-hold", "fenced-series")
    route_probe = "swimRouteProbe" in scenario
    if route_probe:
        require(multiple and producer["revision"] == RECEIPT_REVISION,
                "Post-release route sampling needs the reviewed 4b29 fenced series")
    if fenced:
        require(producer["revision"] in (FENCED_REVISION, RECEIPT_REVISION), "Fenced hold requires the reviewed producer contract")
        devbench = pinned("devbenchDll", structured=False)
        require(same(state["configuration"]["se_motion"], {"devbenchSha256": sha256(devbench).hexdigest(),
                    "locomotionSha256": sha256(dll).hexdigest()}), "Fenced hold module pins differ from the original configuration")
    pinned("producerArchive", structured=False)
    require(type(state.get("id")) is str and state["id"] and state.get("gameEdition") == "se" and
            same(state.get("scenario"), scenario) and state.get("scenarioHash") == spec["scenario"]["sha256"],
            "Run state does not identify the original SE scenario")
    game = state["game"]
    require(type(game) is dict and integer(game.get("pid")) and integer(game.get("birth")) and
            type(game.get("path")) is str and game["path"].replace("\\", "/").lower().endswith("/skyrimse.exe"),
            "Missing exact owned SE process identity")
    require(observer.get("abiVersion") == 1 and type(observer.get("abiVersion")) is int and
            observer.get("id") == EXTENSION and observer.get("version") == VERSION and observer.get("editions") == ["se"],
            "Unsupported SE locomotion manifest")
    export = observer["exports"]["player"]
    require(export.get("kind") == "devbench-inspect" and export.get("provider") == PROVIDER and
            export.get("providerVersion") == VERSION and export.get("responseContract") == "owned-snapshot-v2" and
            export.get("inputs") == [] and export["providerModule"].get("basename") == "AutotestSELocomotionObserver.dll" and
            export["providerModule"].get("sha256") == sha256(dll).hexdigest(), "Unexpected observer export or DLL pin")
    require(len([pin for pin in state["configuration"]["test_extensions"]
                 if pin.get("sha256") == spec["observerManifest"]["sha256"]]) == 1,
            "Observer manifest was not uniquely selected by this run")
    tick = settings.get("tickSeconds")
    require(type(settings.get("schema")) is int and settings["schema"] == 1 and number(tick, .05, 60),
            "Missing bounded configured LP tick")
    gap_limit = spec["maximumProducerGapSeconds"]
    require(number(gap_limit, .2, min(5., 3*tick)), "Declare a nearby-sample gap policy within three LP ticks")
    lines = journal_bytes.decode("utf-8").splitlines()
    journal = [(index+1, decode(line.encode("utf-8"))) for index, line in enumerate(lines)]
    retained = {}

    def retain(index, row):
        retained[index] = {"line": index, "originalLine": lines[index-1], "row": row}
        return index, row

    def original_row(matches, description, *, start=0, stop=len(journal)+1):
        candidates = [(index, row) for index, row in journal if start < index < stop and matches(row)]
        require(len(candidates) == 1, "Expected one original " + description)
        return retain(*candidates[0])

    chronology, artifacts, positions = [], {}, {}
    series_rows = []
    series_groups, segments, control_reads = [], [], []
    if multiple:
        workouts = spec.get("workouts")
        require(type(workouts) is list and 2 <= len(workouts) <= 8 and "workout" not in spec,
                "Fenced series requires two to eight original workouts, without a single-workout alias")
        artifacts["workouts"], positions["workouts"] = [], []
    else:
        workouts = [spec["workout"]]
    checkpoints = [("outerBefore", spec["outerBefore"])] + [("workout", pin) for pin in workouts] + [("outerAfter", spec["outerAfter"])]
    common_identity = None
    common_provider = None
    nonces = set()
    previous_cursor = None
    previous_returned = -1
    previous_sample_row = -1

    def validate_sample(raw, cursor, wire, raw_at, world_generation, intent_at, returned_at):
        nonlocal common_identity, previous_cursor, previous_sample_row
        native = raw["sample"]
        player, cell = raw["player"], raw["cell"]
        require(raw.get("schemaVersion") == 2 and type(raw.get("schemaVersion")) is int and
                raw.get("contract") == "owned-snapshot-v2" and raw.get("provider") == PROVIDER and
                raw.get("providerVersion") == VERSION and raw.get("protocol") == "player-locomotion/1" and
                raw.get("edition") == "se" and raw.get("runtimeVersion") == "1.7.104.0" and
                raw.get("units") == "skyrim_engine_units" and
                all(raw.get(key) is True for key in ("ok", "available", "readOnly")) and
                raw["process"].get("identityAvailable") is True and
                type(raw["process"].get("pid")) is int and raw["process"]["pid"] == game["pid"] and
                type(raw["process"].get("createdFileTime100ns")) is int and raw["process"]["createdFileTime100ns"] == game["birth"],
                "Native locomotion reply has the wrong protocol, availability or process")
        require(player.get("formId") == "0x00000014" and player.get("baseFormId") == "0x00000007" and
                player.get("loaded3D") is True and integer(player.get("runtimeHandle")) and
                type(player.get("position")) is list and len(player["position"]) == 3 and
                all(number(value, -1e8, 1e8) for value in player["position"]) and
                type(cell.get("formId")) is str and re.fullmatch(r"0x[0-9A-F]{8}", cell["formId"]) and
                cell["formId"] != "0x00000000" and type(cell.get("worldspaceFormId")) is str and
                re.fullmatch(r"0x[0-9A-F]{8}", cell["worldspaceFormId"]) and
                all(raw["ui"].get(key) is False for key in ("paused", "blockingMenu", "freezeTime")) and
                all(type(raw["locomotion"].get(key)) is bool for key in ("swimming", "moving")),
                "Unavailable player, changed scene, nonfinite position or blocked/frozen sample")
        current_identity = (world_generation, player["runtimeHandle"], cell["formId"], cell["worldspaceFormId"])
        if common_identity is None: common_identity = current_identity
        require(current_identity == common_identity, "Movement actor handle, owned world, cell or worldspace changed")
        require(integer(native.get("sequence")) and integer(native.get("lifecycleEpoch"), 0) and
                type(raw.get("lifecycleEpoch")) is int and raw["lifecycleEpoch"] == native["lifecycleEpoch"] and
                integer(native.get("producerMonotonicNs")) and native.get("clock") == "steady_clock" and
                native.get("phase") == "skse_main_thread_task" and
                type(native.get("requestNonce")) is str and re.fullmatch(r"[0-9a-f]{32}", native["requestNonce"]),
                "Missing native sample phase, epoch, clock or nonce")
        expected_cursor = {"game": game, "session": f'{game["pid"]}:{game["birth"]}',
                           "worldGeneration": world_generation, "sequence": native["sequence"],
                           "epoch": native["lifecycleEpoch"], "clock": native["producerMonotonicNs"], "clockId": native["clock"]}
        require(same(cursor, expected_cursor) and native["requestNonce"] not in nonces, "Replayed or mismatched sample cursor/nonce")
        if previous_cursor is not None:
            require(cursor["epoch"] == previous_cursor["epoch"] and cursor["sequence"] > previous_cursor["sequence"] and
                    cursor["clock"] > previous_cursor["clock"], "Reordered sample or changed lifecycle epoch")
        previous_cursor = cursor
        nonces.add(native["requestNonce"])
        require(set(wire) == {"kind", "action", "timeoutMs", "requestNonce"} and wire["kind"] == PROVIDER and
                wire["action"] == "snapshot" and type(wire["timeoutMs"]) is int and 100 <= wire["timeoutMs"] <= 3000 and
                wire["requestNonce"] == native["requestNonce"] and max(intent_at, previous_sample_row) < raw_at < returned_at,
                "Raw inspect request/result is outside its owned invocation")
        previous_sample_row = raw_at

    for label, pin in checkpoints:
        wrapper = pinned(label, 4*1024*1024, pin=pin)
        if multiple and label == "workout":
            artifacts["workouts"].append(wrapper)
        else:
            artifacts[label] = wrapper
        if label == "workout" and fenced:
            index = pin.get("stepIndex")
            require(integer(index, 0) and index < len(scenario["steps"]), "Fenced workout must name its original main step")
            step = scenario["steps"][index]
            checks = [check for check in state["checks"] if check.get("name") == step["name"]]
            require(step.get("assert") and len(checks) == 1 and checks[0].get("result") == "passed" and
                    same(checks[0].get("observation"), wrapper), "Fenced workout was not an asserted completed original step")
            phase_rows = [(line, row) for line, row in journal if row.get("kind") == "phase"]
            starts = [line for line, row in phase_rows if row.get("name") == "scenario: " + step["name"]]
            require(len(starts) == 1 and previous_returned < starts[0], "Fenced workout must follow the outer-before phase")
            begin = starts[0]
            end = next((line for line, _ in phase_rows if line > begin), len(journal)+1)
            admission = state["seMotionCapability"]["observer"]
            require(same(admission["module"], common_provider["module"]) and
                    admission["inputSchemaSha256"] == common_provider["inputSchemaSha256"] and
                    same(admission["epoch"], previous_cursor["epoch"]) and admission["session"] == previous_cursor["session"] and
                    same(state["ownedWorldGeneration"], previous_cursor["worldGeneration"]),
                    "Fenced samples use a different original native observer")

            def workout_row(matches, description, *, start=begin, stop=end):
                return original_row(matches, description, start=max(start, begin), stop=min(stop, end))

            def workout_sample(raw, cursor, wire, raw_at):
                validate_sample(raw, cursor, wire, raw_at, state["ownedWorldGeneration"], begin, end)

            def workout_release_rows(up, accepted):
                for line, row in journal:
                    if not up < line < accepted:
                        continue
                    args, result = row.get("args", {}), row.get("result", {})
                    native = row.get("tool") == "inspect" and (args.get("kind") == PROVIDER or
                             isinstance(result, dict) and result.get("provider") == PROVIDER)
                    if native or row.get("kind") == "tool-error":
                        yield retain(line, row)

            details = {}
            rows, previous_returned = collect_hold(state, step, wrapper, workout_sample, workout_row, same=same, integer=integer,
                                                  producer_revision=producer["revision"], details=details,
                                                  release_rows=workout_release_rows if route_probe else None)
            if route_probe:
                require(same(journal[previous_returned-1][1]["scenarioStep"]["index"], index),
                        "Post-release route evidence belongs to another declared hold")
            if producer["revision"] == RECEIPT_REVISION:
                context = journal[previous_returned - 1][1].get("scenarioStep")
                selected_reads = movement_read_lines(journal[begin:end - 1], context, details["baselineLine"], wrapper,
                                                     same=same, integer=integer)
                for line in selected_reads:
                    retain(line, journal[line - 1][1])
                control_reads.extend(selected_reads)
            series_rows.extend(rows)
            series_groups.append(rows)
            details.update(stepIndex=index, resultLine=previous_returned)
            if segments:
                require(details["actionId"] not in {row["actionId"] for row in segments} and
                        details["owner"] not in {row["owner"] for row in segments} and
                        (details["key"], details["generation"]) not in {(row["key"], row["generation"]) for row in segments} and
                        segments[-1]["upIntentHostNs"] < details["downIntentHostNs"],
                        "Fenced segments reuse an action, native lease or overlapping host interval")
            segments.append(details)
            chronology.append(index)
            position = {"stepIndex": index, "resultLine": previous_returned}
            if multiple:
                positions["workouts"].append(position)
            else:
                positions[label] = position
            continue
        evidence = wrapper["evidence"]
        step_id = evidence["step"]
        require(step_id.get("section") == "steps" and integer(step_id.get("index"), 0), "Expected an original main-scenario step")
        index = step_id["index"]
        require(index < len(scenario["steps"]), "Locomotion step is outside its scenario")
        step = scenario["steps"][index]
        args = step["args"]
        identity = {"extension": EXTENSION, "version": VERSION, "operation": "player", "abiVersion": 1}
        expected_step = {"section": "steps", "index": index, "name": step["name"], "argsSha256": canonical(args)}
        require(same(step_id, expected_step) and step.get("tool") == "test-extension" and
                args.get("extension") == EXTENSION and args.get("version") == VERSION and
                args.get("operation") == "player" and args.get("request") == {} and same(wrapper["extension"], identity),
                "Locomotion artifact differs from the original declared step")
        checks = [row for row in state["checks"] if row.get("name") == step["name"]]
        require(len(checks) == 1 and checks[0].get("result") == "passed" and same(checks[0].get("observation"), wrapper),
                "No unique completed original locomotion checkpoint")
        require(evidence.get("runId") == state["id"] and evidence.get("scenarioSha256") == state["scenarioHash"] and
                evidence.get("phase") == "scenario: " + step["name"] and evidence.get("gameEdition") == "se" and
                same(evidence.get("game"), game) and integer(evidence.get("worldGeneration")) and
                evidence.get("manifestSha256") == spec["observerManifest"]["sha256"],
                "Locomotion wrapper does not bind this run, game, world and manifest")
        plan = state["testExtensionPlan"][f"steps:{index}"]
        require(same(plan["step"], step_id) and same(plan["export"], export) and plan["manifestSha256"] == evidence["manifestSha256"] and
                all(same(plan.get(key), value) for key, value in identity.items()), "Recorded extension plan differs")
        attempt = state["testExtensionAttempts"][f"steps:{index}"]
        require(attempt.get("status") == "returned" and same(attempt.get("extension"), identity) and
                same(attempt.get("evidence"), {key: value for key, value in evidence.items() if key != "elapsedMs"}),
                "Locomotion attempt is missing or incomplete")
        provider = evidence["provider"]
        provider_base = {key: value for key, value in provider.items() if key != "sample"}
        module = provider_base["module"]
        file_identity = module.get("fileIdentity", {})
        require(provider_base.get("identifier") == PROVIDER and provider_base.get("version") == VERSION and
                provider_base.get("inputSchemaSha256") == canonical(export["inputSchema"]) and
                set(module) == {"path", "sha256", "fileIdentity", "basis"} and
                module.get("sha256") == export["providerModule"]["sha256"] and
                type(file_identity) is dict and set(file_identity) == {"device", "inode", "size", "mtimeNs"} and
                all(type(value) is str and re.fullmatch(r"0|[1-9][0-9]{0,39}", value) for value in file_identity.values()) and
                file_identity["size"] == str(len(dll)) and
                module.get("basis") == "unique loaded module path and stable disk image" and type(module.get("path")) is str and
                module["path"].replace("\\", "/").rsplit("/", 1)[-1].lower() == "autotestselocomotionobserver.dll",
                "Observer module or input-schema provenance differs")
        if common_provider is None: common_provider = provider_base
        require(same(provider_base, common_provider), "Observer module changed across the movement interval")
        intent_evidence = {key: value for key, value in evidence.items() if key not in ("elapsedMs", "provider")}
        intent_at, _ = original_row(lambda row: row.get("kind") == "test-extension-intent" and
                                   same(row.get("extension"), identity) and same(row.get("evidence"), intent_evidence), "extension intent")
        returned_at, _ = original_row(lambda row: row.get("kind") == "test-extension-returned" and
                                     same(row.get("extension"), identity) and same(row.get("evidence"), evidence), "extension return")
        require(previous_returned < intent_at < returned_at, "Locomotion windows overlap or are reordered")
        previous_returned = returned_at
        chronology.append(index)
        positions[label] = {"stepIndex": index, "resultLine": returned_at}
        if label == "workout":
            sampling, series = args["sampling"], wrapper["result"]
            require(type(sampling.get("samples")) is int and 2 <= sampling["samples"] <= 64 and
                    number(sampling.get("intervalSeconds"), .2, 5) and
                    series.get("complete") is True and type(series.get("count")) is int and
                    series["count"] == sampling["samples"] and type(series.get("samples")) is list and
                    len(series["samples"]) == series["count"], "Expected a complete bounded workout series")
            rows = series["samples"]
        else:
            require("sampling" not in args, "Outer observations must be independent standalone snapshots")
            rows = [{"result": wrapper["result"], "sample": provider["sample"]}]
        accepted_positions = []
        for ordinal, sample_row in enumerate(rows, 1):
            raw, cursor = sample_row["result"], sample_row["sample"]
            raw_at, tool = original_row(lambda row: row.get("kind") == "tool" and row.get("tool") == "inspect" and
                                       row.get("args", {}).get("requestNonce") == raw["sample"]["requestNonce"], "nonce-bound raw inspect reply")
            require(same(tool.get("result"), raw), "Raw inspect reply differs from the original")
            validate_sample(raw, cursor, tool["args"], raw_at, evidence["worldGeneration"], intent_at, returned_at)
            native = raw["sample"]
            if label == "workout":
                require(integer(sample_row.get("requestedAtMonotonicNs")) and integer(sample_row.get("receivedAtMonotonicNs")) and
                        sample_row["receivedAtMonotonicNs"] >= sample_row["requestedAtMonotonicNs"], "Invalid host sample bracket")
                marker_at, _ = original_row(lambda row: row.get("kind") == "test-extension-series-sample" and
                                           row.get("runId") == state["id"] and same(row.get("step"), step_id) and
                                           row.get("provider") == PROVIDER and type(row.get("sampleNumber")) is int and row["sampleNumber"] == ordinal and
                                           row.get("requestNonce") == native["requestNonce"] and same(row.get("sample"), cursor) and
                                           all(type(row.get(key)) is int and row[key] == sample_row[key]
                                               for key in ("requestedAtMonotonicNs", "receivedAtMonotonicNs")),
                                           "series acceptance marker")
                require(raw_at < marker_at < returned_at, "Raw sample and acceptance marker are reordered")
                previous_sample_row = marker_at
                accepted_positions.append(marker_at)
                series_rows.append(sample_row)
        if label == "workout":
            require(accepted_positions == sorted(set(accepted_positions)), "Series acceptance markers are reordered")
    require(chronology == sorted(set(chronology)), "Outer snapshots do not enclose the workout step")
    if multiple:
        expected = [index for index in range(chronology[0]+1, chronology[-1])
                    if scenario["steps"][index].get("tool") == "platform" and
                    scenario["steps"][index].get("args", {}).get("operation") == "input.perform" and
                    scenario["steps"][index]["args"].get("request", {}).get("action") == "move-hold"]
        require(expected == chronology[1:-1], "Fenced series omits or reorders a declared movement hold")
        begin, end = positions["outerBefore"]["resultLine"], positions["outerAfter"]["resultLine"]
        edges = {segment[key] for segment in segments for key in ("downLine", "upLine")}
        results = {segment["resultLine"] for segment in segments}
        for line, row in journal:
            if not begin < line < end:
                continue
            args = row.get("args", {})
            if row.get("kind") == "tool" and row.get("tool") == "input" and args.get("action") != "status":
                require(line in edges, "Unlisted input mutation inside the fenced series")
            if (row.get("kind") == "tool" and row.get("tool") == "platform" and
                    args.get("operation") == "input.perform" and args.get("request", {}).get("action") == "move-hold"):
                require(line in results, "Unlisted original movement hold inside the fenced series")
            if row.get("kind") in ("se-motion-held-sample", "se-motion-completed"):
                require(line in retained, "Unlisted or duplicate movement ledger inside the fenced series")
    if not fenced:
        series_groups = [series_rows]
    clocks = [row["sample"]["clock"] for row in series_rows]
    gaps = [right["sample"]["clock"]-left["sample"]["clock"]
            for group in series_groups for left, right in zip(group, group[1:])]
    if not fenced:
        series = artifacts["workout"]["result"]
        require(same(series.get("producerSpanNs"), clocks[-1]-clocks[0]) and same(series.get("maximumProducerGapNs"), max(gaps)),
                "Reported series cadence differs from the native samples")
    require(max(gaps)/1e9 <= gap_limit, "Native series exceeds the declared nearby-sample gap")
    positives = []
    sample_offset = 0
    for segment_number, group in enumerate(series_groups, 1):
        for index, (left, right) in enumerate(zip(group, group[1:]), sample_offset):
            require(left["receivedAtMonotonicNs"] <= right["requestedAtMonotonicNs"], "Overlapping/reordered host requests")
            elapsed = (right["sample"]["clock"]-left["sample"]["clock"])/1e9
            a, b = left["result"], right["result"]
            distance = math.dist(a["player"]["position"][:2], b["player"]["position"][:2])
            spatial_distance = math.dist(a["player"]["position"], b["player"]["position"])
            if (all(row["locomotion"][flag] for row in (a, b) for flag in ("swimming", "moving")) and
                    MIN_DISPLACEMENT <= distance and spatial_distance <= MAX_SPEED*elapsed):
                positive = {"sampleNumbers": [index+1, index+2], "elapsedProducerSeconds": elapsed,
                            "horizontalDisplacementGameUnits": distance, "spatialDisplacementGameUnits": spatial_distance}
                if multiple:
                    positive["segmentNumber"] = segment_number
                positives.append(positive)
        sample_offset += len(group)
    require(positives, "No nearby swimming/moving sample pair has genuine bounded horizontal displacement")
    first_clock = artifacts["outerBefore"]["result"]["sample"]["producerMonotonicNs"]
    last_clock = artifacts["outerAfter"]["result"]["sample"]["producerMonotonicNs"]
    outer_seconds = (last_clock-first_clock)/1e9
    maximum = outer_seconds+3*tick
    opportunities = []
    if multiple:
        for segment in segments:
            span = (segment["lastProducerNs"]-segment["firstProducerNs"])/1e9
            require(number(span, math.nextafter(0., math.inf), 86400), "Invalid bounded segment producer opportunity")
            opportunity = {"stepIndex": segment["stepIndex"], "baselineLine": segment["baselineLine"],
                           "settledLine": segment["settledLine"], "producerSeconds": span,
                           "leftEdgeSamplerAllowanceSeconds": 3*tick, "maximumEligibleSeconds": span+3*tick}
            if route_probe:
                opportunity.update({key: segment[key] for key in ("upLine", "neutralLine", "movementCompletionLine")})
            opportunities.append(opportunity)
        maximum = sum(row["maximumEligibleSeconds"] for row in opportunities)
    require(number(maximum, math.nextafter(0., math.inf), 86400), "Observation opportunity exceeds the supported bound")
    require(all(sha256(Path(path).read_bytes()).hexdigest() == value for path, value in inputs.items()),
            "A pinned original changed during movement collection")
    report = {"schemaVersion": 1, "pass": True, "metadataContractBasis": producer["revision"] if fenced else METADATA_BASIS,
            "workoutMode": workout_mode, "checkpointPositions": positions,
            "producerRevision": producer["revision"], "producerArchive": archive_pin,
            "runId": state["id"], "game": game, "worldGeneration": common_identity[0],
            "actor": {"reference": "0x00000014", "base": "0x00000007", "runtimeHandle": common_identity[1]},
            "cell": {"formId": common_identity[2], "worldspaceFormId": common_identity[3]},
            "minimumEligibleSeconds": 0, "maximumEligibleSeconds": maximum,
            "outerProducerSeconds": outer_seconds, "leftEdgeSamplerAllowanceSeconds": 3*tick,
            "tickSeconds": tick, "maximumProducerGapSeconds": gap_limit, "positiveSamplePairs": positives,
            "artifacts": artifacts, "originalJournalRows": [retained[key] for key in sorted(retained)], "inputs": inputs,
            "uninterruptedSwimmingProven": False, "activityDeliveryProven": False, "gameQualified": False,
            "limits": ["Positive samples establish observations, not a positive minimum admitted duration",
                       "Outer snapshots must enclose the complete LP before/after cache and save interval; retain that run evidence",
                       "No mount/airborne/kill-move, uninterrupted input, calendar, save-state or fixture qualification",
                       "Producer times and host times are separate clock domains; no offset is assumed",
                       "Declared package/module pins and unsigned recorded custody do not prove deployment or authentic execution"]}
    if multiple:
        report["segmentOpportunities"] = opportunities
        report["totalSamplerAllowanceSeconds"] = len(opportunities)*3*tick
        report["limits"].append("Segment opportunities exclude gaps; endpoint samples do not establish continuous swimming in those gaps")
    if route_probe:
        report["postReleaseSamples"] = [segment["postReleaseSamples"] for segment in segments]
    if control_reads:
        report["movementReadLines"] = control_reads
    return report


def publish(report, evidence_output, movement_output):
    """Create two new files; never rewrite an original or a previous result."""
    evidence_output, movement_output = Path(evidence_output).resolve(), Path(movement_output).resolve()
    require(evidence_output != movement_output and all(str(path) not in report["inputs"] and not path.exists()
            for path in (evidence_output, movement_output)), "Outputs must be distinct new paths outside pinned originals")
    require(all(sha256(Path(path).read_bytes()).hexdigest() == value for path, value in report["inputs"].items()),
            "An original changed before evidence publication")
    data = (json.dumps(report, indent=2, allow_nan=False)+"\n").encode("utf-8")
    with evidence_output.open("xb") as output: output.write(data)
    envelope = {"evidencePath": str(evidence_output), "evidenceSha256": sha256(data).hexdigest(),
                "minimumEligibleSeconds": 0, "maximumEligibleSeconds": report["maximumEligibleSeconds"]}
    with movement_output.open("x", encoding="utf-8") as output:
        output.write(json.dumps(envelope, indent=2, allow_nan=False)+"\n")
    return envelope


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("manifest", "evidence-output", "movement-output"):
        parser.add_argument("--"+name, type=Path, required=True)
    args = parser.parse_args()
    try:
        report = collect(args.manifest)
    except (KeyError, TypeError, IndexError) as error:
        raise ValueError("Incomplete or malformed original movement evidence: " + str(error)) from error
    publish(report, args.evidence_output, args.movement_output)


if __name__ == "__main__":
    main()
