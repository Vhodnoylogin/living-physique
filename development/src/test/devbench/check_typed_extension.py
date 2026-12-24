"""Verify the compiled schema with the exact Autotest parser, without Skyrim."""

import argparse
from copy import deepcopy
from io import BytesIO
import json
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
from zipfile import ZipFile

from build_standalone import AUTOTEST_COMMIT, sha


def require(condition, message):
    if not condition:
        raise ValueError(message)


def refuses(check):
    try:
        check()
    except ValueError:
        return
    raise ValueError("Autotest accepted an invalid declaration or observation")


def verify(build):
    from skyrim_autotest import inspect_extension, scenarios, test_extension

    proof = json.loads((build / "build-proof.json").read_bytes())
    manifest_path = build / proof["extensionManifest"]["name"]
    descriptor_path = build / proof["autotestDescriptor"]["name"]
    artifact_path = build / proof["artifact"]["name"]
    for field, path in (("extensionManifest", manifest_path), ("autotestDescriptor", descriptor_path),
                        ("artifact", artifact_path)):
        require(sha(path) == proof[field]["sha256"], f"Changed {field}")
    descriptor_bytes = descriptor_path.read_bytes()
    image = artifact_path.read_bytes()
    require(descriptor_bytes + b"\0" in image, "Compiled DLL does not contain the exact observed descriptor")
    require(b"living_physique_actor_v1\0" in image, "Compiled DLL does not contain the legacy provider name")

    manifest = test_extension.parse_manifest(manifest_path.read_bytes())
    export = manifest["exports"]["actor-snapshot"]
    require(export["providerModule"]["sha256"] == sha(artifact_path), "Manifest pins a different sidecar")
    expected_modules = {"livingphysique.dll", "devbench.dll"}
    require({pin["basename"] for pin in export["requiredModules"]} == expected_modules,
            "Manifest omits an observed dependency")
    for pin in export["requiredModules"]:
        require(any(Path(path).name.casefold() == pin["basename"] and digest == pin["sha256"]
                    and sha(Path(path)) == digest for path, digest in proof["inputs"].items()),
                f"Manifest pins a different {pin['basename']}")
    registration = {"kind": export["provider"], "descriptor": json.loads(descriptor_bytes)}
    inspect_extension.require_registration({"extensions": [registration]}, export["provider"], export["inputSchema"])
    refuses(lambda: inspect_extension.require_registration({"extensions": [registration, registration]},
                                                           export["provider"], export["inputSchema"]))

    actor = "0x00000014"
    step = {"name": "exact-player-readback", "tool": "test-extension", "args": {
        "extension": manifest["id"], "version": manifest["version"], "operation": "actor-snapshot",
        "request": {"targetFormId": actor}}, "assert": [{"path": "result.lp.actorFormId", "equals": actor}]}
    scenario = {"schemaVersion": 1, "name": "Offline typed manifest check", "steps": [step]}
    config = {"game_edition": "se", "test_extensions": [{"path": str(manifest_path), "sha256": sha(manifest_path)}]}
    scenarios.validate(scenario)
    plan, _ = test_extension.prepare(config, scenario)
    require(len(plan) == 1 and next(iter(plan.values()))["export"] == export, "Unexpected Autotest snapshot plan")
    refuses(lambda: test_extension.prepare({**config, "game_edition": "vr"}, scenario))
    bad_actor = deepcopy(scenario)
    bad_actor["steps"][0]["args"]["request"]["targetFormId"] = "not-a-form"
    refuses(lambda: test_extension.prepare(config, bad_actor))

    # The following responses are modeled. They exercise parser expectations for
    # the LP payload and stale observations without claiming that Skyrim sent them.
    game = {"pid": 42, "birth": 139000000000000000}
    envelope = {"schemaVersion": 2, "contract": "owned-snapshot-v2", "provider": export["provider"],
                "providerVersion": export["providerVersion"], "ok": True, "readOnly": True,
                "lifecycleEpoch": 2, "process": {"identityAvailable": True, "pid": game["pid"],
                                                 "createdFileTime100ns": game["birth"]}}
    token, epoch = inspect_extension.require_capabilities(export, {**envelope, "actions": ["capabilities", "snapshot"]},
                                                         game, [step["args"]["request"]])
    nonce = "7" * 32
    sample = {**envelope, "available": True, "sample": {"phase": "skse_main_thread_task", "lifecycleEpoch": 2,
                "requestNonce": nonce, "clock": "steady_clock", "producerMonotonicNs": 300, "sequence": 1},
              "lp": {"contract": "living_physique.actor_readback", "schemaVersion": 1, "actorFormId": actor,
                     "inventoryOpen": True, "worldPaused": True, "available": True, "ready": True,
                     "hasState": False, "admissionActive": True, "session": 1, "nutritionMode": 1, "pendingReceipts": 0}}
    admission = {"session": token, "epoch": epoch}
    request = step["args"]["request"]
    cursor = inspect_extension.snapshot_cursor(export, request, sample, game, 1, admission, nonce)
    require(cursor["sequence"] == 1, "Unexpected modeled sample cursor")
    refuses(lambda: inspect_extension.snapshot_cursor(export, request, sample, game, 1, admission, "8" * 32))
    refuses(lambda: inspect_extension.snapshot_cursor(export, request, sample, game, 1, {**admission, "epoch": 3}, nonce))
    return {"autotestCommit": AUTOTEST_COMMIT, "sidecarSha256": sha(artifact_path),
            "manifestSha256": sha(manifest_path), "compiledDescriptorAndManifest": "passed",
            "modeledSampleAndNegativeControls": "passed", "gameLaunched": False}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--build", type=Path, required=True)
    parser.add_argument("--autotest-checkout", type=Path, required=True)
    args = parser.parse_args()
    build = args.build.resolve(strict=True)
    archive = subprocess.check_output(["git", "archive", "--format=zip", AUTOTEST_COMMIT, "skyrim_autotest"],
                                      cwd=args.autotest_checkout.resolve(strict=True))
    with TemporaryDirectory(dir=build) as target, ZipFile(BytesIO(archive)) as source:
        source.extractall(target)
        sys.path.insert(0, target)
        print(json.dumps(verify(build), indent=2))
