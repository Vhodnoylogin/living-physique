"""Synthetic artifacts/transport only: these tests are never game acceptance."""
from copy import deepcopy
from hashlib import sha256
import ast
import json
import os
from pathlib import Path
import struct
import tempfile
import unittest
from unittest.mock import patch
import zlib

import compare_player_photo_series as photo

PLAYER = {"reference": "0x00000014", "base": "0x00000007"}
GAME = {"pid": 91, "birth": 1234, "path": "C:/synthetic/SkyrimSE.exe"}
INC = {"sessionId": "synthetic-observer", "loadGeneration": 3, "runtimeHandle": 88}
TRANSFORM = {"translation": [0., 0., 0.], "rotationRowMajor": [1., 0., 0., 0., 1., 0., 0., 0., 1.], "scale": 1.}
POLICY = {"bones": sorted(photo.REQUIRED_BONES), "translationTolerance": 1., "rotationTolerance": .02, "scaleTolerance": .01}


def png(value=80, width=1920, height=1080):
    def chunk(kind, payload):
        return struct.pack(">I", len(payload))+kind+payload+struct.pack(">I", zlib.crc32(kind+payload)&0xffffffff)
    return (b"\x89PNG\r\n\x1a\n"+chunk(b"IHDR", struct.pack(">IIBBBBB", width, height, 8, 0, 0, 0, 0))+
            chunk(b"IDAT", zlib.compress((b"\0"+bytes([value])*width)*height))+chunk(b"IEND", b""))


def fake_exchange(command, requests):
    """Simple fake transport, deliberately not a Python LP formula."""
    result = []
    for request in requests:
        if request["op"] == "initial":
            data = bytearray(192)
            data[:12] = b"LPST"+struct.pack("<II", 2, 176)
            result.append({"ok": True, "state": list(data)})
        else:
            data = bytes(request["state"])
            conditions = [struct.unpack_from("<d", data, 28+24*i)[0] for i in range(6)]
            value = 0 if conditions[0] == 0 else .25 if conditions[0] > 0 else -.25
            result.append({"ok": True, "regions": {r: {"condition": c} for r, c in zip(photo.REGIONS, conditions)},
                           "nutrition": {"reserve": 0}, "morphs": {n: value for n in photo.WITNESSES[request["profile"]].values()}})
    return result


class PlayerPhotoSeriesTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory(prefix="lp-photo-series-synthetic-")
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name)
        self.stock = photo.stock_config(photo.ROOT/"src/main/resources")
        self.oracle = fake_exchange
        self.series = self.fixture()

    def pin(self, name, data):
        (self.root/name).write_bytes(data)
        return {"path": name, "sha256": sha256(data).hexdigest()}

    def fixture(self, family="himbo", native=None, dimensions=(1920, 1080)):
        self.config = deepcopy(self.stock)
        if family != "himbo":
            self.config["settings"]["femaleProfile"] = family
        native_pin = self.pin("fake-native.exe", b"synthetic; never launched") if native is None else {
            "path": str(native), "sha256": sha256(Path(native).read_bytes()).hexdigest()}
        result = {"schemaVersion": 1, "family": family, "player": PLAYER, "native": native_pin,
                  "producer": {"revision": "f"*40, "archive": self.pin("fake-producer.zip", b"synthetic archive")},
                  "posePolicy": POLICY, "captures": []}
        names = sorted(set(photo.WITNESSES[family].values()))
        width, height = dimensions
        for i, (stage, condition, day) in enumerate(zip(photo.STAGES, (0, .5, -.4), (0, 21, 42))):
            command = [str(self.root/native_pin["path"])]
            seed, = self.oracle(command, [{"schema": 1, "op": "initial", "profile": family, "config": self.config, "day": day}])
            expected, = self.oracle(command, [{"schema": 1, "op": "evaluate", "profile": family, "config": self.config,
                "state": photo.projection_state(seed["state"], [condition]*6, 0)}])
            morphs = {name: expected["morphs"][name] for name in names}
            image_pin = self.pin(f"original-{i}.png", png(80+i, width, height))
            size = (self.root/image_pin["path"]).stat().st_size
            receipt = {"ok": True, "kind": "screenshot", "provider": "openshaders", "uiExcluded": True,
                "inconclusive": False, "degraded": [], "sceneMismatch": False, "readyBy": "event", "runId": 10+i,
                "bytes": size, "path": f"C:/original-run/photo-{i}.png", "checkpointId": f"photo-{i}",
                "requestId": f"photo-{i}#{10+i}#1", "width": width, "height": height, "cellFormID": 0x32AE7}
            ready = {"requestId": receipt["requestId"], "ok": True, "uiExcluded": True,
                     "width": width, "height": height, "renderFrame": 100+i}
            def measurement(sequence):
                return {"actor": {**PLAYER, "loaded3D": True, "sex": "male" if family == "himbo" else "female",
                    "race": "0x00013746", "weight": 100}, "incarnation": INC, "cell": "0x00032AE7",
                    "lighting": {"sampledSceneLights": [], "providerObservation": {"scope": "scene",
                        "truncated": False, "coverage": {"truncated": False}, "count": 0}},
                    "nativePhotography": {"protocol": "photography-readback/2", "edition": "se", "runtimeVersion": "1.7.104.0",
                        "phase": "skse_main_thread_task", "projectionSource": "primary-flat-ni-camera-world-to-cam",
                        "atomicRenderSnapshot": False, "freezeTime": False, "ui": {"paused": False, "blockingMenu": False},
                        "process": {"identityAvailable": True, "pid": GAME["pid"], "createdFileTime100ns": GAME["birth"]},
                        "actor": {"reference": PLAYER["reference"], "runtimeHandle": 88, "position": [0., 0., 0.], "angles": [0., 0., 0.]},
                        "camera": {"world": TRANSFORM, "worldToCam": [1.]*16, "frustum": {"left": -1., "right": 1.,
                            "top": 1., "bottom": -1., "near": 1., "far": 10000., "orthographic": False}, "eyeFrustums": [],
                            "viewport": [0., 1., 1., 0.], "projectedBoundCorners": [
                                {"projected": True, "uvDepth": [.5, .5, 10.]} for _ in range(8)]},
                        "sample": {"lifecycleEpoch": 1, "sequence": sequence, "producerMonotonicNs": 1000+sequence}}}
            def pose(sequence):
                return {"reference": PLAYER["reference"], "incarnation": INC, "renderSynchronized": False,
                    "units": "skyrim_engine_units", "observerVersion": "synthetic", "providerModule": {
                        "path": "C:/synthetic/Observer.dll", "sha256": "a"*64}, "inputSchemaSha256": "b"*64,
                    "rootIdentity": {"sampledRootToken": 12, "firstPerson": False,
                        "identityBasis": "sampled_pointer_and_handle_changes_no_object_retention", "unobservedAddressReuseDetectable": False},
                    "bones": {name: {"local": deepcopy(TRANSFORM), "world": deepcopy(TRANSFORM)} for name in POLICY["bones"]},
                    "sample": {"game": GAME, "session": INC["sessionId"], "worldGeneration": 1, "epoch": 3,
                        "sequence": sequence, "clock": 2000+sequence, "clockId": "synthetic steady"}}
            metadata = {"status": "verified", "actorSelector": PLAYER, "actorTag": PLAYER["reference"]+":"+PLAYER["base"],
                "morphKey": photo.KEY, "morphs": morphs, "morphsAfter": morphs, "sha256": image_pin["sha256"], "bytes": size,
                "imageInfo": {"format": "png", "width": width, "height": height}, "image": receipt["path"],
                "atomicRenderSnapshot": False, "renderedContentVerified": False, "group": "same-view",
                "runId": "same-owned-executor-run", "gameIdentity": GAME, "profile": "test", "testProfileName": "owned",
                "at": 100+i*10, "finishedAt": 101+i*10, "receipt": receipt,
                "captureIntent": {"runId": 10+i, "checkpointId": f"photo-{i}", "game": GAME, "port": 9000,
                    "worldGeneration": 1, "cursor": i*10, "expectedCellFormID": 0x32AE7},
                "captureWindow": {"cursorBefore": i*10, "cursorAfter": i*10+2, "matchingEvents": [
                    {"seq": i*10+1, "topic": "capture.ready", "data": ready}, {"seq": i*10+2, "topic": "capture.saved", "data": receipt}]},
                "rendererEvidence": {"renderFrame": 100+i, "readySequence": i*10+1, "savedSequence": i*10+2},
                "before": measurement(i*10+1), "after": measurement(i*10+2), "poseBefore": pose(i*10+1), "poseAfter": pose(i*10+2)}
            lp = {"contract": "living_physique.actor_readback", "schemaVersion": 1, "actorFormId": PLAYER["reference"], "session": 9,
                "available": True, "ready": True, "hasState": True, "admissionActive": True, "worldPaused": False,
                "inventoryOpen": False, "nutritionMode": 0, "admittedMeals": 0, "pendingReceipts": 0,
                "cached": {"baseFormId": PLAYER["base"], "incarnation": 5, "revision": i+1, "day": day,
                    "nutritionDay": day, "nutritionSource": 0, "reserve": 0, "pendingCommands": 0, "conditions": [condition]*6}}
            rows = {name: {"kind": "tool", "tool": "platform", "args": {"operation": "world.read", "request": {
                    "quantity": "body-morph-storage", "actor": PLAYER, "morph": name, "key": photo.KEY}},
                "result": {"actor": {**PLAYER, "loaded3D": True}, "incarnation": INC, "morph": {"value": value}}}
                for name, value in morphs.items()}
            result["captures"].append({"stage": stage, "original": image_pin,
                "metadata": self.pin(f"photo-{i}.json", json.dumps(metadata).encode()), "lpBefore": deepcopy(lp),
                "lpAfter": deepcopy(lp), "keyedReadsBefore": deepcopy(rows), "keyedReadsAfter": deepcopy(rows)})
        return deepcopy(result)

    def compare(self):
        command = [str((self.root/self.series["native"]["path"]).resolve())]
        with patch.object(photo, "exchange", side_effect=self.oracle):
            return photo.compare(self.series, self.config, command, root=self.root, stock=self.stock)

    def change_metadata(self, index, path, value):
        metadata = json.loads((self.root/self.series["captures"][index]["metadata"]["path"]).read_bytes())
        target = metadata
        for key in path[:-1]: target = target[key]
        target[path[-1]] = value
        self.series["captures"][index]["metadata"] = self.pin(f"photo-{index}.json", json.dumps(metadata).encode())

    def test_valid_synthetic_series_retains_limits_and_does_not_require_one_camera_lease(self):
        result = self.compare()
        self.assertTrue(result["pass"])
        self.assertFalse(result["gameQualified"])
        self.assertFalse(result["activityDeliveryProven"])
        self.assertEqual([x["stage"] for x in result["checkpoints"]], list(photo.STAGES))

    def test_explicit_idle_pair_reuses_pose_projection_and_original_checks(self):
        self.series = self.fixture("bhunp")
        self.series["captures"].pop(1)
        with self.assertRaisesRegex(ValueError, "neutral, trained, rested"):
            self.compare()
        native = [str((self.root / self.series["native"]["path"]).resolve())]
        with patch.object(photo, "exchange", side_effect=self.oracle):
            report = photo.compare(self.series, self.config, native, root=self.root, stock=self.stock, idle_pair=True)
        self.assertEqual([entry["stage"] for entry in report["checkpoints"]], list(photo.IDLE_STAGES))
        self.assertFalse(report["photographsAccepted"])

    def test_calibrated_calf_can_crop_body_and_still_checks_owned_morph(self):
        self.series = self.fixture("bhunp")
        self.series["captures"].pop(1)
        for index in (0, 1):
            for side in ("before", "after"):
                self.change_metadata(index, (side, "nativePhotography", "camera", "projectedBoundCorners"), [])
        native = [str((self.root / self.series["native"]["path"]).resolve())]
        with patch.object(photo, "exchange", side_effect=self.oracle):
            with self.assertRaisesRegex(ValueError, "Actor enclosing bound"):
                photo.compare(self.series, self.config, native, root=self.root, stock=self.stock, idle_pair=True)
            report = photo.compare(self.series, self.config, native, root=self.root, stock=self.stock,
                                   idle_pair=True, calf_frame=True)
            self.assertEqual(report["checkpoints"][-1]["morphs"]["Soleus"]["native"], [-.25, -.25])
            self.series["captures"][-1]["keyedReadsBefore"]["Soleus"]["result"]["morph"]["value"] = .25
            with self.assertRaisesRegex(ValueError, "native condition projection"):
                photo.compare(self.series, self.config, native, root=self.root, stock=self.stock,
                              idle_pair=True, calf_frame=True)

    def test_four_families_use_the_real_stock_witness_selection(self):
        for family in photo.WITNESSES:
            with self.subTest(family=family):
                self.series = self.fixture(family)
                self.assertEqual(self.compare()["witnessesByRegion"], photo.WITNESSES[family])

    def test_missing_phase_reordered_clock_wrong_sign_session_or_pending_work_are_refused(self):
        base = deepcopy(self.series)
        mutations = [lambda s: s["captures"].pop(), lambda s: s["captures"].reverse(),
            lambda s: s["captures"][1]["lpBefore"].update(nutritionMode=1),
            lambda s: s["captures"][1]["lpAfter"].update(session=10),
            lambda s: s["captures"][2]["lpBefore"]["cached"].update(conditions=[.2]*6),
            lambda s: s["captures"][2]["lpBefore"]["cached"].update(day=20, nutritionDay=20),
            lambda s: s["captures"][1]["lpBefore"]["cached"].update(pendingCommands=1)]
        for index, mutate in enumerate(mutations):
            self.series = deepcopy(base); mutate(self.series)
            with self.subTest(index=index), self.assertRaises(ValueError): self.compare()

    def test_independent_key_and_incarnation_and_native_match_cannot_be_supplied_by_metadata(self):
        base = deepcopy(self.series)
        name = next(iter(base["captures"][1]["keyedReadsBefore"]))
        for kind in ("key", "incarnation", "value", "missing"):
            self.series = deepcopy(base)
            row = self.series["captures"][1]["keyedReadsBefore"][name]
            if kind == "key": row["args"]["request"]["key"] = "Foreign.Key"
            elif kind == "incarnation": row["result"]["incarnation"] = {**INC, "runtimeHandle": 99}
            elif kind == "value": row["result"]["morph"]["value"] = 0
            else: self.series["captures"][1]["keyedReadsAfter"].pop(name)
            with self.subTest(kind=kind), self.assertRaises(ValueError): self.compare()

    def test_changed_root_pose_projection_location_weight_or_process_are_refused(self):
        base = deepcopy(self.series)
        changes = [(('poseBefore', 'rootIdentity', 'sampledRootToken'), 99),
            (('poseAfter', 'bones', POLICY['bones'][0], 'world', 'translation'), [2., 0., 0.]),
            (('after', 'nativePhotography', 'actor', 'position'), [1., 0., 0.]),
            (('before', 'nativePhotography', 'camera', 'worldToCam'), [2.]*16),
            (('after', 'actor', 'weight'), 50), (('after', 'nativePhotography', 'process', 'pid'), 92),
            (('poseAfter', 'sample', 'worldGeneration'), 2)]
        for path, value in changes:
            self.series = deepcopy(base); self.change_metadata(1, path, value)
            with self.subTest(path=path), self.assertRaises(ValueError): self.compare()

    def test_bad_renderer_hud_event_order_replayed_samples_and_bytes_are_refused(self):
        base = deepcopy(self.series)
        changes = [(('receipt', 'uiExcluded'), False), (('rendererEvidence', 'renderFrame'), 100),
            (('captureWindow', 'matchingEvents'), []), (('poseBefore', 'sample', 'sequence'), 1), (('at',), 99)]
        for path, value in changes:
            self.series = deepcopy(base); self.change_metadata(1, path, value)
            with self.subTest(path=path), self.assertRaises(ValueError): self.compare()
        self.series = deepcopy(base); self.series["captures"][1]["original"]["sha256"] = "0"*64
        with self.assertRaisesRegex(ValueError, "SHA-256"): self.compare()

    def test_stock_rule_drift_is_not_covered_by_a_zero_baseline(self):
        self.config["settings"]["rules"]["gain"]["arms"] += .001
        with self.assertRaisesRegex(ValueError, "stock inputs"): self.compare()

    def test_pose_policy_can_tighten_but_cannot_loosen_reviewed_tolerances(self):
        baseline = deepcopy(self.series)
        for field in ("translationTolerance", "rotationTolerance", "scaleTolerance"):
            self.series = deepcopy(baseline)
            self.series["posePolicy"][field] *= 2
            with self.subTest(field=field), self.assertRaisesRegex(ValueError, "reviewed tolerances"):
                self.compare()
        self.series = deepcopy(baseline)
        self.series["posePolicy"].update(translationTolerance=0, rotationTolerance=0, scaleTolerance=0)
        self.assertTrue(self.compare()["pass"])

    def test_independent_unrebased_calendar_is_optional_and_checked_when_present(self):
        for capture in self.series["captures"]:
            for side in ("Before", "After"):
                capture["scene"+side] = {"playerLoaded": True, "cell": {"formId": "0x00032AE7"},
                    "position": [0., 0., 0.], "daysPassed": capture["lp"+side]["cached"]["day"]}
        self.assertTrue(all(x["independentCalendarBracket"] for x in self.compare()["checkpoints"]))
        self.series["captures"][1]["sceneAfter"]["daysPassed"] += .1
        with self.assertRaisesRegex(ValueError, "scene/calendar"): self.compare()

    def test_original_png_crc_is_checked_without_resizing(self):
        data = bytearray(png()); data[29] ^= 1
        with self.assertRaisesRegex(ValueError, "CRC"): photo.png_info(bytes(data))

    def test_higher_native_1440p_series_is_accepted_without_resampling(self):
        self.series = self.fixture(dimensions=(2560, 1440))
        report = self.compare()
        self.assertTrue(all(x["imageInfo"] == {"format": "png", "width": 2560, "height": 1440}
                            for x in report["checkpoints"]))

    def test_original_native_dimensions_must_match_across_stages(self):
        capture = self.series["captures"][1]
        meta = json.loads((self.root/capture["metadata"]["path"]).read_bytes())
        raw = png(81, 2560, 1440)
        capture["original"] = self.pin("original-1.png", raw)
        meta.update(sha256=capture["original"]["sha256"], bytes=len(raw),
                    imageInfo={"format": "png", "width": 2560, "height": 1440})
        meta["receipt"].update(bytes=len(raw), width=2560, height=1440)
        meta["captureWindow"]["matchingEvents"][0]["data"].update(width=2560, height=1440)
        meta["captureWindow"]["matchingEvents"][1]["data"] = deepcopy(meta["receipt"])
        capture["metadata"] = self.pin("photo-1.json", json.dumps(meta).encode())
        with self.assertRaisesRegex(ValueError, "dimensions differ"): self.compare()

    @unittest.skipUnless(os.environ.get("LP_PHOTO_NATIVE"), "explicit native CLI for C++ smoke required")
    def test_real_cpp_projects_synthetic_recorded_conditions(self):
        self.oracle = photo.exchange
        self.series = self.fixture(native=Path(os.environ["LP_PHOTO_NATIVE"]).resolve())
        self.assertTrue(self.compare()["pass"])

    @unittest.skipUnless(os.environ.get("LP_PHOTO_EXECUTOR_SOURCE"), "explicit archived producer source for field drift check required")
    def test_archived_producer_still_emits_the_consumed_artifact_fields(self):
        # Structural drift only. Neither source inspection nor synthetic replies
        # can prove a loaded producer, correct rendering or camera restoration.
        tree = ast.parse(Path(os.environ["LP_PHOTO_EXECUTOR_SOURCE"]).read_text(encoding="utf-8"))
        function, = [n for n in tree.body if isinstance(n, ast.FunctionDef) and n.name == "photo"]
        emitted = set()
        for node in ast.walk(function):
            if isinstance(node, ast.Assign):
                for target in node.targets:
                    if isinstance(target, ast.Name) and target.id == "entry" and isinstance(node.value, ast.Dict):
                        emitted.update(k.value for k in node.value.keys if isinstance(k, ast.Constant))
                    if isinstance(target, ast.Subscript) and isinstance(target.value, ast.Name) and target.value.id == "entry" and isinstance(target.slice, ast.Constant):
                        emitted.add(target.slice.value)
            if isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute) and isinstance(node.func.value, ast.Name) and node.func.value.id == "entry" and node.func.attr == "update":
                emitted.update(k.arg for k in node.keywords)
        self.assertLessEqual({"status", "actorSelector", "morphs", "morphsAfter", "before", "after", "poseBefore", "poseAfter",
            "captureIntent", "captureWindow", "receipt", "rendererEvidence", "imageInfo", "sha256", "bytes", "at", "finishedAt"}, emitted)


if __name__ == "__main__":
    unittest.main()
