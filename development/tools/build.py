"""Configure, build and check Living Physique without installing or running Skyrim."""
from __future__ import annotations

import argparse
import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys


ROOT = Path(__file__).resolve().parents[2]


def local_path(value: str) -> Path:
    path = Path(value).expanduser()
    return (ROOT / path).resolve() if not path.is_absolute() else path.resolve()


def output_path(value: str) -> Path:
    path = local_path(value)
    if path == ROOT or (path.is_relative_to(ROOT) and not path.is_relative_to(ROOT / "target")):
        raise ValueError("Generated output must be under target/ or outside the repository")
    if any(part.casefold() in {"data", "mods", "overwrite", "downloads"} for part in path.parts):
        raise ValueError("Generated output cannot be a game, mod, overwrite or downloads directory")
    return path


def run(arguments: list[str], *, cwd: Path = ROOT) -> None:
    subprocess.run(arguments, cwd=cwd, check=True)


def clean_pex(data: bytes, script: str) -> bytes:
    """Remove builder identity and timestamps from our Skyrim PEX 3.2 output."""
    if len(data) < 16 or data[:8] != bytes.fromhex("fa57c0de 0302 0001"):
        raise ValueError("Expected a Skyrim PEX 3.2 script")
    offset = 16

    def consume(n: int) -> bytes:
        nonlocal offset
        if offset + n > len(data):
            raise ValueError("Truncated PEX metadata")
        part = data[offset:offset + n]
        offset += n
        return part

    def size() -> int:
        return int.from_bytes(consume(2), "big")

    def string() -> bytes:
        return consume(size())

    source = string()
    if source != (script + ".psc").encode("ascii"):
        raise ValueError("PEX source name differs from the compiled script")
    string()  # Compiler account
    string()  # Build machine
    table = offset
    for _ in range(size()):
        string()
    debug = consume(1)
    if debug not in (b"\0", b"\1"):
        raise ValueError("Invalid PEX debug marker")
    # These strings precede the index-based string table. Leave its contents,
    # every debug line record and the complete script body byte-for-byte intact.
    prefix = data[:8] + bytes(8) + data[16:18 + len(source)] + bytes(4)
    if debug == b"\1":
        edited = offset
        consume(8)
        return prefix + data[table:edited] + bytes(8) + data[offset:]
    return prefix + data[table:]


def build_papyrus(settings: dict, *, mcm: bool = False, destination: Path | None = None) -> None:
    if not settings.get("papyrusCompiler") or not settings.get("papyrusFlags"):
        raise ValueError("Set papyrusCompiler and papyrusFlags in ignored build.local.json")
    compiler = local_path(settings["papyrusCompiler"])
    flags = local_path(settings["papyrusFlags"])
    source = ROOT / "development/src/main/papyrus"
    # Actor-typed API signatures resolve against external game script sources.
    # Never vendor or emit these imported Bethesda/SKSE scripts into the package.
    external_imports = settings.get("papyrusImports", [str(flags.parent)])
    if not isinstance(external_imports, list) or any(not isinstance(value, str) or not value for value in external_imports):
        raise ValueError("papyrusImports must be an array of script-source directory paths")
    imports = [source, *(local_path(value) for value in external_imports)]
    if mcm:
        if not settings.get("skyuiHeaders"):
            raise ValueError("Set skyuiHeaders to the external pinned SkyUI public interfaces for MCM")
        sdk = local_path(settings["skyuiHeaders"])
        pins = json.loads((ROOT / "development/src/main/dependencies/skyui-mcm-sdk.json").read_text(encoding="utf-8"))
        for name, expected in pins["sha256"].items():
            path = sdk / name
            if not path.is_file() or hashlib.sha256(path.read_bytes()).hexdigest() != expected:
                raise ValueError(f"SkyUI public interface differs from its pin: {name}")
        imports.append(sdk)
    if any(not path.is_dir() for path in imports):
        raise ValueError("Every papyrusImports path must be an existing script-source directory")
    scripts = ["LivingPhysique"] + (["LivingPhysiqueMCM"] if mcm else [])
    for path in (compiler, flags, *(source / (name + ".psc") for name in scripts)):
        if not path.is_file():
            raise ValueError(f"Required Papyrus input is missing: {path}")
    destination = destination or output_path("target/papyrus")
    destination.mkdir(parents=True, exist_ok=True)
    for name in scripts:
        compiled = destination / (name + ".pex")
        previous_write = compiled.stat().st_mtime_ns if compiled.exists() else None
        run([str(compiler), name + ".psc", f"-f={flags}",
             f"-i={';'.join(str(path) for path in imports)}", f"-o={destination}"], cwd=source)
        if not compiled.is_file() or compiled.stat().st_mtime_ns == previous_write:
            raise ValueError(f"Papyrus compiler did not refresh {compiled}")
        compiled.write_bytes(clean_pex(compiled.read_bytes(), name))
    print(f"Compiled authored Papyrus into {destination}; no game files were installed.")


def build_mcm(settings: dict, build_dir: Path) -> None:
    destination = build_dir / "mcm"
    build_papyrus(settings, mcm=True, destination=destination / "Scripts")
    compiler = settings.get("spriggit") or shutil.which("spriggit")
    if not compiler:
        raise ValueError("Set spriggit in build.local.json or add Spriggit CLI to PATH")
    environment = os.environ.copy()
    temporary = destination / "tool-temp"
    temporary.mkdir(parents=True, exist_ok=True)
    environment.update(TEMP=str(temporary), TMP=str(temporary))
    subprocess.run([str(local_path(compiler)), "deserialize", "--InputPath",
                    str(ROOT / "development/src/main/resources/plugins/LivingPhysiqueMCM"),
                    "--OutputPath", str(destination / "LivingPhysiqueMCM.esp")],
                   cwd=ROOT, env=environment, check=True)
    print(f"Built optional ordinary MCM ESP/PEX in {destination}; nothing installed or released.")


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("command", choices=("configure", "build", "test", "papyrus", "mcm", "package", "all"), nargs="?", default="all")
    parser.add_argument("--build-dir", default="target/native")
    parser.add_argument("--config", default="Release", choices=("Release", "RelWithDebInfo", "MinSizeRel", "Debug"))
    parser.add_argument("--generator", help="CMake generator; otherwise use build.local.json or CMake's default")
    parser.add_argument("--projection-dir", help="Explicit directory containing both pinned projection source files")
    parser.add_argument("--offline", action="store_true", help="Require cached or explicit projection source without network access")
    parser.add_argument("--jobs", type=int, default=min(os.cpu_count() or 2, 8))
    parser.add_argument("--core-only", action="store_true", help="Build and test without Skyrim/CommonLib/RaceMenu")
    parser.add_argument("--source-sdk", action="store_true", help="Build the pinned SDK source even if commonlibLibrary is configured")
    parser.add_argument("--reproducible", action="store_true", help="Configure a reproducible MSVC Release build")
    args = parser.parse_args()
    if args.jobs < 1:
        parser.error("--jobs must be positive")
    if args.reproducible and (args.config != "Release" or args.command not in {"configure", "all"}):
        parser.error("--reproducible applies to configure or all in Release")
    build_dir = output_path(args.build_dir)
    if args.command == "package":
        if args.core_only:
            raise ValueError("Packaging requires the built SKSE plugin")
        run([sys.executable, str(ROOT / "development/tools/package.py"),
             "--build-dir", str(build_dir), "--config", args.config])
        return 0
    config_file = ROOT / "build.local.json"
    settings = json.loads(config_file.read_text(encoding="utf-8")) if config_file.is_file() else {}
    if not isinstance(settings, dict):
        raise ValueError("build.local.json must contain a JSON object")
    if args.command == "papyrus":
        build_papyrus(settings)
        return 0
    if args.command == "mcm":
        build_mcm(settings, build_dir)
        return 0
    cmake_value = settings.get("cmake") or shutil.which("cmake")
    if not cmake_value:
        raise ValueError("Set cmake in ignored build.local.json or add CMake to PATH")
    cmake = str(local_path(cmake_value))
    generator = args.generator or settings.get("generator")
    if args.command == "build" and args.offline:
        # A build can trigger CMake regeneration; persist offline policy before that happens.
        run([cmake, "-S", str(ROOT), "-B", str(build_dir), "-DLP_DEPENDENCIES_OFFLINE=ON"])
    if args.command in {"configure", "all"}:
        command = [cmake, "-S", str(ROOT), "-B", str(build_dir),
                   f"-DCMAKE_BUILD_TYPE={args.config}", "-DLP_BUILD_TESTS=ON",
                   f"-DLP_REPRODUCIBLE_RELEASE={'ON' if args.reproducible else 'OFF'}",
                   f"-DLP_BUILD_PLUGIN={'OFF' if args.core_only else 'ON'}"]
        if generator:
            command += ["-G", generator]
        if os.name == "nt" and (not generator or generator.startswith("Visual Studio")):
            command += ["-A", "x64"]
        if settings.get("prefix"):
            command += [f"-DCMAKE_PREFIX_PATH={local_path(settings['prefix'])}"]
        projection = args.projection_dir or settings.get("projectionDir")
        command += [f"-DLP_PROJECTION_DIR={local_path(projection) if projection else ''}",
                    f"-DLP_DEPENDENCIES_OFFLINE={'ON' if args.offline else 'OFF'}"]
        if not args.core_only:
            for key, variable in (("commonlib", "LP_COMMONLIB_DIR"), ("skeeHeader", "LP_SKEE_HEADER")):
                if not settings.get(key):
                    raise ValueError(f"Set {key} in ignored build.local.json")
                command += [f"-D{variable}={local_path(settings[key])}"]
            library = "" if args.source_sdk else settings.get("commonlibLibrary", "")
            command += [f"-DLP_COMMONLIB_LIBRARY={local_path(library) if library else ''}"]
            if library and args.config == "Debug":
                raise ValueError("Use --source-sdk for a Debug build")
            if settings.get("commonlibLibrarySha256"):
                command += [f"-DLP_COMMONLIB_LIBRARY_SHA256={settings['commonlibLibrarySha256']}"]
        run(command)
    if args.command in {"build", "all"}:
        run([cmake, "--build", str(build_dir), "--config", args.config, "--parallel", str(args.jobs)])
    if args.command in {"test", "all"}:
        ctest = Path(cmake).with_name("ctest.exe" if os.name == "nt" else "ctest")
        run([str(ctest), "--test-dir", str(build_dir), "-C", args.config,
             "--output-on-failure", "--no-tests=error"])
    if args.command == "all" and not args.core_only and settings.get("papyrusCompiler"):
        build_papyrus(settings)
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except (ValueError, OSError, subprocess.CalledProcessError) as error:
        print(f"Build failed: {error}", file=sys.stderr)
        raise SystemExit(1)
