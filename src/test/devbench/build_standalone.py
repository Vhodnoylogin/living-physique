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


def sha(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def build(reference, kits, out):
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
    local = (source, RECIPE / "ReadbackSnapshot.hpp", ABI, Path(__file__).resolve())
    inputs = {str(path): sha(path) for path in (*local, *external.values(), reference)}
    out.mkdir(parents=True, exist_ok=False)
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
    run("lp-compile", [compiler, *opts, f"/I{ABI.parent}", f"/Fo{lp_object}", str(source)])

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
    result = {
        "subject": NAME,
        "runtimeVersion": "1.7.104.0",
        "gameLaunched": False,
        "inputs": inputs,
        "pins": proof["pins"],
        "steps": steps,
        "artifact": {"name": dll.name, "sha256": sha(dll)},
    }
    (out / "build-proof.json").write_text(json.dumps(result, indent=2) + "\n", encoding="utf-8")
    print(f"{dll.name} {result['artifact']['sha256']}")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--reference", type=Path, required=True)
    parser.add_argument("--kits", type=Path, required=True)
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()
    build(args.reference.resolve(strict=True), args.kits.resolve(strict=True), args.out.resolve())
