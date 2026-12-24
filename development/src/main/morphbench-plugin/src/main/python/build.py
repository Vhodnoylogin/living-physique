"""Compile the current checkout's Living Physique C++ source and package its workbench.

No native mod, Morphbench, game or MO2 installation is changed. The native-owned
resolver acquires frozen projection source; other dependencies are external.
Refreshing the source lock is explicit.
"""
from __future__ import annotations

import argparse
import hashlib
from html.parser import HTMLParser
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import zipfile

ROOT = Path(__file__).resolve().parents[3]
PRODUCT = ROOT.parents[2]
LOCK = ROOT / "src/main/resources/native-source.json"
SHARED_FILES = (
    "src/main/dependencies/projection.sha256",
    "src/main/dependencies/projection.cmake.sha256",
    "src/main/dependencies/projection-source.json",
    "src/main/python/projection.py",
    "src/main/cpp/Core.cpp",
    "src/main/cpp/Config.cpp",
    "src/main/cpp/Workbench.cpp",
    "src/main/cpp/include/living_physique/Core.hpp",
    "src/main/cpp/include/living_physique/Config.hpp",
    "src/main/cpp/include/living_physique/Activity.hpp",
    "src/main/cpp/include/living_physique/Workbench.hpp",
    "src/main/resources/settings.json",
    "src/main/resources/profiles/himbo.json",
    "src/main/resources/profiles/cbbe.json",
    "src/main/resources/profiles/3ba.json",
    "src/main/resources/profiles/bhunp.json",
    "src/main/resources/profiles/unp.json",
    "src/main/resources/licenses/nlohmann-json-LICENSE.MIT.txt",
)
ALLOWED = {".html", ".css", ".js", ".json", ".svg", ".png", ".jpg", ".jpeg"}


class AssetReferences(HTMLParser):
    def __init__(self) -> None:
        super().__init__()
        self.paths: list[str] = []

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        values = dict(attrs)
        if tag == "script" and values.get("src"):
            self.paths.append(values["src"])
        if tag == "link" and values.get("rel") == "stylesheet" and values.get("href"):
            self.paths.append(values["href"])


def sha(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def write_json(path: Path, value: object) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(value, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")


def resolve(value: str) -> Path:
    path = Path(value).expanduser()
    return (ROOT / path).resolve() if not path.is_absolute() else path.resolve()


def output_path(value: str) -> Path:
    path = resolve(value)
    targets = (ROOT / "target", PRODUCT.parent / "target")
    if path == PRODUCT or PRODUCT.is_relative_to(path) or (
            path.is_relative_to(PRODUCT.parent) and not any(t in path.parents for t in targets)):
        raise ValueError("Use a target subdirectory or a separate external output directory")
    if path.parent == Path(path.anchor):
        raise ValueError("Use a dedicated output parent")
    if any(part.casefold() in {"data", "mods", "overwrite", "downloads"} for part in path.parts):
        raise ValueError("Build output cannot be a game or MO2 content directory")
    return path


def git_revision(source: Path) -> str | None:
    result = subprocess.run(["git", "rev-parse", "HEAD"], cwd=source,
                            text=True, capture_output=True)
    return result.stdout.strip() if result.returncode == 0 else None


def json_identity(json_include: Path) -> dict[str, str]:
    headers = sorted((json_include / "nlohmann").rglob("*.hpp"))
    if not headers or not (json_include / "nlohmann/json.hpp").is_file():
        raise ValueError("Missing nlohmann/json include tree")
    return {path.relative_to(json_include).as_posix(): sha(path) for path in headers}


def source_identity(source: Path, json_include: Path, projection_dir: Path) -> dict:
    files = {}
    for relative in SHARED_FILES:
        path = source / relative
        if not path.is_file():
            raise ValueError(f"Missing shared source input: {path}")
        files[relative] = sha(path)
    projection = sha(projection_dir / "Projection.h")
    if projection != (source / "src/main/dependencies/projection.sha256").read_text(encoding="ascii").strip():
        raise ValueError("CLAW Projection.h differs from the Living Physique native dependency pin")
    projection_cmake = sha(projection_dir / "CMakeLists.txt")
    if projection_cmake != (source / "src/main/dependencies/projection.cmake.sha256").read_text(encoding="ascii").strip():
        raise ValueError("Projection CMake target differs from the native dependency pin")
    return {"schema": 2, "repository": "living-physique", "projectionSha256": projection,
            "projectionCmakeSha256": projection_cmake,
            "revision": git_revision(source), "files": files,
            "jsonHeaders": json_identity(json_include)}


def verify_source(source: Path, json_include: Path, projection_dir: Path, pin: bool) -> dict:
    actual = source_identity(source, json_include, projection_dir)
    if pin:
        write_json(LOCK, actual)
    if not LOCK.is_file():
        raise ValueError("No shared-source lock exists; review inputs and run --pin-source once")
    expected = json.loads(LOCK.read_text(encoding="utf-8"))
    if expected.get("schema") != 2 or expected.get("repository") != "living-physique":
        raise ValueError("Invalid shared-source lock")
    if any(expected.get(key) != actual[key] for key in ("files", "projectionSha256", "projectionCmakeSha256")):
        raise ValueError("Shared Living Physique inputs differ from native-source.json; review before --pin-source")
    if expected.get("jsonHeaders") != actual["jsonHeaders"]:
        raise ValueError("nlohmann/json headers differ from native-source.json; review before --pin-source")
    # The content hashes remain authoritative when unrelated native files advance.
    return expected


def runtime_notices(local: dict, source: Path) -> dict:
    result = {
        "notice": "Living Physique development workbench. No licence grant for the authored product has been selected. Third-party notices below apply to their respective components.",
        "components": [{"name": "nlohmann/json", "license": "MIT",
                        "text": (source / "src/main/resources/licenses/nlohmann-json-LICENSE.MIT.txt").read_text(encoding="utf-8")}],
    }
    notices = local.get("runtimeNotices", {})
    if not isinstance(notices, dict) or len(notices) < 2:
        raise ValueError("Set runtimeNotices in build.local.json to the actual external Emscripten/LLVM runtime licence files")
    for name, value in notices.items():
        path = resolve(value)
        if not path.is_file():
            raise ValueError(f"Missing compiler-runtime notice: {path}")
        result["components"].append({"name": name, "sha256": sha(path),
                                      "text": path.read_text(encoding="utf-8")})
    return result


def native_root(*values: str | None) -> Path:
    # Legacy configurations may name this checkout, never a second source tree.
    if any(value is not None and resolve(value) not in (PRODUCT, PRODUCT.parent) for value in values):
        raise ValueError("Use the Living Physique checkout containing this editor")
    return PRODUCT


def build(args: argparse.Namespace) -> dict:
    local_file = resolve(args.config) if args.config else ROOT / "build.local.json"
    if args.config and not local_file.is_file():
        raise ValueError("Missing explicit build configuration")
    local = json.loads(local_file.read_text(encoding="utf-8")) if local_file.is_file() else {}
    source = native_root(args.native_source, local.get("nativeSource"))
    emxx_value = args.emscripten or local.get("emscripten") or shutil.which("em++")
    json_value = args.json_include or local.get("jsonInclude")
    if not emxx_value or not json_value:
        raise ValueError("Provide emscripten and jsonInclude through arguments or build configuration")
    emxx, json_include = map(resolve, (emxx_value, json_value))
    if not emxx.is_file() or not (json_include / "nlohmann/json.hpp").is_file():
        raise ValueError("Emscripten compiler or nlohmann/json include tree is missing")
    output = output_path(args.output_dir)
    # Verify the native resolver and its complete source contract before running it.
    # A deliberate --pin-source is the reviewed opt-in to new native build inputs.
    if not args.pin_source:
        expected = json.loads(LOCK.read_text(encoding="utf-8"))
        if not isinstance(expected, dict) or expected.get("schema") != 2 or expected.get("repository") != "living-physique":
            raise ValueError("Invalid shared-source lock")
        for relative in SHARED_FILES:
            if expected.get("files", {}).get(relative) != sha(source / relative):
                raise ValueError(f"Shared source differs from native-source.json: {relative}; review before --pin-source")
    command = [sys.executable, "-I", str(source / "src/main/python/projection.py"),
               "--cache-dir", str(output.parent / "dependencies/projection")]
    projection_value = args.projection_dir or local.get("projectionDir")
    if projection_value:
        command += ["--source-dir", str(resolve(projection_value))]
    if args.offline:
        command.append("--offline")
    projection_dir = Path(subprocess.check_output(command, cwd=ROOT, text=True).strip())
    locked = verify_source(source, json_include, projection_dir, args.pin_source)
    if args.pin_only:
        return {"sourceLock": str(LOCK), "source": locked}
    notices = runtime_notices(local, source)
    output.mkdir(parents=True, exist_ok=True)
    web = ROOT / "src/main/web"
    manifest = json.loads((web / "addon.json").read_text(encoding="utf-8"))
    if manifest["apiVersion"] != 1 or manifest["entry"] != "index.html":
        raise ValueError("Unexpected plugin manifest API/entry")
    web_paths = sorted(path for path in web.rglob("*") if path.is_file())
    if not web_paths or any(path.suffix.lower() not in ALLOWED for path in web_paths):
        raise ValueError("Plugin source contains an unsupported asset extension")
    web_names = {path.relative_to(web).as_posix() for path in web_paths}
    web_identity = {path.relative_to(web).as_posix(): sha(path) for path in web_paths}
    generated = {"kernel.js", "catalog.js", "source.json", "notices.json"}
    if web_names & generated:
        raise ValueError("Authored assets collide with generated asset names")
    references = AssetReferences()
    references.feed((web / manifest["entry"]).read_text(encoding="utf-8"))
    for name in references.paths:
        if name != "/web/addon-sdk.js" and name not in web_names | generated:
            raise ValueError(f"Entry page references an absent or nonlocal runtime asset: {name}")
    # Remove only stale build-owned runtime files, never recursively delete a path.
    previous_report = output.parent / "build-report.json"
    if previous_report.is_file():
        previous = json.loads(previous_report.read_text(encoding="utf-8"))
        if previous.get("outputDirectory") == str(output):
            for name in previous.get("files", {}):
                candidate = (output / name).resolve()
                if candidate.is_relative_to(output) and candidate.is_file() and name not in web_names | generated:
                    candidate.unlink()
    for path in web_paths:
        destination = output / path.relative_to(web)
        destination.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(path, destination)
    kernel = output / "kernel.js"
    compiler = [sys.executable, str(emxx)] if emxx.suffix.lower() == ".py" else [str(emxx)]
    # Assertions can embed __FILE__ from each of these trees in the module.
    path_maps = (f"-ffile-prefix-map={root}={label}" for root, label in (
        (source, "living-physique"), (json_include, "json-include"), (projection_dir, "projection"),
    ))
    command = [*compiler, "-std=c++23", "-O2", "-fexceptions", "-ffp-contract=off", "-fno-fast-math",
               *path_maps,
               "-I", str(source / "src/main/cpp/include"), "-I", str(json_include), "-I", str(projection_dir),
               str(source / "src/main/cpp/Core.cpp"), str(source / "src/main/cpp/Config.cpp"),
               str(source / "src/main/cpp/Workbench.cpp"),
               "-sSINGLE_FILE=1", "-sMODULARIZE=1", "-sEXPORT_NAME=LivingPhysiqueModule",
               "-sENVIRONMENT=web,node", "-sDYNAMIC_EXECUTION=0", "-sFILESYSTEM=0",
               "-sWASM_ASYNC_COMPILATION=0", "-sALLOW_MEMORY_GROWTH=1",
               "-sINITIAL_MEMORY=16777216", "-sMAXIMUM_MEMORY=67108864", "-sSTACK_SIZE=1048576",
               "-sDISABLE_EXCEPTION_CATCHING=0",
               '-sEXPORTED_FUNCTIONS=["_lp_request","_lp_response_size","_malloc","_free"]',
               '-sEXPORTED_RUNTIME_METHODS=["UTF8ToString","HEAPU8"]', "--no-entry", "-o", str(kernel)]
    compiler_version = subprocess.check_output([*compiler, "--version"], text=True).splitlines()[0]
    print("Compiling shared Living Physique C++ into embedded WebAssembly...", flush=True)
    subprocess.run(command, cwd=ROOT, check=True)
    after_source = source_identity(source, json_include, projection_dir)
    if any(after_source[key] != locked[key] for key in ("files", "jsonHeaders", "projectionSha256", "projectionCmakeSha256")):
        raise ValueError("Shared inputs changed during compilation; package was not produced")
    after_web = {path.relative_to(web).as_posix(): sha(path)
                 for path in sorted(web.rglob("*")) if path.is_file()}
    if after_web != web_identity:
        raise ValueError("Workbench UI assets changed during compilation; package was not produced")
    catalog = {"settings": json.loads((source / "src/main/resources/settings.json").read_text(encoding="utf-8")),
               "profiles": [json.loads((source / f"src/main/resources/profiles/{name}.json").read_text(encoding="utf-8"))
                            for name in ("himbo", "cbbe", "3ba", "bhunp", "unp")], "source": locked}
    (output / "catalog.js").write_text("globalThis.LivingPhysiqueCatalog=" + json.dumps(catalog, ensure_ascii=True, separators=(",", ":")) + ";\n", encoding="utf-8")
    write_json(output / "source.json", locked)
    write_json(output / "notices.json", notices)
    expected_names = web_names | generated
    actual_paths = sorted(path for path in output.rglob("*") if path.is_file())
    if {path.relative_to(output).as_posix() for path in actual_paths} != expected_names:
        raise ValueError("Output contains unexpected files; use a fresh output directory")
    if len(actual_paths) > 256 or sum(path.stat().st_size for path in actual_paths) > 16 * 1024 * 1024:
        raise ValueError("Plugin exceeds default Morphbench package limits")
    if any(path.stat().st_size > 4 * 1024 * 1024 for path in actual_paths):
        raise ValueError("Plugin asset exceeds Morphbench's default 4 MiB per-file limit")
    archive = output.parent / f"LivingPhysique-Morphbench-{manifest['version']}.zip"
    with zipfile.ZipFile(archive, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=9) as zipped:
        for path in actual_paths:
            relative = path.relative_to(output).as_posix()
            info = zipfile.ZipInfo(relative, date_time=(2026, 1, 1, 0, 0, 0))
            info.compress_type = zipfile.ZIP_DEFLATED
            info.external_attr = 0o100644 << 16
            zipped.writestr(info, path.read_bytes())
    files = {path.relative_to(output).as_posix(): {"sha256": sha(path), "bytes": path.stat().st_size} for path in actual_paths}
    with zipfile.ZipFile(archive) as zipped:
        if zipped.testzip() is not None or set(zipped.namelist()) != expected_names:
            raise ValueError("Final ZIP verification failed")
        for name, expected in files.items():
            data = zipped.read(name)
            if hashlib.sha256(data).hexdigest() != expected["sha256"]:
                raise ValueError(f"Final ZIP differs from runtime inputs: {name}")
            info = zipped.getinfo(name)
            if info.file_size > max(1, info.compress_size) * 200:
                raise ValueError(f"ZIP compression ratio exceeds Morphbench default: {name}")
    report = {"schema": 1, "outputDirectory": str(output), "archive": str(archive),
              "archiveSha256": sha(archive), "archiveBytes": archive.stat().st_size,
              "checkoutRevision": git_revision(source),
              "source": locked, "compiler": {"path": str(emxx), "version": compiler_version, "command": command},
              "jsonHeaders": locked["jsonHeaders"], "webSources": web_identity, "files": files}
    write_json(previous_report, report)
    return report


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--config", help="Path to the local build configuration")
    parser.add_argument("--native-source", help="Optional check of the containing product path")
    parser.add_argument("--projection-dir", help="Explicit directory containing both pinned projection source files")
    parser.add_argument("--offline", action="store_true", help="Require verified projection cache or explicit source without downloads")
    parser.add_argument("--emscripten", "--emxx", help="External em++ compiler")
    parser.add_argument("--json-include", help="External include folder containing nlohmann/json.hpp")
    parser.add_argument("--output-dir", default="target/plugin")
    parser.add_argument("--pin-source", action="store_true", help="Explicitly refresh reviewed shared-source hashes")
    parser.add_argument("--pin-only", action="store_true", help="Validate or refresh source identity without compiling")
    args = parser.parse_args()
    try:
        report = build(args)
        print(json.dumps({key: report[key] for key in ("archive", "archiveSha256", "archiveBytes") if key in report}, indent=2))
        return 0
    except (ValueError, KeyError, OSError, subprocess.SubprocessError) as error:
        print(f"Build failed: {error}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
