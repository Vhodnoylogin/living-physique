"""Stage NPC integration settings and expected SKEE values using the native core.

No game, MO2, order submission or independent Python simulation is involved.
Actual installed form identities and platform qualification must be supplied
later, after the shared installation reservation is available.
"""
from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path
import subprocess


def sha(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--native", type=Path, required=True)
    parser.add_argument("--output-dir", type=Path, required=True)
    args = parser.parse_args()
    root = Path(__file__).resolve().parents[3]
    native = args.native.resolve(strict=True)
    output = args.output_dir.resolve()
    if output == root or (output.is_relative_to(root) and not output.is_relative_to(root / "target")):
        raise ValueError("Generated evidence belongs under target/ or outside the repository")
    if any(part.casefold() in {"data", "mods", "overwrite", "downloads", "profiles"} for part in output.parts):
        raise ValueError("Refusing a live game/mod/profile output directory")
    resources = root / "src/main/resources"
    settings_path = resources / "settings.json"
    settings = json.loads(settings_path.read_text(encoding="utf-8"))
    settings["actors"] = {"player": True, "companions": False, "otherNPCs": True}
    settings["nutrition"]["mode"] = "off"
    profile_paths = sorted((resources / "profiles").glob("*.json"))
    profiles = [json.loads(path.read_text(encoding="utf-8")) for path in profile_paths]
    configuration = {"settings": settings, "profiles": profiles}
    prefix = {"schema": 1, "config": configuration, "profile": settings["maleProfile"]}
    requests = [{**prefix, "op": "initial", "day": 0}]
    def call(request: dict) -> dict:
        result = subprocess.run([str(native)], input=json.dumps(request) + "\n",
                                capture_output=True, text=True, encoding="utf-8",
                                check=True, timeout=10)
        response = json.loads(result.stdout)
        if not response.get("ok"):
            raise RuntimeError(f"Native oracle rejected fixture: {response}")
        return response

    responses = [call(requests[0])]
    requests.append({**prefix, "op": "activity", "state": responses[0]["state"],
                     "day": 0, "activity": "smithing", "units": 100})
    responses.append(call(requests[1]))
    output.mkdir(parents=True, exist_ok=True)
    staged = output / "settings.json"
    staged.write_text(json.dumps(settings, indent=2) + "\n", encoding="utf-8")
    oracle = {
        "schemaVersion": 1, "status": "offline-staged-not-installed-not-submitted",
        "sourceSettings": {"path": str(settings_path), "sha256": sha(settings_path)},
        "settings": {"path": str(staged), "sha256": sha(staged)},
        "native": {"path": str(native), "sha256": sha(native)},
        "profiles": [{"path": str(path), "sha256": sha(path)} for path in profile_paths],
        "profile": settings["maleProfile"], "activity": "smithing", "units": 100,
        "scope": "Two stationary male humanoids in a fresh fixture; exactly one explicit NPC action. "
                 "Absolute initial day is arbitrary: both observations must stay inside the initial grace period. "
                 "No automatic craft detection or visual quality claim.",
        "storageTolerance": 0.000001,
        "controlMorphs": responses[0]["morphs"], "trainedMorphs": responses[1]["morphs"],
        "requests": requests, "responses": responses,
        "liveRequirements": ["Foundation settled clearance and an exclusive installation window",
                             "Actual installed fixture/reference/base identities from current load order",
                             "Pinned DLL/PEX/settings/profile/body TRI/SKSE/RaceMenu/runtime inputs",
                             "Polygon actor/SKEE observation mapping qualified for the exact platform",
                             "Owner-authorized bounded launch, restoration and raw evidence collection"],
    }
    destination = output / "oracle.json"
    destination.write_text(json.dumps(oracle, indent=2) + "\n", encoding="utf-8")
    print(json.dumps({"oracle": str(destination), "sha256": sha(destination),
                      "status": oracle["status"], "requests": len(requests)}))


if __name__ == "__main__":
    main()
