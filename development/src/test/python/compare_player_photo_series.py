"""Check a single-view, existing-player neutral -> trained -> rested photo series.

Metadata fields follow the archived Autotest 96f305bc photo-*.json artifacts.
The producer archive/revision are explicit input pins, so a later camera-lease
fix can retain this artifact contract. No Autotest code is imported or executed.

CLI: --series manifest.json --resources <LP resources> --output report.json
The manifest has schemaVersion:1, family, player:{reference,base}, native and
producer:{revision,archive}, posePolicy:{bones,translationTolerance,
rotationTolerance,scaleTolerance}, and captures in neutral/trained/rested order.
native/archive/metadata/original are {path,sha256} pins (relative to manifest).
Each capture also contains raw lpBefore/lpAfter payloads and complete original
keyedReadsBefore/keyedReadsAfter platform rows keyed by the witness names below.
Optional sceneBefore/sceneAfter are independent unpaused scene payloads with
daysPassed, playerLoaded, cell.formId and position, using the unre-based clock.
The pose tolerances may tighten the reviewed 1-unit/.02-matrix-entry/.01-scale
limits; a manifest cannot loosen them. Native PNGs must be at least 1920x1080,
at most 8192 pixels per side and 16,777,216 pixels, with equal series dimensions.

Minimal manifest layout (replace every placeholder with original evidence):
  {"schemaVersion":1,"family":"himbo","player":{"reference":"0x00000014",
   "base":"0x00000007"},"native":{"path":"CLI.exe","sha256":"<SHA256>"},
   "producer":{"revision":"<40-hex>","archive":{"path":"portable.zip",
   "sha256":"<SHA256>"}},"posePolicy":{"bones":["<named nodes>"],
   "translationTolerance":1,"rotationTolerance":0.02,"scaleTolerance":0.01},
   "captures":[{"stage":"neutral","metadata":{"path":"photo.json",
   "sha256":"<SHA256>"},"original":{"path":"original.png","sha256":"<SHA256>"},
   "lpBefore":null,"lpAfter":null,"keyedReadsBefore":{},"keyedReadsAfter":{}},
   {"stage":"trained"},{"stage":"rested"}]}
All three capture objects need the same complete fields. lpBefore/lpAfter are
original living_physique.actor_readback payloads; keyed maps require every
unique name in WITNESSES[family], each with its complete original tool row.

This checks recorded consistency and original-file custody, not capture-provider
qualification, rendering/pose atomicity, artistic quality, input delivery, natural
activity, or the cause of a recorded LP condition. Metadata is not signed. Keep
the owned run, deployment, event journal, camera-lease/restoration and gameplay
evidence. A numeric pass does not grant game or photograph acceptance.
"""
from copy import deepcopy
from hashlib import sha256
import argparse
import json
import math
from pathlib import Path
import re
import struct
import zlib

from compare_live_meal import require
from live_modes.projection_oracle import REGIONS, projection_state
from stock_pacing import ROOT, exchange, read


METADATA_BASIS = "96f305bcff3740da8718ba8e46e2db82b00d6fd3"
KEY = "LivingPhysique.Morphs"
STAGES = ("neutral", "trained", "rested")
IDLE_STAGES = ("neutral", "rested")
MAX_DAY = math.nextafter(float(2**63), 0.)
MAX_PIXELS = 16_777_216
REQUIRED_BONES = {"NPC Pelvis [Pelv]", "NPC Spine2 [Spn2]", "NPC Head [Head]",
                  "NPC L Hand [LHnd]", "NPC R Hand [RHnd]", "NPC L Foot [Lft ]", "NPC R Foot [Rft ]"}
WITNESSES = {
    "himbo": dict(zip(REGIONS, ("ArmsFore", "ArmsDelts", "PecsMass", "LegsGlutes", "TorsoBackSize", "LegsThigh"))),
    "cbbe": dict(zip(REGIONS, ("Arms", "MuscleArms", "BigTorso", "BigTorso", "BigTorso", "Thighs"))),
    "3ba": dict(zip(REGIONS, ("Arms", "MuscleArms", "BigTorso", "BigTorso", "BigTorso", "CalfSize"))),
    "bhunp": dict(zip(REGIONS, ("Biceps", "Deltoid", "BigTorso", "BigTorso", "BigTorso", "Soleus"))),
}


def number(value, low=-1e100, high=1e100):
    return type(value) in (int, float) and low <= value <= high


def integer(value, low=1):
    return type(value) is int and low <= value < 2**64


def close(a, b, tolerance=1e-4):
    if type(a) is dict and type(b) is dict:
        return a.keys() == b.keys() and all(close(a[k], b[k], tolerance) for k in a)
    if type(a) is list and type(b) is list:
        return len(a) == len(b) and all(close(x, y, tolerance) for x, y in zip(a, b))
    if type(a) in (int, float) or type(b) in (int, float):
        return number(a) and number(b) and abs(a - b) <= tolerance
    return type(a) is type(b) and a == b


def pinned(spec, root, inputs, limit=32 * 1024 * 1024):
    require(type(spec) is dict and type(spec.get("path")) is str and
            type(spec.get("sha256")) is str and re.fullmatch(r"[0-9a-f]{64}", spec["sha256"]),
            "An exact path and SHA-256 input pin is required")
    path = (root / spec["path"]).resolve()
    require(path.is_file() and 0 < path.stat().st_size <= limit, "Pinned input missing or exceeds bound")
    data = path.read_bytes()
    require(sha256(data).hexdigest() == spec["sha256"], "Pinned input SHA-256 mismatch: " + str(path))
    inputs[str(path)] = spec["sha256"]
    return path, data


def png_info(data):
    """Bounded PNG CRC/encoded-stream check; no scaling or pixel writes."""
    require(data.startswith(b"\x89PNG\r\n\x1a\n"), "Original is not a PNG")
    offset, compressed, header, ended = 8, bytearray(), None, False
    while offset < len(data):
        require(offset + 12 <= len(data), "Truncated PNG chunk")
        size, = struct.unpack_from(">I", data, offset)
        kind = data[offset + 4:offset + 8]
        end = offset + size + 12
        require(end <= len(data), "Truncated PNG payload")
        payload = data[offset + 8:end - 4]
        require(zlib.crc32(kind + payload) & 0xffffffff == struct.unpack_from(">I", data, end - 4)[0], "PNG CRC mismatch")
        if header is None:
            require(kind == b"IHDR" and size == 13, "PNG needs one initial IHDR")
            header = struct.unpack(">IIBBBBB", payload)
            width, height, depth, colour, compression, filtering, interlace = header
            require(1920 <= width <= 8192 and 1080 <= height <= 8192 and width * height <= MAX_PIXELS and
                    depth == 8 and colour in (0, 2, 4, 6) and not (compression or filtering or interlace),
                    "Expected original noninterlaced PNG of at least 1920x1080 within pixel bound")
        elif kind == b"IHDR":
            raise ValueError("Duplicate PNG header")
        elif kind == b"IDAT":
            compressed.extend(payload)
        elif kind == b"IEND":
            require(size == 0 and end == len(data), "PNG trailing bytes or invalid IEND")
            ended = True
        offset = end
    require(ended and compressed, "PNG pixel stream incomplete")
    stride = width * {0: 1, 2: 3, 4: 2, 6: 4}[header[3]] + 1
    decoder = zlib.decompressobj()
    pixels = decoder.decompress(compressed, stride * height + 1)
    require(len(pixels) == stride * height and decoder.eof and not decoder.unused_data and
            not decoder.unconsumed_tail and all(pixels[row * stride] <= 4 for row in range(height)),
            "PNG encoded pixel stream invalid")
    return {"format": "png", "width": width, "height": height}


def stock_config(resources):
    return {"settings": read(resources / "settings.json"),
            "profiles": [read(path) for path in sorted((resources / "profiles").glob("*.json"))]}


def configuration(config, family, stock):
    require(family in WITNESSES, "Unknown body family")
    expected = deepcopy(stock["settings"])
    if family != "himbo":
        expected["femaleProfile"] = family
    require(config["settings"] == expected and expected["nutrition"]["mode"] == "off" and
            {p["id"]: p for p in config["profiles"]} == {p["id"]: p for p in stock["profiles"]},
            "Use actual stock inputs, with only the declared female family selection")
    profile, = [p for p in config["profiles"] if p["id"] == family]
    rows = {row["output"]: row for row in profile["matrices"]["athletic"]["rows"]}
    for region, name in WITNESSES[family].items():
        require(name in rows and rows[name].get("above", {}).get(region, 0) != 0 and
                rows[name].get("below", {}).get(region, 0) != 0, "Regional witness no longer matches shipped profile")
    return sorted(set(WITNESSES[family].values()))


def checkpoint(raw, stage, player):
    state = raw["cached"]
    require(raw.get("contract") == "living_physique.actor_readback" and type(raw.get("schemaVersion")) is int and raw["schemaVersion"] == 1 and
            raw.get("actorFormId") == player["reference"] and integer(raw.get("session")) and
            all(raw.get(flag) is True for flag in ("available", "ready", "hasState", "admissionActive")) and
            all(raw.get(flag) is False for flag in ("worldPaused", "inventoryOpen")) and
            type(raw.get("nutritionMode")) is int and raw["nutritionMode"] == 0 and
            type(raw.get("admittedMeals")) is int and raw["admittedMeals"] == 0 and
            type(raw.get("pendingReceipts")) is int and raw["pendingReceipts"] == 0,
            "Unavailable unpaused fitness-only LP player bracket")
    require(state.get("baseFormId") == player["base"] and integer(state.get("incarnation")) and
            integer(state.get("revision"), 0) and number(state.get("day"), 0, MAX_DAY) and
            state.get("nutritionDay") == state["day"] and type(state.get("nutritionSource")) is int and
            state["nutritionSource"] == 0 and number(state.get("reserve"), 0, 0) and
            type(state.get("pendingCommands")) is int and state["pendingCommands"] == 0,
            "Incomplete or unsettled LP physiology bracket")
    values = state.get("conditions")
    require(type(values) is list and len(values) == 6 and all(number(x, -1, 1) for x in values) and
            all(x == 0 if stage == "neutral" else x > 0 if stage == "trained" else x < 0 for x in values),
            "All six conditions must match neutral, trained, or below-baseline rested stage")
    return state


def pose(raw, player, policy):
    require(raw.get("reference") == player["reference"] and raw.get("renderSynchronized") is False and
            raw.get("units") == "skyrim_engine_units", "Unavailable third-person pose measurement")
    root = raw["rootIdentity"]
    require(integer(root.get("sampledRootToken")) and root.get("firstPerson") is False and
            root.get("identityBasis") == "sampled_pointer_and_handle_changes_no_object_retention" and
            root.get("unobservedAddressReuseDetectable") is False, "Missing sampled skeleton root identity")
    require(type(raw.get("observerVersion")) is str and raw["observerVersion"] and
            re.fullmatch(r"[0-9a-f]{64}", raw.get("inputSchemaSha256", "")) and
            type(raw["providerModule"].get("path")) is str and
            re.fullmatch(r"[0-9a-f]{64}", raw["providerModule"].get("sha256", "")), "Unpinned pose provider")
    require(set(raw["bones"]) == set(policy["bones"]), "Missing or unexpected named pose bones")
    for bone in raw["bones"].values():
        for space in ("local", "world"):
            transform = bone[space]
            require(type(transform.get("translation")) is list and len(transform["translation"]) == 3 and
                    type(transform.get("rotationRowMajor")) is list and len(transform["rotationRowMajor"]) == 9 and
                    all(number(x) for x in transform["translation"] + transform["rotationRowMajor"]) and
                    number(transform.get("scale"), 1e-12), "Invalid finite bone transform")
    sample = raw["sample"]
    require(all(integer(sample.get(k)) for k in ("worldGeneration", "sequence", "epoch", "clock")) and
            type(sample.get("session")) is str and sample["session"] and
            type(sample.get("clockId")) is str and sample["clockId"], "Missing pose epoch or producer chronology")
    return raw


def same_pose(first, current, policy):
    keys = ("reference", "incarnation", "rootIdentity", "observerVersion", "providerModule", "inputSchemaSha256", "units")
    require(all(first.get(k) == current.get(k) for k in keys) and
            all(first["sample"][k] == current["sample"][k] for k in ("game", "session", "worldGeneration", "epoch", "clockId")),
            "Pose actor, sampled root, provider or owned epoch changed")
    for name in policy["bones"]:
        for space in ("local", "world"):
            a, b = first["bones"][name][space], current["bones"][name][space]
            require(math.dist(a["translation"], b["translation"]) <= policy["translationTolerance"] and
                    max(abs(x-y) for x, y in zip(a["rotationRowMajor"], b["rotationRowMajor"])) <= policy["rotationTolerance"] and
                    abs(a["scale"]-b["scale"]) <= policy["scaleTolerance"], "Named-bone pose changed")


def measurement(raw, player, family, *, calf_frame=False):
    actor, native = raw["actor"], raw["nativePhotography"]
    require(actor.get("reference") == player["reference"] and actor.get("base") == player["base"] and
            actor.get("loaded3D") is True and actor.get("sex") == ("male" if family == "himbo" else "female") and
            number(actor.get("weight"), 0, 100), "Wrong existing player, body sex or actual weight")
    incarnation = raw["incarnation"]
    require(type(incarnation.get("sessionId")) is str and incarnation["sessionId"] and
            integer(incarnation.get("loadGeneration")) and integer(incarnation.get("runtimeHandle")), "Missing native player incarnation")
    require(native.get("protocol") == "photography-readback/2" and native.get("edition") == "se" and
            native.get("runtimeVersion") == "1.7.104.0" and native.get("phase") == "skse_main_thread_task" and
            native.get("projectionSource") == "primary-flat-ni-camera-world-to-cam" and
            native.get("atomicRenderSnapshot") is False and native.get("freezeTime") is False and
            native["ui"].get("paused") is False and native["ui"].get("blockingMenu") is False and
            native["actor"].get("reference") == player["reference"] and
            native["actor"].get("runtimeHandle") == incarnation["runtimeHandle"], "Unavailable flat active-world camera bracket")
    camera = native["camera"]
    require(type(camera.get("worldToCam")) is list and len(camera["worldToCam"]) == 16 and
            all(number(x) for x in camera["worldToCam"]) and camera.get("eyeFrustums") == [] and
            type(camera.get("viewport")) is list and len(camera["viewport"]) == 4 and
            all(number(x) for x in camera["viewport"]), "Missing flat projection matrix or viewport")
    require(type(camera.get("world")) is dict and type(camera["world"].get("translation")) is list and
            len(camera["world"]["translation"]) == 3 and type(camera["world"].get("rotationRowMajor")) is list and
            len(camera["world"]["rotationRowMajor"]) == 9 and
            all(number(x) for x in camera["world"]["translation"] + camera["world"]["rotationRowMajor"]) and
            number(camera["world"].get("scale"), 1e-12) and
            all(number(camera["frustum"].get(k)) for k in ("left", "right", "top", "bottom", "near", "far")) and
            type(camera["frustum"].get("orthographic")) is bool,
            "Missing finite camera world transform or frustum")
    if not calf_frame:
        corners = camera.get("projectedBoundCorners")
        require(type(corners) is list and len(corners) == 8 and all(p.get("projected") is True and
                type(p.get("uvDepth")) is list and len(p["uvDepth"]) == 3 and
                all(number(x) for x in p["uvDepth"]) and 0 < p["uvDepth"][0] < 1 and
                0 < p["uvDepth"][1] < 1 and p["uvDepth"][2] > 0 for p in corners),
                "Actor enclosing bound outside original frame")
    for key in ("position", "angles"):
        require(type(native["actor"].get(key)) is list and len(native["actor"][key]) == 3 and
                all(number(x) for x in native["actor"][key]), "Missing native player location or angles")
    sample = native["sample"]
    require(all(integer(sample.get(k)) for k in ("lifecycleEpoch", "sequence", "producerMonotonicNs")), "Missing camera sample chronology")
    lights = raw["lighting"]
    observed = lights["providerObservation"]
    require(type(lights.get("sampledSceneLights")) is list and observed.get("scope") == "scene" and
            observed.get("truncated") is False and observed["coverage"].get("truncated") is False and
            type(observed.get("count")) is int and observed["count"] == len(lights["sampledSceneLights"]),
            "Incomplete scene light observation")
    return raw


def keyed(row, player, incarnation, name):
    require(row.get("kind") == "tool" and row.get("tool") == "platform" and row["args"].get("operation") == "world.read" and
            row["args"].get("request") == {"quantity": "body-morph-storage", "actor": player, "morph": name, "key": KEY},
            "Keep the independent complete RaceMenu tool row for the exact actor, morph and key")
    result = row["result"]
    require(all(result["actor"].get(k) == v for k, v in player.items()) and result["actor"].get("loaded3D") is True and
            result.get("incarnation") == incarnation and number(result["morph"].get("value"), -1, 1),
            "Independent RaceMenu read has the wrong player incarnation or unavailable value")
    return result["morph"]["value"]


def compare(series, config, native, *, root=Path.cwd(), stock=None, idle_pair=False, calf_frame=False):
    """Validate pinned artifacts and project recorded conditions through real C++."""
    require(not calf_frame or idle_pair and series["family"] == "bhunp",
            "Calf framing belongs to the reviewed BHUNP idle comparison")
    try:
        return _compare(series, config, native, root=Path(root), stock=stock or stock_config(ROOT / "src/main/resources"),
                        expected_stages=IDLE_STAGES if idle_pair else STAGES, calf_frame=calf_frame)
    except (KeyError, TypeError, IndexError, zlib.error) as error:
        raise ValueError("Incomplete or malformed photo-series evidence: " + str(error)) from error


def _compare(series, config, native, *, root, stock, expected_stages, calf_frame):
    require(type(series.get("schemaVersion")) is int and series["schemaVersion"] == 1 and series["player"]["reference"] == "0x00000014" and
            re.fullmatch(r"0x[0-9A-F]{8}", series["player"]["base"]) and series["player"]["base"] != "0x00000000",
            "One exact existing player is required")
    family, player, policy = series["family"], series["player"], series["posePolicy"]
    names = configuration(config, family, stock)
    require(type(policy["bones"]) is list and len(policy["bones"]) == len(set(policy["bones"])) and
            REQUIRED_BONES <= set(policy["bones"]) and len(policy["bones"]) <= 64 and
            all(number(policy.get(k), 0, maximum) for k, maximum in
                (("translationTolerance", 1.), ("rotationTolerance", .02), ("scaleTolerance", .01))),
            "Explicit named pose policy within reviewed tolerances required")
    captures = series["captures"]
    require(type(captures) is list and [c.get("stage") for c in captures] == list(expected_stages),
            "Expected chronological " + ", ".join(expected_stages) + " stages")
    inputs = {}
    native_path, _ = pinned(series["native"], root, inputs)
    require(Path(native[0]).resolve() == native_path and len(native) == 1, "Native command differs from the declared executable pin")
    producer = series["producer"]
    require(re.fullmatch(r"[0-9a-f]{40}", producer["revision"]), "An exact producer revision is required")
    pinned(producer["archive"], root, inputs)
    loaded = []
    for capture in captures:
        _, blob = pinned(capture["metadata"], root, inputs, 4 * 1024 * 1024)
        metadata = json.loads(blob)
        _, pixels = pinned(capture["original"], root, inputs)
        image = png_info(pixels)
        require(metadata.get("status") == "verified" and metadata.get("actorSelector") == player and
                metadata.get("actorTag") == player["reference"] + ":" + player["base"] and
                metadata.get("morphKey") == KEY and metadata.get("sha256") == capture["original"]["sha256"] and
                type(metadata.get("bytes")) is int and metadata["bytes"] == len(pixels) and metadata.get("imageInfo") == image and
                metadata.get("atomicRenderSnapshot") is False and metadata.get("renderedContentVerified") is False,
                "Original bytes or exact observed-player photo metadata differ")
        require(number(metadata.get("at"), 0) and number(metadata.get("finishedAt"), metadata["at"]) and
                type(metadata.get("runId")) is str and metadata["runId"] and type(metadata.get("group")) is str and metadata["group"],
                "Missing photograph run, group or chronology")
        game = metadata["gameIdentity"]
        require(integer(game.get("pid")) and integer(game.get("birth")) and type(game.get("path")) is str and
                game["path"].replace("\\", "/").lower().endswith("/skyrimse.exe"), "Missing owned SE process identity")
        receipt, intent, window = metadata["receipt"], metadata["captureIntent"], metadata["captureWindow"]
        require(receipt.get("ok") is True and receipt.get("kind") == "screenshot" and receipt.get("provider") == "openshaders" and
                receipt.get("uiExcluded") is True and receipt.get("inconclusive") is False and not receipt.get("degraded") and
                receipt.get("sceneMismatch") is False and receipt.get("readyBy") == "event" and
                receipt.get("bytes") == len(pixels) and receipt.get("path") == metadata.get("image") and
                all(receipt.get(k) == image[k] for k in ("width", "height")), "Strict original renderer receipt unavailable")
        require(integer(intent.get("runId")) and receipt.get("runId") == intent["runId"] and
                receipt.get("checkpointId") == intent["checkpointId"] and
                re.fullmatch(re.escape(intent["checkpointId"]) + "#" + str(intent["runId"]) + r"#(?:0|[1-9][0-9]{0,19})", receipt["requestId"]) and
                int(receipt["requestId"].rsplit("#", 1)[1]) < 2**64 and integer(intent.get("port")) and
                intent.get("game") == metadata["gameIdentity"] and integer(intent.get("worldGeneration")) and
                type(intent.get("cursor")) is int and window.get("cursorBefore") == intent["cursor"] and
                integer(window.get("cursorAfter"), intent["cursor"] + 2), "Capture intent does not bind the owned request")
        events = window["matchingEvents"]
        require([e["topic"] for e in events] == ["capture.ready", "capture.saved"] and
                all(integer(e.get("seq")) for e in events) and
                intent["cursor"] < events[0]["seq"] < events[1]["seq"] <= window["cursorAfter"] and
                events[1]["data"] == receipt, "Missing exact ordered renderer/saved events")
        ready = events[0]["data"]
        require(ready.get("requestId") == receipt["requestId"] and ready.get("ok") is True and ready.get("uiExcluded") is True and
                integer(ready.get("renderFrame")) and all(ready.get(k) == image[k] for k in ("width", "height")) and
                metadata["rendererEvidence"].get("renderFrame") == ready["renderFrame"] and
                metadata["rendererEvidence"].get("readySequence") == events[0]["seq"] and
                metadata["rendererEvidence"].get("savedSequence") == events[1]["seq"], "Renderer frame/HUD/image binding differs")
        a, b = (measurement(metadata[k], player, family, calf_frame=calf_frame) for k in ("before", "after"))
        require(all(o["nativePhotography"]["process"].get("identityAvailable") is True and
                    o["nativePhotography"]["process"].get("pid") == game["pid"] and
                    o["nativePhotography"]["process"].get("createdFileTime100ns") == game["birth"] for o in (a, b)),
                "Native camera readback came from a different process")
        require(a["cell"] == b["cell"] and receipt.get("cellFormID") == intent.get("expectedCellFormID") == int(a["cell"], 16),
                "Capture scene stamp differs")
        poses = [pose(metadata[k], player, policy) for k in ("poseBefore", "poseAfter")]
        require(all(p["incarnation"] == a["incarnation"] == b["incarnation"] and
                    p["sample"]["session"] == a["incarnation"]["sessionId"] and
                    p["sample"]["epoch"] == a["incarnation"]["loadGeneration"] and
                    p["sample"]["game"] == intent["game"] and p["sample"]["worldGeneration"] == intent["worldGeneration"] for p in poses),
                "Photo pose and native player incarnation/owned world disagree")
        states = [checkpoint(capture[k], capture["stage"], player) for k in ("lpBefore", "lpAfter")]
        loaded.append((capture, metadata, states, (a, b), poses))
    first = loaded[0]
    lp_identity = (first[0]["lpBefore"]["session"], first[2][0]["incarnation"])
    previous_day, previous_revision, previous_time, renderer_frame, pose_cursor, camera_cursor = -1, -1, -1, -1, None, None
    event_cursor = -1
    hashes, checkpoints, identifiers = set(), [], set()
    for capture, metadata, states, measured, poses in loaded:
        require(metadata["group"] == first[1]["group"] and metadata["runId"] == first[1]["runId"] and
                metadata["gameIdentity"] == first[1]["gameIdentity"] and metadata["profile"] == first[1]["profile"] and
                metadata["testProfileName"] == first[1]["testProfileName"], "Comparison group, run or game/profile changed")
        require(metadata["imageInfo"] == first[1]["imageInfo"], "Original native dimensions differ across the series")
        require(metadata["captureIntent"]["port"] == first[1]["captureIntent"]["port"] and
                metadata["captureIntent"]["cursor"] >= event_cursor,
                "Capture endpoint changed or event intervals overlap/replay")
        require(metadata["at"] > previous_time and states[0]["day"] > previous_day and
                states[0]["revision"] >= previous_revision and states[0]["day"] <= states[1]["day"] and
                states[0]["revision"] <= states[1]["revision"], "Photographs or LP cache are not chronological")
        require(all((capture[k]["session"], state["incarnation"]) == lp_identity for k, state in
                    zip(("lpBefore", "lpAfter"), states)), "LP session/incarnation changed; reload is a different series")
        for observation, p in zip(measured, poses):
            same_pose(first[4][0], p, policy)
            require(observation["incarnation"] == first[3][0]["incarnation"] and
                    all(observation["actor"].get(k) == first[3][0]["actor"].get(k) for k in ("sex", "race", "weight")) and
                    observation["cell"] == first[3][0]["cell"] and
                    all(close(observation["nativePhotography"]["actor"][k], first[3][0]["nativePhotography"]["actor"][k]) for k in ("position", "angles")) and
                    all(close(observation["nativePhotography"]["camera"][k], first[3][0]["nativePhotography"]["camera"][k])
                        for k in ("world", "worldToCam", "frustum", "eyeFrustums", "viewport")) and
                    close(observation["lighting"]["sampledSceneLights"], first[3][0]["lighting"]["sampledSceneLights"]),
                    "Player location, weight, projection or sampled lights changed")
            current_pose = p["sample"]
            current_camera = observation["nativePhotography"]["sample"]
            if pose_cursor:
                require(current_pose["sequence"] > pose_cursor["sequence"] and current_pose["clock"] >= pose_cursor["clock"], "Replayed pose sample")
                require(current_camera["lifecycleEpoch"] == camera_cursor["lifecycleEpoch"] and
                        current_camera["sequence"] > camera_cursor["sequence"] and
                        current_camera["producerMonotonicNs"] >= camera_cursor["producerMonotonicNs"], "Replayed camera sample")
            pose_cursor, camera_cursor = current_pose, current_camera
        frame = metadata["rendererEvidence"]["renderFrame"]
        require(frame > renderer_frame and metadata["sha256"] not in hashes and
                metadata["receipt"]["requestId"] not in identifiers, "Repeated original, request or renderer frame")
        require(set(metadata["morphs"]) == set(metadata["morphsAfter"]) == set(capture["keyedReadsBefore"]) ==
                set(capture["keyedReadsAfter"]) == set(names), "Missing or unexpected owned regional witness")
        requests = [{"schema": 1, "op": "initial", "config": config, "profile": family, "day": state["day"]} for state in states]
        initial = exchange(native, requests)
        results = exchange(native, [{"schema": 1, "op": "evaluate", "config": config, "profile": family,
            "state": projection_state(seed["state"], state["conditions"], state["reserve"])} for seed, state in zip(initial, states)])
        epsilon = config["settings"]["morphEpsilon"]
        matched = {}
        for name in names:
            expected = [result["morphs"][name] for result in results]
            require(abs(expected[1]-expected[0]) <= epsilon, "Native projection drifted across the photograph")
            values = [keyed(capture[k][name], player, measured[i]["incarnation"], name)
                      for i, k in enumerate(("keyedReadsBefore", "keyedReadsAfter"))]
            photo_values = [metadata[k][name] for k in ("morphs", "morphsAfter")]
            require(all(number(v, -1, 1) for v in photo_values) and abs(photo_values[0]-photo_values[1]) <= 1e-6,
                    "Owned key changed across renderer capture")
            if capture["stage"] == "neutral":
                require(expected == values == photo_values == [0, 0], "Neutral LP-owned key must be exactly zero")
            else:
                require(expected[0] * expected[1] > 0 and min(abs(v) for v in expected + values + photo_values) > epsilon and
                        all(v * target > 0 and abs(v-target) <= epsilon + 1e-5
                            for pair in (values, photo_values) for v, target in zip(pair, expected)),
                        "Observed RaceMenu witness differs from the native condition projection")
            matched[name] = {"native": expected, "independent": values, "photo": photo_values}
        for result, state in zip(results, states):
            require([result["regions"][r]["condition"] for r in REGIONS] == state["conditions"] and
                    result["nutrition"]["reserve"] == state["reserve"], "Native projection input was not reproduced")
        scene_fields = {"sceneBefore", "sceneAfter"}
        if scene_fields & capture.keys():
            require(scene_fields <= capture.keys(), "Independent scene bracket incomplete")
            for field, state in zip(("sceneBefore", "sceneAfter"), states):
                scene = capture[field]
                require(scene.get("playerLoaded") is True and scene["cell"].get("formId") == measured[0]["cell"] and
                        number(scene.get("daysPassed"), 0, MAX_DAY) and abs(scene["daysPassed"]-state["day"]) <= 1e-4 and
                        close(scene["position"], measured[0]["nativePhotography"]["actor"]["position"]),
                        "Independent scene/calendar does not match the unrebased LP bracket")
        checkpoints.append({"stage": capture["stage"], "days": [s["day"] for s in states], "morphs": matched,
                            "imageSha256": metadata["sha256"], "imageInfo": metadata["imageInfo"], "renderFrame": frame,
                            "independentCalendarBracket": scene_fields <= capture.keys()})
        previous_day, previous_revision, previous_time = states[1]["day"], states[1]["revision"], metadata["finishedAt"]
        renderer_frame = frame
        event_cursor = metadata["captureWindow"]["cursorAfter"]
        hashes.add(metadata["sha256"])
        identifiers.add(metadata["receipt"]["requestId"])
    require(all(sha256(Path(path).read_bytes()).hexdigest() == digest for path, digest in inputs.items()), "A pinned input changed during comparison")
    return {"pass": True, "scope": "Recorded existing-player photo chronology, input custody, pose and native projection consistency only",
            "metadataContractBasis": METADATA_BASIS, "producerRevision": producer["revision"], "family": family,
            "witnessesByRegion": WITNESSES[family], "checkpoints": checkpoints, "inputs": inputs,
            "gameQualified": False, "photographsAccepted": False, "activityDeliveryProven": False,
            "limits": ["No render/pose atomicity or visible morph quality proof", "Declared brackets still need original owned run/event journal",
                       "No natural-activity or causal chronological simulation claim", "No deployment, fixture VFS, provider or camera restoration qualification"]}


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    for name in ("series", "resources", "output"):
        parser.add_argument("--" + name, type=Path, required=True)
    args = parser.parse_args()
    series_bytes = args.series.read_bytes()
    series = json.loads(series_bytes)
    paths = [args.series, args.resources / "settings.json", *sorted((args.resources / "profiles").glob("*.json")),
             ROOT / "src/main/resources/settings.json", *sorted((ROOT / "src/main/resources/profiles").glob("*.json"))]
    inputs = {str(p.resolve()): sha256(p.read_bytes()).hexdigest() for p in paths}
    native = [str((args.series.parent / series["native"]["path"]).resolve())]
    report = compare(series, stock_config(args.resources), native, root=args.series.parent)
    inputs.update(report["inputs"])
    require(args.output.resolve() not in {Path(p) for p in inputs} and not args.output.exists(), "Use a fresh output path outside pinned inputs")
    require(all(sha256(Path(path).read_bytes()).hexdigest() == digest for path, digest in inputs.items()), "Evidence/configuration changed during comparison")
    args.output.parent.mkdir(parents=True, exist_ok=True)
    with args.output.open("x", encoding="utf-8") as stream:
        json.dump({**report, "inputs": inputs}, stream, indent=2, allow_nan=False)
        stream.write("\n")


if __name__ == "__main__":
    main()
