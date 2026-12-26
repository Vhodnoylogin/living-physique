"""Create a runtime-only development ZIP; never install, publish or launch Skyrim."""
from __future__ import annotations

import argparse
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import re
import struct
import sys
import zipfile

sys.dont_write_bytecode = True
from build import ROOT, local_path, output_path


def digest(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def read_required(path: Path) -> bytes:
    if not path.is_file() or path.is_symlink():
        raise ValueError(f"Required ordinary file is missing: {path}")
    data = path.read_bytes()
    if not data:
        raise ValueError(f"Required file is empty: {path}")
    return data


def validate_dll(data: bytes) -> None:
    if len(data) < 64 or data[:2] != b"MZ":
        raise ValueError("Plugin is not a Windows PE DLL")
    offset = struct.unpack_from("<I", data, 0x3C)[0]
    if offset + 26 > len(data) or data[offset:offset + 4] != b"PE\0\0":
        raise ValueError("Plugin has an invalid PE header")
    machine = struct.unpack_from("<H", data, offset + 4)[0]
    characteristics = struct.unpack_from("<H", data, offset + 22)[0]
    magic = struct.unpack_from("<H", data, offset + 24)[0]
    if machine != 0x8664 or magic != 0x20B or not characteristics & 0x2000:
        raise ValueError("Plugin must be a Windows x64 DLL")


def source_hashes() -> dict[str, str]:
    files = [ROOT / name for name in ("CMakeLists.txt", "README.md", ".gitignore", "LICENSE")]
    # The SDK editor has its own build, source lock and machine-local configuration.
    def scan_error(error: OSError) -> None:
        raise error

    for current, dirs, names in os.walk(ROOT / "development", onerror=scan_error):
        if Path(current) == ROOT / "development":
            dirs[:] = [name for name in dirs if name != "morphbench-plugin"]
        files.extend(Path(current) / name for name in names)
    suffixes = {".cpp", ".hpp", ".h", ".py", ".json", ".yaml", ".yml", ".psc", ".md", ".txt", ".sha256"}
    return {path.relative_to(ROOT).as_posix(): digest(path.read_bytes())
            for path in files if path.is_file() and not path.is_symlink()
            and "__pycache__" not in path.parts
            and (path.suffix.casefold() in suffixes or path.name in {".gitignore", "NOTICES"})}


def mcm_payload(directory: Path) -> dict[str, bytes]:
    esp = read_required(directory / "LivingPhysiqueMCM.esp")
    if len(esp) < 24 or esp[:4] != b"TES4" or struct.unpack_from("<I", esp, 8)[0] != 0:
        raise ValueError("Optional MCM requires its ordinary ESP, without ESM/ESL flags")
    payload = {"LivingPhysiqueMCM.esp": esp}
    for name in ("LivingPhysique", "LivingPhysiqueMCM"):
        data = read_required(directory / "Scripts" / (name + ".pex"))
        if len(data) < 16 or data[:4] != b"\xfa\x57\xc0\xde":
            raise ValueError(f"Optional MCM requires compiled {name}.pex")
        payload["Scripts/" + name + ".pex"] = data
    return payload


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--build-dir", default="target/native")
    parser.add_argument("--config", default="Release")
    parser.add_argument("--dll", help="Explicit built LivingPhysique.dll path")
    parser.add_argument("--script", default="target/papyrus/LivingPhysique.pex",
                        help="Optional compiled Papyrus API, never a source PSC")
    parser.add_argument("--require-api", action="store_true",
                        help="Fail if the optional Papyrus API has not been compiled")
    parser.add_argument("--mcm-dir", help="Optional build.py mcm output directory; includes its matching API, MCM PEX and regular ESP")
    parser.add_argument("--output", default="target/package/Living Physique - Activity-Driven Body Morphs.zip")
    args = parser.parse_args()
    build_dir = output_path(args.build_dir)
    output = output_path(args.output)
    if output.suffix.casefold() != ".zip":
        raise ValueError("--output must name a ZIP file")
    if args.dll:
        dll = local_path(args.dll)
    else:
        dll = build_dir / args.config / "LivingPhysique.dll"
        if not dll.is_file():
            dll = build_dir / "LivingPhysique.dll"
    dll_data = read_required(dll)
    validate_dll(dll_data)
    resources = ROOT / "development/src/main/resources"
    payload: dict[str, bytes] = {"SKSE/Plugins/LivingPhysique.dll": dll_data}
    settings_path = resources / "settings.json"
    settings_data = read_required(settings_path)
    if not isinstance(json.loads(settings_data), dict):
        raise ValueError("settings.json must contain a JSON object")
    payload["SKSE/Plugins/LivingPhysique/settings.json"] = settings_data
    profiles = sorted((resources / "profiles").glob("*.json"))
    if not profiles:
        raise ValueError("At least one authored profile JSON is required")
    included_profiles = 0
    for profile in profiles:
        data = read_required(profile)
        definition = json.loads(data)
        if not isinstance(definition, dict):
            raise ValueError(f"Profile must contain a JSON object: {profile}")
        if type(definition.get("supported")) is not bool:
            raise ValueError(f"Profile must declare boolean support: {profile}")
        if not definition["supported"]:
            continue
        payload[f"SKSE/Plugins/LivingPhysique/profiles/{profile.name}"] = data
        included_profiles += 1
    if not included_profiles:
        raise ValueError("At least one supported body profile is required")
    notices = resources / "NOTICES"
    if notices.is_file():
        payload["NOTICES.txt"] = read_required(notices)
    else:
        notice_files = sorted(path for path in notices.rglob("*") if path.is_file())
        if not notice_files:
            raise ValueError("Authored dependency notices are required at development/src/main/resources/NOTICES")
        for notice in notice_files:
            if notice.suffix.casefold() not in {".txt", ".md"}:
                raise ValueError(f"Only notice text belongs in NOTICES: {notice}")
            payload[f"NOTICES/{notice.relative_to(notices).as_posix()}"] = read_required(notice)
    payload["NOTICES/LivingPhysique-MIT.txt"] = read_required(ROOT / "LICENSE")
    payload["NOTICES/projection-source.json"] = read_required(ROOT / "development/src/main/dependencies/projection-source.json")
    licenses = resources / "licenses"
    provenance_data = read_required(licenses / "provenance.json")
    provenance = json.loads(provenance_data)
    license_records = provenance.get("files", [])
    if not isinstance(license_records, list) or not license_records:
        raise ValueError("Dependency licence provenance must list the exact notice files")
    payload["NOTICES/provenance.json"] = provenance_data
    for record in license_records:
        name = record.get("file", "")
        if not name or Path(name).name != name or "/" in name or "\\" in name:
            raise ValueError("Dependency licence provenance contains an invalid filename")
        data = read_required(licenses / name)
        if digest(data) != record.get("sha256"):
            raise ValueError(f"Dependency licence text differs from its provenance: {name}")
        payload[f"NOTICES/{name}"] = data
    user_file = resources / "USER.md"
    if user_file.exists():
        payload["USER.md"] = read_required(user_file)
    if args.mcm_dir:
        payload.update(mcm_payload(local_path(args.mcm_dir)))
        api_status = "compiled API included from matching MCM component; game behavior not tested"
    elif (script := local_path(args.script)).exists():
        script_data = read_required(script)
        if len(script_data) < 4 or script_data[:4] != b"\xfa\x57\xc0\xde":
            raise ValueError("Papyrus API file does not have a compiled Skyrim PEX header")
        payload["Scripts/LivingPhysique.pex"] = script_data
        api_status = "compiled API included; game behavior not tested"
    else:
        if args.require_api:
            raise ValueError(f"Compile the Papyrus API first: {script}")
        api_status = "omitted: LivingPhysique.pex has not been compiled; Papyrus API unavailable"
    version = re.search(r"^project\(LivingPhysique VERSION ([0-9]+\.[0-9]+\.[0-9]+) LANGUAGES CXX\)$",
                        (ROOT / "CMakeLists.txt").read_text(encoding="utf-8"), re.MULTILINE)
    if not version:
        raise ValueError("Missing CMake product version")
    manifest = {
        "product": "Living Physique",
        "version": version.group(1),
        "createdUtc": datetime.now(timezone.utc).isoformat(),
        "qualification": "development build; game qualification pending; offline evidence is recorded separately",
        "runtimes": ["SE", "AE", "VR"],
        "runtimeStatus": "compile targets only; no game acceptance claimed",
        "papyrusApi": api_status,
        "mcm": "optional SkyUI menu included; runtime/menu unqualified" if args.mcm_dir else "omitted: optional SkyUI menu not included",
        "dllSha256": digest(dll_data),
        "payloadSha256": {name: digest(data) for name, data in sorted(payload.items())},
        "sourceSha256": source_hashes(),
    }
    manifest_data = (json.dumps(manifest, indent=2, ensure_ascii=False) + "\n").encode("utf-8")
    output.parent.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(output, "w", compression=zipfile.ZIP_DEFLATED) as archive:
        for name, data in sorted(payload.items()):
            info = zipfile.ZipInfo(name, date_time=(1980, 1, 1, 0, 0, 0))
            info.compress_type = zipfile.ZIP_DEFLATED
            info.external_attr = 0o100644 << 16
            archive.writestr(info, data)
    with zipfile.ZipFile(output) as archive:
        if archive.testzip() is not None or set(archive.namelist()) != set(payload):
            raise ValueError("Generated package failed its integrity check")
        for name, data in payload.items():
            if digest(archive.read(name)) != digest(data):
                raise ValueError(f"Generated package differs from its input: {name}")
    output.with_suffix(".manifest.json").write_bytes(manifest_data)
    print(f"Created {output}")
    print(f"SHA256 {digest(output.read_bytes())}")
    print(f"Papyrus API: {api_status}")
    print("Game qualification is pending. Packaging does not execute visual tests or install files.")
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except (ValueError, OSError, zipfile.BadZipFile) as error:
        print(f"Packaging failed: {error}", file=sys.stderr)
        raise SystemExit(1)
