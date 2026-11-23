"""Join the reviewed Autotest photography proof to the accepted LP receipts."""

from hashlib import sha256
import json
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory

from build_bhunp_idle_photo_steps import CALF_REGION, CELL_FORM, PHOTO_GROUP, PHOTO_IDS
from compare_live_meal import require
from inventory_movie_evidence import (
    PHOTO_ARCHIVE_EXECUTOR_REVISION, PHOTO_ARCHIVE_SHA, PHOTO_PLAN_ARCHIVE_SHA, PHOTO_PLAN_EXECUTOR_REVISION,
)
from scenario_receipts import canonical


CLI = ("import sys; sys.path.insert(0, sys.argv.pop(1)); "
       "from skyrim_autotest.cli import main; raise SystemExit(main())")
STRICT_EXECUTORS = {PHOTO_ARCHIVE_SHA: PHOTO_ARCHIVE_EXECUTOR_REVISION,
                    PHOTO_PLAN_ARCHIVE_SHA: PHOTO_PLAN_EXECUTOR_REVISION}


def verify(run, archive_bytes, binding):
    return bind(verified_group(run, archive_bytes, PHOTO_GROUP), **binding)


def verified_group(run, archive_bytes, group, *, reviewed_hashes=STRICT_EXECUTORS):
    """Run the exact reviewed producer's independent verifier for one group."""
    require(sha256(archive_bytes).hexdigest() in reviewed_hashes, "Expected a reviewed strict photo executor")
    with TemporaryDirectory(prefix="lp-photo-proof-") as directory:
        archive = Path(directory) / "executor.zip"
        archive.write_bytes(archive_bytes)
        process = subprocess.run([sys.executable, "-I", "-B", "-X", "utf8", "-c", CLI, str(archive),
                                  "verify-photo", "--run-directory", str(run), "--group", group],
                                 capture_output=True, timeout=60)
    try:
        proof = json.loads(process.stdout)
    except ValueError as error:
        raise ValueError("The reviewed photo verifier returned no verdict") from error
    require(process.returncode == 0, "Official photo archive verification failed: " + str(proof.get("reason")))
    return proof


def bind(proof, state, scenario_sha, journal_sha, captures, framing, observations, scopes, contexts, original):
    try:
        world = proof["world"]
        require(proof["schemaVersion"] == 1 and proof["scope"] == "native-se-strict-photography"
                and proof["status"] == "verified" and proof["terminalRunResult"] == "passed"
                and proof["runId"] == state["id"] and proof["section"] == "steps" and proof["group"] == PHOTO_GROUP
                and proof["scenarioSha256"] == scenario_sha and proof["journalSha256"] == journal_sha
                and world["game"] == state["game"] and world["port"] == state["port"] and world["worldGeneration"] == 1
                and proof["pairedComparison"] is True and proof["renderedContentVerified"] is False,
                "Official photo proof has a different run, group, world, result or original inputs")
        require(len(proof["frames"]) == len(proof["photographs"]) == 2
                and [capture["stage"] for capture in captures] == list(PHOTO_IDS),
                "Official photo proof must contain exactly two frames and originals")
        joined = []
        for frame, shot, capture in zip(proof["frames"], proof["photographs"], captures, strict=True):
            stage = capture["stage"]
            photo_id = PHOTO_IDS[stage]
            frame_name, shot_name = f"{stage}-frame", f"{stage}-original"
            bind_step(frame, frame_name, frame["line"], "photography-frame-ready",
                      state, observations, scopes, contexts, original)
            bind_step(shot, shot_name, shot["captureLine"], "tool",
                      state, observations, scopes, contexts, original)
            wire = dict(scopes[shot_name])[shot["captureLine"]]
            require(wire["tool"] == "capture" and wire["args"]["checkpointId"] == photo_id
                    and wire["args"]["requireProviderEvent"] is True and shot["photoId"] == photo_id
                    and shot["cellFormId"] == CELL_FORM and observations[frame_name]["line"] < shot["captureLine"],
                    "Official photo capture line is not the exact original strict LP request")
            require(shot["artifact"] == {
                "file": f"photography-artifacts/photography/original/{photo_id}.png",
                "sha256": capture["original"]["sha256"], "metadataFile": f"photo-{photo_id}.json",
                "metadataSha256": capture["metadata"]["sha256"],
            }, "Official photo artifact differs from the accepted LP PNG or sidecar")
            declaration = state["scenario"]["steps"][contexts[frame_name]["index"]]["args"]["request"]["framing"]
            require(canonical(frame["framing"]) == canonical(declaration),
                    "Official frame proof differs from calibrated LP framing")
            if framing == "calf":
                require_region(frame, shot)
            else:
                require(frame["region"] is None and shot["region"] == {}, "Unexpected full-body regional proof")
            joined.append({"stage": stage, "frameLine": frame["line"], "captureLine": shot["captureLine"],
                           "frameReceiptId": frame["receipt"]["receiptId"], "photoReceiptId": shot["receipt"]["receiptId"]})
    except (KeyError, IndexError, TypeError, AttributeError) as error:
        raise ValueError(f"Incomplete official photo archive evidence: {error}") from error
    return {"proof": proof, "boundStages": joined, "visualAssessmentPending": True}


def bind_step(proof, name, line, kind, state, observations, scopes, contexts, original):
    receipt = proof["receipt"]
    context, observation = contexts[name], observations[name]
    step = state["scenario"]["steps"][context["index"]]
    row = dict(scopes[name]).get(line, {})
    require(type(line) is int and 0 < line < observation["line"] and row.get("kind") == kind
            and row.get("scenarioStep") == context and receipt["receiptId"] == context["receiptId"]
            and receipt["step"] == {"section": "steps", "index": context["index"], "name": name,
                                    "argsSha256": sha256(canonical(step["args"])).hexdigest()},
            f"Official capture proof does not bind the original {name} step and source line")
    for key, source in (("receipt", "receipt"), ("response", "file")):
        path = Path(observation[source])
        require(receipt[key] == {"file": path.name, "sha256": sha256(original(path)).hexdigest()},
                f"Official photo archive refers to a different {name} receipt or response")


def require_region(frame, shot):
    width, height = CALF_REGION["imageWidthPixels"], CALF_REGION["imageHeightPixels"]
    span = CALF_REGION["minimumAnchorSpanPixels"]
    tolerance = CALF_REGION["maximumAnchorDriftPixels"]
    require(shot["original"]["width"] == width and shot["original"]["height"] == height
            and 0 <= shot["region"]["acrossCaptureDriftPixels"] <= tolerance,
            "Original calf raster or motion exceeds the reviewed calibration")
    for sample in (frame["region"], shot["region"]["before"], shot["region"]["after"]):
        require(sample["contract"] == "bone-segment-aabb/1" and sample["declaredRasterPixels"] == [width, height]
                and sample["anchorSpanPixels"] >= span and 0 <= sample["maximumObservedDriftPixels"] <= tolerance,
                "Original calf projection does not meet the reviewed span and subpixel drift")
