"""Build the SE Living Physique readback sidecar using the reviewed SDK build inputs."""

import argparse
import hashlib
import json
import os
from pathlib import Path
import subprocess


RECIPE = Path(__file__).resolve().parent
ABI = RECIPE.parents[2] / "src/main/cpp/include/living_physique/Readback.hpp"
REFERENCE_SHA = "e08baf0c11c8cb0bed19cee3341faab90855b2f13093251430062502ce1e43b2"
NAME = "LivingPhysiqueReadbackSE"
AUTOTEST_COMMIT = "d42893201188725f2dcabcf42e02bf8509f3b937"
AUTOTEST_FILES = {
    "LICENSE": "e70bae47c4d71bf48803926d0af424a22401356d2f1ebb1502e1fcbd90a91e17",
    "native/observation/OwnedSnapshotProvider.h": "c833ba82e8a3023f7796aa27659b1819edb0c2c6162b2209cd265f83e869778b",
    "native/observation/SKSETaskThread.h": "a40aefbd68ada50dce389c155fa53114ba42e8c4122fe3791aaa872b2834f360",
    "native/observation/SEGameWindow.h": "7b7e662c1f88ba97369681b4493265d84e7d32c86c225a792108f9620d8bdf19",
    "native/observation/SEDirectPump.h": "e663bad4e6c5b84f58a52e1de73a2e0c721b97aebf20800718a7e2b23253197c",
    "native/observation/SEDirectPumpImage.h": "562e141da589b2460d1f8e58102e9f916c99b9e332dca6b03199fdc2c327efd2",
    "native/observation/SEPumpPermit.h": "131795a2ee18adda20ceeb1a3ca35ac211ba0f7845ae34c4dc682d696b420ea4",
}


def sha(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def autotest_sources(checkout):
    sources = {}
    for path, digest in AUTOTEST_FILES.items():
        data = subprocess.check_output(["git", "show", f"{AUTOTEST_COMMIT}:{path}"], cwd=checkout)
        if hashlib.sha256(data).hexdigest() != digest:
            raise ValueError(f"Changed Skyrim Autotest source {path}")
        sources[path] = data
    return sources


def build(reference, kits, out, autotest_checkout, module_paths):
    if sha(reference) != REFERENCE_SHA:
        raise ValueError("Expected the exact reviewed SE locomotion compiler reference")
    proof = json.loads(reference.read_text(encoding="utf-8-sig"))
    by_file = {Path(record["path"]).name: record for record in proof["files"]}
    external = {}
    for name in ("DevBenchAPI.h", "DevBenchAPI.cpp", "commonlibsse-ng.lib"):
        pinned = by_file[name]
        path = Path(pinned["path"])
        if sha(path) != pinned["sha256"]:
            raise ValueError(f"Changed build input {path}")
        external[name] = path
    sdk_source = external["DevBenchAPI.cpp"]
    common = external["commonlibsse-ng.lib"]
    commands = {step["name"]: step["argv"] for step in proof["steps"]}
    compiler, *compile_options = commands["sdk-compile"][:-2]
    msvc = Path(proof["msvc"])
    sdk = proof["sdk"]
    env = os.environ.copy()
    for key in ("CL", "_CL_", "LINK", "_LINK_"):
        env.pop(key, None)
    env["INCLUDE"] = os.pathsep.join(str(path) for path in (
        msvc / "include",
        *(kits / "Include" / sdk / part for part in ("ucrt", "shared", "um", "winrt", "cppwinrt")),
    ))
    env["LIB"] = os.pathsep.join(str(path) for path in (
        msvc / "lib/x64", *(kits / "Lib" / sdk / part / "x64" for part in ("ucrt", "um")),
    ))
    env["TEMP"] = env["TMP"] = str(out)
    source = RECIPE / "Standalone.cpp"
    template = RECIPE / "autotest-extension.json"
    local = (source, RECIPE / "ReadbackSnapshot.hpp", ABI, template, Path(__file__).resolve())
    inputs = {str(path): sha(path) for path in (*local, *external.values(), reference, *module_paths.values())}
    manifest = json.loads(template.read_text(encoding="utf-8"))
    export = manifest["exports"]["actor-snapshot"]
    descriptor = json.dumps({"description": "Read the LP cache and verified official Survival globals.",
                             "readOnly": True, "inputSchema": export["inputSchema"]}, separators=(",", ":"))
    pinned_sources = autotest_sources(autotest_checkout)
    out.mkdir(parents=True, exist_ok=False)
    includes = out / "typed-readback-headers"
    includes.mkdir()
    for path, data in pinned_sources.items():
        if path == "LICENSE":
            (out / "LICENSE.skyrim-autotest.txt").write_bytes(data)
        else:
            (includes / Path(path).name).write_bytes(data)
    descriptor_path = out / "autotest-descriptor.json"
    descriptor_path.write_bytes(descriptor.encode("utf-8"))
    (includes / "TypedReadbackDescriptor.h").write_text(
        "#pragma once\n"
        f"inline constexpr auto lpTypedReadbackKind = {json.dumps(export['provider'])};\n"
        f"inline constexpr auto lpTypedReadbackVersion = {json.dumps(export['providerVersion'])};\n"
        f'inline constexpr auto lpTypedReadbackDescriptor = R"LP_DESCRIPTOR({descriptor})LP_DESCRIPTOR";\n',
        encoding="utf-8", newline="\n",
    )
    steps = []

    def run(name, argv):
        result = subprocess.run(argv, cwd=out, env=env, stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
        (out / f"{name}.log").write_bytes(result.stdout)
        steps.append({"name": name, "argv": argv, "exitCode": result.returncode})
        result.check_returncode()
        return result.stdout

    dll = out / f"{NAME}.dll"
    sdk_object = out / "DevBenchAPI.obj"
    lp_object = out / f"{NAME}.obj"
    opts = [arg for arg in compile_options if not arg.startswith("/Fd")]
    opts.append(f"/Fd{out / 'compile.pdb'}")
    run("sdk-compile", [compiler, *opts, f"/Fo{sdk_object}", str(sdk_source)])
    run("lp-compile", [compiler, *opts, f"/I{ABI.parent}", f"/I{includes}", f"/Fo{lp_object}", str(source)])

    link = commands["AutotestSELocomotionObserver-link"]
    common_index = link.index(str(common))
    run("link", [
        *link[:common_index - 3], f"/OUT:{dll}", str(lp_object), str(sdk_object), *link[common_index:],
    ])
    dumpbin = commands["AutotestSELocomotionObserver-exports"][0]
    report = run("pe-inspection", [dumpbin, "/HEADERS", "/EXPORTS", "/DEPENDENTS", str(dll)])
    if not all(symbol in report for symbol in (b"SKSEPlugin_Load", b"SKSEPlugin_Version", b"SKSEPlugin_Query")):
        raise ValueError("Readback sidecar is missing expected SKSE exports")
    lowered = report.lower()
    if any(name in lowered for name in (b"    devbench.dll", b"    livingphysique.dll")):
        raise ValueError("Readback sidecar must bind both providers at runtime")
    if any(sha(Path(path)) != digest for path, digest in inputs.items()):
        raise ValueError("Build input changed during compilation")
    if any((includes / Path(path).name).read_bytes() != data
           for path, data in pinned_sources.items() if path != "LICENSE"):
        raise ValueError("Staged Skyrim Autotest header changed during compilation")
    artifact_sha = sha(dll)
    result = {
        "subject": NAME,
        "runtimeVersion": "1.7.104.0",
        "gameLaunched": False,
        "inputs": inputs,
        "pins": proof["pins"],
        "autotestSources": {"commit": AUTOTEST_COMMIT, "sha256": AUTOTEST_FILES},
        "autotestDescriptor": {"name": descriptor_path.name, "sha256": sha(descriptor_path)},
        "steps": steps,
        "artifact": {"name": dll.name, "sha256": artifact_sha},
    }
    if module_paths:
        export["providerModule"]["sha256"] = artifact_sha
        export["requiredModules"] = [{"basename": name, "sha256": inputs[str(path)]}
                                     for name, path in module_paths.items()]
        manifest_path = out / "autotest-extension.json"
        manifest_path.write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")
        result["extensionManifest"] = {"name": manifest_path.name, "sha256": sha(manifest_path)}
    (out / "build-proof.json").write_text(json.dumps(result, indent=2) + "\n", encoding="utf-8")
    print(f"{dll.name} {artifact_sha}")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--reference", type=Path, required=True)
    parser.add_argument("--kits", type=Path, required=True)
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--autotest-checkout", type=Path, required=True)
    parser.add_argument("--living-physique-dll", type=Path)
    parser.add_argument("--devbench-dll", type=Path)
    args = parser.parse_args()
    if (args.living_physique_dll is None) != (args.devbench_dll is None):
        parser.error("Provide both DLL paths to produce the Autotest extension manifest")
    modules = {name: path.resolve(strict=True) for name, path in (
        ("livingphysique.dll", args.living_physique_dll), ("devbench.dll", args.devbench_dll)) if path}
    build(args.reference.resolve(strict=True), args.kits.resolve(strict=True), args.out.resolve(),
          args.autotest_checkout.resolve(strict=True), modules)
