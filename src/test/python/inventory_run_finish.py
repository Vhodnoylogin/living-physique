"""Check final Autotest and Living Physique originals for the SE Inventory A/B run."""

from hashlib import sha256
import json
import math
from pathlib import PureWindowsPath
import re
import stat

from compare_live_meal import require
from scenario_receipts import canonical


LOG_NAME = "LivingPhysique.log"
MAX_ARTIFACT = 64 * 1024 * 1024
LOG_PREFIX = r"\[(?P<time>[0-9 -]+ [0-9:.]+)\] \[LivingPhysique\] \[info\] "
LOADED = re.compile(LOG_PREFIX + r"\[Plugin\.cpp:\d+\] Living Physique (?P<version>[\d.]+) "
                    r"loaded for runtime (?P<runtime>\d+-\d+-\d+-\d+)")
READY = re.compile(LOG_PREFIX + r"\[Runtime\.cpp:\d+\] Deferred simulation ready: (?P<saved>\d+) saved actors; "
                   r"player=true, companions=false, otherNPCs=false")


def finite(value):
    return type(value) in (int, float) and math.isfinite(value)


def record(value, message):
    require(isinstance(value, dict), message)
    return value


def regular(path, *, directory=False):
    info = path.lstat()
    predicate = stat.S_ISDIR if directory else stat.S_ISREG
    require(predicate(info.st_mode) and not getattr(info, "st_file_attributes", 0) & 0x400,
            f"Expected an unlinked original {'directory' if directory else 'file'}: {path}")
    return info.st_size


def event(journal, kind):
    matches = [(line, row) for line, row in journal if row.get("kind") == kind]
    require(len(matches) == 1 and "scenarioStep" not in matches[0][1] and finite(matches[0][1].get("at")),
            f"Expected one original {kind} journal marker")
    return matches[0]


def process(value):
    row = record(value, "Missing exact process identity")
    pid, birth, path = (row.get(key) for key in ("pid", "birth", "path"))
    require(type(pid) is int and pid > 0 and type(birth) is int and birth > 0
            and isinstance(path, str) and PureWindowsPath(path).is_absolute(), "Invalid exact process identity")
    return pid, birth, PureWindowsPath(path)


def launch(state, journal):
    lineage = record(state.get("launchLineage"), "Missing admitted Skyrim launch lineage")
    dispatch = record(state.get("seSkseDispatch"), "Missing original SE SKSE dispatch")
    intent = record(lineage.get("intent"), "Missing original game launch intent")
    persisted_intent = state.get("launchIntents", {}).get("game", intent)
    at = intent.get("at")
    require(lineage.get("runId") == state["id"] and lineage.get("status") == "admitted"
            and finite(at) and at > 0 and persisted_intent == intent and dispatch.get("at") == at
            and dispatch.get("outcome") in ("response-observed", "operation-readback"),
            "Dispatch and admitted Skyrim launch intent differ")
    operation = record(lineage.get("operation"), "Missing exact correlated loader operation")
    correlation = record(dispatch.get("correlation"), "Missing reserved SKSE correlation")
    receipt_line, received = event(journal, "mo2-launch")
    receipt = record(received.get("result"), "Missing original handle-backed launch response")
    require(operation.get("callerRunId") == correlation.get("callerRunId") == state["id"]
            and isinstance(operation.get("operationId"), str) and operation["operationId"]
            and operation["operationId"] == correlation.get("operationId")
            and isinstance(operation.get("operationRecordId"), str) and operation["operationRecordId"]
            and all(receipt.get(key) == operation.get(key) for key in ("callerRunId", "operationId", "operationRecordId"))
            and all(receipt.get(key) is True for key in ("started", "applied", "processHandleOwned"))
            and isinstance(lineage.get("key"), str) and lineage["key"] and receipt.get("key") == lineage["key"],
            "Original SKSE receipt does not identify the reserved owned launch")
    certificate = record(lineage.get("certificate"), "Missing original Skyrim child certificate")
    proof = record(certificate.get("proof"), "Missing exact retained Skyrim child identity")
    admit_line, admitted = event(journal, "launch-lineage-admitted")
    game = process(state.get("game"))
    require(process(proof.get("game")) == game and game[2].name.casefold() == "skyrimse.exe"
            and process(proof.get("loader")) == process(lineage.get("loader"))
            and proof.get("key") == lineage["key"] and canonical(admitted.get("proof")) == canonical(proof)
            and certificate.get("noRestartOrReplay") is True and admitted.get("noLaunchReplay") is True
            and receipt_line < admit_line and at <= received["at"] <= admitted["at"],
            "Admitted native child does not match the original Skyrim launch")
    return {"intentAt": at, "receiptLine": receipt_line, "admittedLine": admit_line, "admittedAt": admitted["at"],
            "game": state["game"], "operationId": operation["operationId"], "retainedKey": lineage["key"]}


def terminal(state, result, journal, owned):
    require(state.get("done") is True and not state.get("restorationNotRequired")
            and not result.get("restorationNotRequired"), "The run did not finish owned restoration")
    for value in (state, result):
        require(value.get("id") == state["id"] and value.get("result") == value.get("scenarioResult") == "passed"
                and value.get("restored") is True and value.get("collectionComplete") is True
                and value.get("restoreErrors") == value.get("collectionErrors") == []
                and not value.get("forcedGameStop"), "Original SE Inventory run did not pass with clean restoration")
    outcome = record(result.get("outcomes"), "Missing original terminal outcome projection")
    game_outcome = record(outcome.get("game"), "Missing owned game exit outcome")
    require(outcome.get("runId") == state["id"] and outcome.get("collection") == "complete"
            and outcome.get("restoration") == "restored" and outcome.get("subject") == {"status": "completed", "verdict": "passed"}
            and game_outcome.get("status") == "normal_close" and type(game_outcome.get("code")) is int
            and game_outcome["code"] == 0 and game_outcome.get("faultEvidence") == [],
            "Final subject, game, collection or restoration outcome differs")
    line, row = event(journal, "game-termination-summary")
    closed = record(row.get("termination"), "Missing original termination witness")
    require(line > owned["admittedLine"] and row["at"] >= owned["admittedAt"]
            and canonical(closed) == canonical(state.get("gameTermination")) == canonical(result.get("gameTermination"))
            and process(closed.get("game")) == process(state["game"]) and row.get("subjectChecksUnchanged") is True
            and closed.get("kind") == "normal_close" and type(closed.get("exitCode")) is int and closed["exitCode"] == 0
            and all(closed.get(key) is True for key in ("exitCodeAvailable", "identityVerified", "ownQuitRequest"))
            and closed.get("forcedGameStop") is False,
            "Original owned game termination does not match the terminal report")
    return line, row["at"]


def verify_snapshot(row, digest):
    entry = record(row.get("snapshot"), "Living Physique log lacks an original verified-prefix snapshot")
    size = row["bytes"]
    sizes = (entry.get("sourceSizeAfterVerification"), entry.get("sourceSizeAtPathRecheck"))
    identity = record(entry.get("fileIdentity"), "Collected Living Physique log has no file identity")
    require(entry.get("mode") == "two-pass-verified-prefix" and type(entry.get("byteStart")) is int
            and entry["byteStart"] == 0 and entry.get("byteEndExclusive") == entry.get("sourceSizeAtOpen") == size
            and entry.get("prefixSha256") == digest and all(type(value) is int and value >= size for value in sizes)
            and entry.get("tailOutsideSnapshot") is (max(sizes) > size)
            and entry.get("atomicSnapshot") is False and entry.get("completeRecordBoundaryProven") is False
            and all(type(identity.get(key)) is int and identity[key] >= 0 for key in ("device", "inode")),
            "Living Physique log snapshot does not describe the copied original")
    return entry


def verify_log(raw):
    loaded, ready = [], []
    for line, text in enumerate(raw.decode("utf-8").splitlines(), 1):
        if match := LOADED.fullmatch(text):
            loaded.append({"line": line, **match.groupdict()})
        if match := READY.fullmatch(text):
            ready.append({"line": line, "savedActors": int(match["saved"]), "time": match["time"]})
        elif "Deferred simulation ready:" in text:
            raise ValueError("Unexpected Living Physique session settings in the Inventory A/B log")
    require(len(loaded) == 1 and [row["savedActors"] for row in ready] == [0, 1, 1]
            and loaded[0]["line"] < ready[0]["line"], "Expected initial, baseline and fed Living Physique readiness")
    return loaded[0], ready


def verify_finish(run, state, result, journal, original):
    """Pin terminal and pre-restoration collection evidence from the exact owned attempt."""
    regular(run, directory=True)
    for filename in ("state.json", "result.json", "steps.jsonl"):
        regular(run / filename)
    evidence = run / "evidence"
    regular(evidence, directory=True)
    owned = launch(state, journal)
    close_line, close_at = terminal(state, result, journal, owned)
    steps = [line for line, row in journal if row.get("scenarioStep", {}).get("section") == "steps"]
    require(not steps or owned["admittedLine"] < min(steps) <= max(steps) < close_line,
            "Owned launch and termination do not bracket the main Inventory steps")
    collect_line, collected = event(journal, "evidence-collected")
    restore_line, restored = event(journal, "restored")
    require(close_line < collect_line < restore_line and close_at <= collected["at"] <= restored["at"]
            and "segment" in collected and collected["segment"] is None and collected.get("complete") is True
            and collected.get("errors") == [] and isinstance(state.get("snapshots"), list)
            and type(restored.get("files")) is int and restored["files"] == len(state["snapshots"]),
            "No original final collection marker followed by the owned rollback marker")

    manifest_path = evidence / "manifest.json"
    require(0 < regular(manifest_path) <= MAX_ARTIFACT, "Invalid final evidence manifest size")
    manifest_raw = original(manifest_path)
    manifest_sha = sha256(manifest_raw).hexdigest()
    manifest = json.loads(manifest_raw)
    checkpoint = record(state.get("finalCollectionCheckpoint"), "Missing frozen pre-restoration collection checkpoint")
    require(checkpoint.get("manifestSha256") == manifest_sha and checkpoint.get("collectionComplete") is True
            and checkpoint.get("collectionErrors") == [] and isinstance(manifest, list) and 0 < len(manifest) <= 1024
            and canonical(collected.get("artifacts")) == canonical(manifest),
            "Copied evidence manifest does not match the final collection marker and checkpoint")

    names, witness = set(), None
    for entry in manifest:
        row = record(entry, "Invalid evidence manifest entry")
        name, size = row.get("name"), row.get("bytes")
        require(isinstance(name, str) and re.fullmatch(r"[A-Za-z0-9_. -]+", name) and not name.endswith((".", " "))
                and name.casefold() != "manifest.json" and name.casefold() not in names
                and type(size) is int and 0 <= size <= MAX_ARTIFACT,
                "Unsafe, duplicate or oversized copied collection artifact")
        names.add(name.casefold())
        path = evidence / name
        require(regular(path) == size, f"Copied artifact size differs: {name}")
        raw = original(path)
        digest = sha256(raw).hexdigest()
        require(len(raw) == size and digest == row.get("sha256"), f"Copied artifact hash differs: {name}")
        if name.casefold() == LOG_NAME.casefold():
            source = row.get("source")
            root = state.get("configuration", {}).get("skse_logs")
            mtime = row.get("mtime")
            require(row.get("kind") == "skse-log" and row.get("fresh") is True
                    and isinstance(root, str) and PureWindowsPath(root).is_absolute()
                    and isinstance(source, str) and PureWindowsPath(source) == PureWindowsPath(root) / LOG_NAME
                    and finite(mtime) and owned["intentAt"] - 1 <= mtime <= collected["at"],
                    "Living Physique SKSE log is stale or has a different captured source")
            snapshot = verify_snapshot(row, digest)
            loaded, ready = verify_log(raw)
            witness = {"file": str(path), "source": source, "sha256": digest, "mtime": mtime, "snapshot": snapshot,
                       "loaded": loaded, "ready": ready,
                       "basis": "Fresh collected log and ordered readiness markers; LP prints no PID or world generation"}
    require(witness is not None, "Original fresh Living Physique SKSE log is missing")
    return {"runId": state["id"], "launch": owned, "terminationLine": close_line, "collectionLine": collect_line,
            "restorationLine": restore_line, "manifestSha256": manifest_sha, "copiedArtifacts": len(manifest),
            "livingPhysiqueLog": witness}
