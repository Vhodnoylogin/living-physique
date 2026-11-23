"""Exercise the BHUNP paired subject with modeled waits and the native Workbench."""

from copy import deepcopy
from hashlib import sha256
import os
from pathlib import Path
import unittest
from unittest.mock import patch

import bhunp_photo_archive_evidence as photo_evidence
from bhunp_photo_archive_evidence import bind
from build_bhunp_idle_photo_steps import (
    CALF_REGION, CELL_FORM, MORPHS, OUTFIT_EDITOR_ID, PHOTO_GROUP, PHOTO_IDS, WAIT_IDS, build, verify_photo_budget,
)
from collect_bhunp_idle_photo_attempt import equipped, replay_elapsed
from compare_player_photo_series import stock_config
from inventory_movie_evidence import PHOTO_PLAN_ARCHIVE_SHA
from scenario_receipts import canonical
from stock_pacing import ROOT, exchange
from test_compare_swim_idle import player, saved


class BhunpPhotoSubjectTests(unittest.TestCase):
    @unittest.skipUnless(os.environ.get("LP_BHUNP_PHOTO_PLAN_ARCHIVE") and os.environ.get("LP_BHUNP_MODELED_PHOTO_DIR"),
                         "set the exact 19ceb41 portable and its modeled photo input directory")
    def test_photo_plan_archive_runs_the_original_strict_photo_verifier(self):
        archive = Path(os.environ["LP_BHUNP_PHOTO_PLAN_ARCHIVE"]).read_bytes()
        self.assertEqual(sha256(archive).hexdigest(), PHOTO_PLAN_ARCHIVE_SHA)
        directory = Path(os.environ["LP_BHUNP_MODELED_PHOTO_DIR"]).resolve()
        # The stock models use a generic group, so inspect the original vendor
        # verdict here. The LP subject bindings are exercised separately below.
        for framing in ("whole", "regional"):
            with self.subTest(framing=framing), patch.object(photo_evidence, "PHOTO_GROUP", "pair"), \
                 patch.object(photo_evidence, "bind", side_effect=lambda proof: proof):
                verdict = photo_evidence.verify(directory / framing, archive, {})
                self.assertEqual(verdict["status"], "verified")
                self.assertEqual(len(verdict["photographs"]), 2)
                self.assertIs(verdict["renderedContentVerified"], False)
        with self.assertRaisesRegex(ValueError, "reviewed strict photo executor"):
            photo_evidence.verify(directory / "whole", archive + b"x", {})

    def test_restores_camera_through_all_fourteen_native_waits(self):
        fixture = {"saveStem": "synthetic-only", "essSha256": "a"*64, "skseSha256": "b"*64}
        scenario = build(fixture)
        self.assertEqual(scenario["fixture"], fixture)
        steps = {step["name"]: step for step in scenario["steps"]}
        first, last = list(steps).index(WAIT_IDS[0]), list(steps).index(WAIT_IDS[-1])
        self.assertEqual(list(steps)[first:last + 1], list(WAIT_IDS))
        self.assertTrue(all(steps[name]["args"]["request"]["hours"] == 24 for name in WAIT_IDS))
        self.assertLess(list(steps).index("neutral-restore"), first)
        self.assertGreater(list(steps).index("rested-frame"), last)
        requests = [steps[f"{stage}-frame"]["args"]["request"] for stage in PHOTO_IDS]
        self.assertEqual(*requests)
        self.assertEqual(requests[0]["framing"]["azimuthDegrees"], 90)
        for stage, identifier in PHOTO_IDS.items():
            request = steps[f"{stage}-original"]["args"]["request"]
            self.assertEqual(request["photoId"], identifier)
            self.assertEqual(request["configuration"]["morphs"], list(MORPHS))

    def test_calibrated_regional_pair_replaces_only_two_frame_requests(self):
        fixture = {"saveStem": "synthetic-only", "essSha256": "a"*64, "skseSha256": "b"*64}
        whole, regional = build(fixture), build(fixture, "calf")
        changed = [after for before, after in zip(whole["steps"], regional["steps"], strict=True) if before != after]
        self.assertEqual([step["name"] for step in changed], ["neutral-frame", "rested-frame"])
        for step in changed:
            policy = step["args"]["request"]["framing"]
            self.assertEqual(policy["targetRegion"], "bone-segment")
            self.assertEqual(policy["region"], CALF_REGION)
        changed[0]["args"]["request"]["framing"]["region"]["bones"].clear()
        self.assertEqual(len(changed[1]["args"]["request"]["framing"]["region"]["bones"]), 2)

    def test_two_originals_require_two_slots(self):
        verify_photo_budget({"photography": {"maximumPhotos": 2}})
        for maximum in (None, True, 1, 2., 33):
            with self.subTest(maximum=maximum), self.assertRaisesRegex(ValueError, "two available"):
                verify_photo_budget({"photography": {"maximumPhotos": maximum}})

    def test_equipped_armor_requires_the_pinned_item_and_complete_observation(self):
        pants = {"formId": "0xE1000815", "editorId": OUTFIT_EDITOR_ID, "equipped": True}
        response = {"owner": {"formId": "0x00000014"}, "truncated": False, "returned": 1, "count": 1, "items": [pants]}
        self.assertEqual(equipped(response), pants)
        with self.assertRaisesRegex(ValueError, "incomplete"):
            equipped({**response, "truncated": True})
        with self.assertRaisesRegex(ValueError, "Pants"):
            equipped({**response, "items": [{**pants, "equipped": False}]})


class OfficialBhunpPhotoBindingTests(unittest.TestCase):
    def modeled(self, framing):
        fixture = {"saveStem": "modeled", "essSha256": "a"*64, "skseSha256": "b"*64}
        scenario = build(fixture, framing)
        state = {"id": "modeled", "game": {"pid": 1}, "port": 2, "scenario": scenario}
        proof = {"schemaVersion": 1, "scope": "native-se-strict-photography", "status": "verified",
                 "terminalRunResult": "passed", "runId": state["id"], "section": "steps", "group": PHOTO_GROUP,
                 "scenarioSha256": "scenario", "journalSha256": "journal", "pairedComparison": True,
                 "renderedContentVerified": False, "world": {"game": state["game"], "port": 2, "worldGeneration": 1},
                 "frames": [], "photographs": []}
        observations, scopes, contexts, inputs, captures = {}, {}, {}, {}, []
        region = {"contract": "bone-segment-aabb/1", "declaredRasterPixels": [1920, 1080],
                  "anchorSpanPixels": 400, "maximumObservedDriftPixels": .5}
        for stage, photo_id in PHOTO_IDS.items():
            for operation, kind in (("frame", "photography-frame-ready"), ("original", "tool")):
                name = f"{stage}-{operation}"
                index, step = next((i, step) for i, step in enumerate(scenario["steps"]) if step["name"] == name)
                line = index * 10 + 1
                context = {"receiptId": f"{index:032x}", "section": "steps", "index": index, "requestAttempt": 1}
                contexts[name] = context
                observations[name] = {"line": line + 3}
                row = {"kind": kind, "scenarioStep": context}
                scopes[name] = [(line, row)]
                receipt = {"receiptId": context["receiptId"], "step": {"section": "steps", "index": index, "name": name,
                           "argsSha256": sha256(canonical(step["args"])).hexdigest()}}
                for source, key in (("receipt", "receipt"), ("file", "response")):
                    filename = f"{name}-{key}.json"
                    inputs[filename] = filename.encode()
                    observations[name][source] = filename
                    receipt[key] = {"file": filename, "sha256": sha256(inputs[filename]).hexdigest()}
                if operation == "frame":
                    proof["frames"].append({"line": line, "receipt": receipt,
                        "region": deepcopy(region) if framing == "calf" else None,
                        "framing": deepcopy(step["args"]["request"]["framing"])})
                else:
                    row.update(tool="capture", args={"checkpointId": photo_id, "requireProviderEvent": True})
                    capture = {"stage": stage, "original": {"sha256": "original"}, "metadata": {"sha256": "metadata"}}
                    captures.append(capture)
                    proof["photographs"].append({"photoId": photo_id, "captureLine": line, "cellFormId": CELL_FORM,
                        "receipt": receipt, "original": {"width": 1920, "height": 1080},
                        "artifact": {"file": f"photography-artifacts/photography/original/{photo_id}.png",
                                     "sha256": "original", "metadataFile": f"photo-{photo_id}.json",
                                     "metadataSha256": "metadata"},
                        "region": {"before": deepcopy(region), "after": deepcopy(region), "acrossCaptureDriftPixels": .5}
                                  if framing == "calf" else {}})
        return proof, {"state": state, "scenario_sha": "scenario", "journal_sha": "journal", "captures": captures,
                       "framing": framing, "observations": observations, "scopes": scopes, "contexts": contexts,
                       "original": lambda path: inputs[path.name]}

    def test_binds_paired_full_body_and_calf_archives(self):
        for mode in ("full-body", "calf"):
            proof, arguments = self.modeled(mode)
            self.assertEqual([stage["stage"] for stage in bind(proof, **arguments)["boundStages"]], list(PHOTO_IDS))

    def test_rejects_other_group_failed_subject_unbound_lines_and_degraded_crop(self):
        baseline, arguments = self.modeled("calf")
        for mutation, message in (
                (lambda p: p.update(group="other"), "different run, group"),
                (lambda p: p.update(terminalRunResult="failed"), "different run, group"),
                (lambda p: p["frames"][1].update(line=p["frames"][0]["line"]), "source line"),
                (lambda p: p["photographs"][1]["receipt"]["response"].update(sha256="other"), "different rested-original"),
                (lambda p: p["photographs"][1]["artifact"].update(sha256="other"), "LP PNG or sidecar"),
                (lambda p: p["photographs"][1]["region"]["after"].update(anchorSpanPixels=399.9), "reviewed span"),
                (lambda p: p["photographs"][1]["region"].update(acrossCaptureDriftPixels=.51), "reviewed calibration")):
            proof = deepcopy(baseline)
            mutation(proof)
            with self.subTest(message=message), self.assertRaisesRegex(ValueError, message):
                bind(proof, **arguments)


@unittest.skipUnless(os.environ.get("LP_PHOTO_NATIVE"), "set the exact native Workbench")
class BhunpPhotoReplayTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.native = [str(Path(os.environ["LP_PHOTO_NATIVE"]).resolve())]
        cls.config = stock_config(ROOT / "src/main/resources")
        cls.config["settings"]["femaleProfile"] = "bhunp"
        common = {"schema": 1, "profile": "bhunp", "config": cls.config}
        seed, = exchange(cls.native, [{**common, "op": "initial", "day": 10.}])
        cls.decoded = saved(seed, 1)
        cls.bounds = {"neutral": (10.002, 10.009), "rested": (24.04, 24.05)}
        endpoints = (10.003, 10.006, 24.042, 24.047)
        recorded = exchange(cls.native, [{**common, "op": "advance", "state": seed["state"], "day": day}
                                         for day in endpoints])
        brackets = []
        for revision, result in enumerate(recorded, 1):
            raw = player(result, revision)
            raw.update(nutritionMode=0, contract="living_physique.actor_readback", schemaVersion=1)
            raw["cached"]["nutritionSource"] = 0
            brackets.append(raw)
        cls.captures = [{"stage": "neutral", "lpBefore": brackets[0], "lpAfter": brackets[1]},
                        {"stage": "rested", "lpBefore": brackets[2], "lpAfter": brackets[3]}]
        cls.waits = []
        for index, action_id in enumerate(WAIT_IDS):
            start = 10.01 + index * 1.002
            cls.waits.append({"actionId": action_id, "commandId": str(index),
                              "world": {"runId": "modeled"}, "cellFormId": CELL_FORM, "startDay": start,
                              "endDay": start + 1, "elapsedGameHours": 24.,
                              "beforeRequestedAtMonotonic": 3 * index, "afterReceivedAtMonotonic": 3 * index + 1})

    def test_passive_replay_matches_both_photo_brackets_after_observed_waits(self):
        report = replay_elapsed(self.captures, self.decoded, self.waits, self.bounds, self.config, self.native)
        self.assertEqual(report["totalObservedHours"], 336.)
        self.assertEqual(report["projectedSoleus"][:2], [0., 0.])
        self.assertTrue(all(value < -.15 for value in report["projectedSoleus"][2:]))

    def test_partial_time_and_relabelled_rest_are_rejected(self):
        waits = deepcopy(self.waits)
        waits[-1]["endDay"] -= .1
        with self.assertRaisesRegex(ValueError, "observed game clock"):
            replay_elapsed(self.captures, self.decoded, waits, self.bounds, self.config, self.native)
        altered = deepcopy(self.captures)
        altered[-1]["lpBefore"]["cached"]["conditions"][-1] -= .01
        with self.assertRaisesRegex(ValueError, "passive replay"):
            replay_elapsed(altered, self.decoded, self.waits, self.bounds, self.config, self.native)
