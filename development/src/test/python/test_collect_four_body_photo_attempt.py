"""Join modeled LP brackets to the shape of the scoped strict archive verdict."""

from copy import deepcopy
from hashlib import sha256
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from collect_four_body_photo_attempt import (
    ANGLES, CELL_FORM, PLAYER, STAGES, EvidenceFiles, bind_group, capture_paths, verify_declaration,
)
from scenario_receipts import canonical


CASE = "himbo-w50-hinterland"
INCARNATION = {"sessionId": "original-observer", "loadGeneration": 1, "runtimeHandle": 2}
NAME = "ArmsFore"
KEY = "LivingPhysique.Morphs"


def modeled(angle):
    group = f"lp-{CASE}-{angle}"
    state = {"id": "controlled", "game": {"pid": 13}, "port": 17573,
             "scenario": {"steps": []}, "photography": {"photos": {}}}
    proof = {"schemaVersion": 1, "scope": "native-se-strict-photography", "status": "verified",
             "terminalRunResult": "passed", "runId": state["id"], "section": "steps", "group": group,
             "scenarioSha256": "scenario", "journalSha256": "journal", "pairedComparison": True,
             "renderedContentVerified": False, "world": {"game": state["game"], "port": state["port"], "worldGeneration": 1},
             "frames": [], "photographs": []}
    observations, scopes, contexts, inputs = {}, {}, {}, {}

    def accepted(name, args, line, marker_kind, result):
        index = len(state["scenario"]["steps"])
        state["scenario"]["steps"].append({"name": name, "args": args})
        receipt_id = f"{index:032x}"
        context = {"receiptId": receipt_id, "section": "steps", "index": index, "requestAttempt": 1}
        contexts[name] = context
        observations[name] = {"line": line + 15, "receipt": f"{name}.receipt.json", "file": f"{name}.json",
                              "response": result}
        scopes[name] = [(line, {"kind": marker_kind, "scenarioStep": context})]
        receipt_proof = {"receiptId": receipt_id, "step": {
            "section": "steps", "index": index, "name": name, "argsSha256": sha256(canonical(args)).hexdigest(),
        }}
        for key, filename, data in (("receipt", f"{name}.receipt.json", canonical(context)),
                                    ("response", f"{name}.json", canonical(result))):
            inputs[filename] = data
            receipt_proof[key] = {"file": filename, "sha256": sha256(data).hexdigest()}
        return receipt_proof, context

    for index, stage in enumerate(STAGES):
        base = 100 * (index + 1)
        prefix = f"{stage}-{angle}"
        frame_step, shot_step = f"{prefix}-frame", f"{prefix}-original"
        photo_id, png, metadata = capture_paths(group, stage)
        framing = {"comparisonGroup": group, "targetRegion": "full-body"}
        receipt, _ = accepted(frame_step, {"request": {"framing": framing}}, base + 1, "photography-frame-ready", {})
        proof["frames"].append({"line": base + 1, "framing": framing, "region": None, "receipt": receipt})
        observations[f"{prefix}-lp-before"] = {"line": base + 17}
        observations[f"{prefix}-lp-after"] = {"line": base + 61}
        observations[f"{prefix}-restore"] = {"line": base + 80, "response": {
            part: {"restored": True} for part in ("camera", "hud")
        }}
        value = (0., .08, -.06)[index]
        for side, offset in (("before", 20), ("after", 70)):
            observations[f"{prefix}-morph-{side}-{NAME.lower()}"] = {"line": base + offset,
                "response": {"morph": {"value": value}, "incarnation": INCARNATION}}
        inputs[Path(png).name] = f"distinct original for {photo_id}".encode()
        image_sha = sha256(inputs[Path(png).name]).hexdigest()
        sidecar = {"sha256": image_sha, "actorSelector": PLAYER, "morphKey": KEY,
                   "morphs": {NAME: value}, "morphsAfter": {NAME: value},
                   "before": {"actor": {"weight": 50}, "incarnation": INCARNATION},
                   "after": {"actor": {"weight": 50}, "incarnation": INCARNATION}}
        inputs[metadata] = canonical(sidecar)
        metadata_sha = sha256(inputs[metadata]).hexdigest()
        artifact = {**sidecar, "metadataName": metadata, "metadataSha256": metadata_sha}
        state["photography"]["photos"][photo_id] = artifact
        capture = base + 40
        receipt, context = accepted(shot_step, {"request": {"configuration": {"morphKey": KEY, "morphs": [NAME]}}},
                                    capture, "tool", {"artifact": artifact})
        wire = scopes[shot_step][0][1]
        wire.update(tool="capture", args={"checkpointId": photo_id, "requireProviderEvent": True})
        for line in (capture - 2, capture + 2):
            scopes[shot_step].append((line, {"scenarioStep": context, "kind": "tool", "tool": "papyrus",
                "args": {"action": "call", "script": "NiOverride", "function": "GetBodyMorph",
                         "args": [{"form": PLAYER["reference"]}, NAME, KEY]}, "result": {"returned": value}}))
        scopes[shot_step].sort(key=lambda row: row[0])
        proof["photographs"].append({"photoId": photo_id, "captureLine": capture, "cellFormId": CELL_FORM,
            "region": {}, "receipt": receipt, "original": {"width": 1920, "height": 1080},
            "artifact": {"file": png, "metadataFile": metadata, "sha256": image_sha, "metadataSha256": metadata_sha}})
    return proof, state, CASE, angle, 50, "scenario", "journal", observations, scopes, contexts, Path("archive"), inputs


def run_model(model):
    *arguments, inputs = model
    return bind_group(*arguments, lambda path: inputs[path.name])


class FourBodyCaptureBindingTests(unittest.TestCase):
    def test_two_angles_each_correlate_exactly_three_images(self):
        report = {}
        for angle in ANGLES:
            report.update(run_model(modeled(angle)))
        self.assertEqual(set(report), {f"{stage}-{angle}" for stage in STAGES for angle in ANGLES})
        self.assertEqual(len({shot["sha256"] for shot in report.values()}), 6)

    def test_refuses_missing_third_image_or_foreign_angle(self):
        trial = modeled("side")
        trial[0]["photographs"].pop()
        with self.assertRaisesRegex(ValueError, "three separately"):
            run_model(trial)
        trial = modeled("side")
        trial[0]["group"] = f"lp-{CASE}-front"
        with self.assertRaisesRegex(ValueError, "different run, angle"):
            run_model(trial)

    def test_refuses_substituted_original_or_earlier_racemenu_sample(self):
        trial = modeled("side")
        png = trial[0]["photographs"][1]["artifact"]["file"].split("/")[-1]
        trial[-1][png] = b"other image"
        with self.assertRaisesRegex(ValueError, "different PNG"):
            run_model(trial)
        trial = modeled("front")
        trial[8]["trained-front-original"][-1][1]["result"]["returned"] = .09
        with self.assertRaisesRegex(ValueError, "RaceMenu readings disagree"):
            run_model(trial)
        trial = modeled("front")
        before = trial[8]["trained-front-original"][0]
        trial[8]["trained-front-original"][0] = (1, before[1])
        with self.assertRaisesRegex(ValueError, "do not bracket the render"):
            run_model(trial)

    def test_exact_review_permits_only_real_pair_substitution(self):
        with TemporaryDirectory() as directory:
            pair = Path(directory) / "Test.ess", Path(directory) / "Test.skse"
            pair[0].write_bytes(b"TESV_SAVEGAME model")
            pair[1].write_bytes(b"SKSE model")
            hashes = {path.suffix[1:] + "Sha256": sha256(path.read_bytes()).hexdigest() for path in pair}
            reviewed = {"name": f"LP four-body reference photography {CASE}", "cell": "QASmoke",
                        "steps": [], "fixture": {"saveStem": "STATIC_NONPLAYABLE_MODEL", "essSha256": "a", "skseSha256": "b"}}
            scenario = {**deepcopy(reviewed), "fixture": {"saveStem": "Test", **hashes}}
            state = {"gameEdition": "se", "fixture": scenario["fixture"], "scenario": scenario}
            verify_declaration(scenario, state, reviewed, CASE, pair, EvidenceFiles())
            pair[0].write_bytes(b"TESV_SAVEGAME something else")
            with self.assertRaisesRegex(ValueError, "exact review-bound ESS"):
                verify_declaration(scenario, state, reviewed, CASE, pair, EvidenceFiles())
            scenario["steps"].append({"name": "unapproved"})
            with self.assertRaisesRegex(ValueError, "differs from the reviewed"):
                verify_declaration(scenario, state, reviewed, CASE, pair, EvidenceFiles())


if __name__ == "__main__":
    unittest.main()
