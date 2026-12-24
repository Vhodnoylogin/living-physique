"""Stage the LP test reader in an external, exact DevBench 1.36 build checkout."""

import argparse
from hashlib import sha256
import json
from pathlib import Path
import subprocess


ROOT = Path(__file__).resolve().parents[3]
RECIPE = Path(__file__).resolve().parent
DEVBENCH = "cb0c0a9898f656e6df9697570026e7ef2705c44f"
COMMONLIB = "abe9ca7b7318dbc04bccfcd59fc3fb670244c2d7"


def git(path, *args):
    return subprocess.check_output(["git", "-C", str(path), *args], text=True).strip()


def stage(source, tools_pin, apply):
    source = source.resolve()
    if source.is_relative_to(ROOT) or Path(git(source, "rev-parse", "--show-toplevel")).resolve() != source:
        raise ValueError("Provide an external DevBench build checkout root")
    if git(source, "rev-parse", "HEAD") != DEVBENCH or git(source / "lib/commonlibsse-ng", "rev-parse", "HEAD") != COMMONLIB:
        raise ValueError("Expected the exact DevBench 1.36 source and CommonLib commit")
    tools = source / "src/Tools.cpp"
    original = tools.read_bytes()
    if sha256(original).hexdigest() != tools_pin:
        raise ValueError("Tools.cpp differs from the reviewed baseline or already staged generic probe")

    lines = original.replace(b"\r\n", b"\n")
    for anchor, extra in ((b'#include "Tools.h"\n', b'#include "LivingPhysiqueReadback.h"\n'),
                          (b"\t\tRegisterInputTool(a_registry, a_events);\n",
                           b"\t\tLivingPhysiqueReadback::Register();\n")):
        if lines.count(anchor) != 1:
            raise ValueError("Expected a unique DevBench registration anchor")
        lines = lines.replace(anchor, anchor + extra, 1)
    if b"\r\n" in original:
        lines = lines.replace(b"\n", b"\r\n")

    payload = {source / "src" / path.name: path.read_bytes() for path in
               (RECIPE / "LivingPhysiqueReadback.h", RECIPE / "LivingPhysiqueReadback.cpp",
                RECIPE / "ReadbackSnapshot.hpp",
                ROOT / "src/main/cpp/include/living_physique/Readback.hpp")}
    temporary = tools.with_name("Tools.cpp.lp-readback.tmp")
    if any(path.exists() for path in (*payload, temporary)):
        raise ValueError("Already staged or colliding source files in external checkout")
    if apply:
        for path, contents in payload.items():
            with path.open("xb") as stream:
                stream.write(contents)
        with temporary.open("xb") as stream:
            stream.write(lines)
        if tools.read_bytes() != original:
            raise ValueError("Tools.cpp changed during staging")
        temporary.replace(tools)
    return {"devBenchCommit": DEVBENCH, "commonLibCommit": COMMONLIB, "applied": apply,
            "toolsBeforeSha256": tools_pin,
            "stagedSha256": {str(path.relative_to(source)): sha256(data).hexdigest()
                             for path, data in {tools: lines, **payload}.items()}}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source", type=Path, required=True)
    parser.add_argument("--tools-sha256", required=True, help="Reviewed Tools.cpp identity before staging")
    parser.add_argument("--apply", action="store_true")
    args = parser.parse_args()
    print(json.dumps(stage(args.source, args.tools_sha256, args.apply), indent=2))
