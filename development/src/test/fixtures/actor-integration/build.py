"""Build an original offline Actor API fixture; never install or launch Skyrim."""
from __future__ import annotations

import argparse
import hashlib
import json
import os
from pathlib import Path
import shutil
import struct
import subprocess
import sys
import zlib

ROOT = Path(__file__).resolve().parent
REPO = ROOT.parents[4]


def require(value, message):
    if not value:
        raise ValueError(message)


def digest(data):
    return hashlib.sha256(data).hexdigest()


def write_json(path, value):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(value, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")


def scan_records(blob):
    """Independent bounded record walker, also used after both tool roundtrips."""
    def walk(begin, end):
        cursor = begin
        while cursor < end:
            require(cursor + 24 <= end, "Truncated record header")
            kind = blob[cursor:cursor + 4]
            size, flags, form = struct.unpack_from("<III", blob, cursor + 4)
            stop = cursor + size if kind == b"GRUP" else cursor + 24 + size
            require(cursor < stop <= end, "Record exceeds container")
            if kind == b"GRUP":
                require(size >= 24, "Truncated group")
                yield from walk(cursor + 24, stop)
            else:
                payload = blob[cursor + 24:stop]
                if flags & 0x40000:
                    require(len(payload) >= 4, "Truncated compressed record")
                    size = struct.unpack_from("<I", payload)[0]
                    require(size <= 4 * 1024 * 1024, "Compressed record exceeds fixture bound")
                    payload = zlib.decompress(payload[4:])
                    require(len(payload) == size, "Compressed record size differs")
                yield kind, form, flags & ~0x40000, payload
            cursor = stop
    yield from walk(0, len(blob))


def fields(payload):
    cursor, large = 0, None
    while cursor < len(payload):
        require(cursor + 6 <= len(payload), "Truncated field header")
        name, size = payload[cursor:cursor + 4], struct.unpack_from("<H", payload, cursor + 4)[0]
        cursor += 6
        if name == b"XXXX":
            require(size == 4 and cursor + 4 <= len(payload) and large is None, "Invalid extended field")
            large = struct.unpack_from("<I", payload, cursor)[0]
            cursor += 4
            continue
        if large is not None:
            size, large = large, None
        require(cursor + size <= len(payload), "Field exceeds record")
        yield name, payload[cursor:cursor + size]
        cursor += size
    require(large is None, "Dangling extended field")


def one(rows, key):
    values = [value for name, value in rows if name == key]
    require(len(values) == 1, "Missing/duplicate field " + key.decode())
    return values[0]


def text(value):
    require(value.endswith(b"\0"), "Unterminated record string")
    return value[:-1].decode("utf-8")


def sf(name, data):
    require(len(data) <= 65535, "Authored fixture field too large")
    return name + struct.pack("<H", len(data)) + data


def zs(value):
    return value.encode("utf-8") + b"\0"


def u32(value):
    return struct.pack("<I", value)


def rec(kind, form, payload, flags=0):
    return struct.pack("<4sIIIIHH", kind, len(payload), flags, form, 0, 44, 0) + payload


def grp(label, kind, payload):
    return struct.pack("<4sI4siHHHH", b"GRUP", 24 + len(payload), label, kind, 0, 0, 0, 0) + payload


def own(local):
    return 0x01000000 | int(local, 16)


def build_seed(esm, recipe):
    wanted = {(value["type"].encode(), int(value["formId"], 16)): key
              for key, value in recipe["templates"].items()}
    templates = {}
    for kind, form, flags, payload in scan_records(esm):
        if (kind, form) in wanted:
            key = wanted[kind, form]
            require(key not in templates, "Duplicate source template")
            rows = list(fields(payload))
            require(text(one(rows, b"EDID")) == recipe["templates"][key]["editorId"], "Source template editor ID mismatch")
            templates[key] = flags, rows
    require(set(templates) == {"actor", "cell"}, "Source templates missing")
    npc_rows = templates["actor"][1]
    require(struct.unpack("<I", one(npc_rows, b"RNAM"))[0] == 0x13749, "Expected vanilla humanoid Wood Elf race")
    bases, references = [], []
    for actor in recipe["actors"]:
        updates = {b"EDID": zs("LPFixture" + actor["name"]),
                   b"FULL": zs("LP ACTOR API " + actor["name"].upper()),
                   b"NAM7": struct.pack("<f", recipe["actorWeight"])}
        output = []
        for name, data in npc_rows:
            if name.decode() in recipe["omitActorSubrecords"]:
                continue
            if name == b"ACBS":
                data = u32(recipe["actorFlags"]) + data[4:]
            elif name == b"AIDT":
                data = bytes(1) + data[1:]  # unaggressive; no AI packages survive
            output.append(sf(name, updates.get(name, data)))
        bases.append(rec(b"NPC_", own(actor["baseLocalId"]), b"".join(output)))
        ref = sf(b"EDID", zs("LPFixture" + actor["name"] + "Ref"))
        ref += sf(b"NAME", u32(own(actor["baseLocalId"])))
        ref += sf(b"DATA", struct.pack("<6f", *actor["position"], 0, 0, 0))
        references.append(rec(b"ACHR", own(actor["referenceLocalId"]), ref, 0x400))
    cell_id = int(recipe["templates"]["cell"]["formId"], 16)
    cell = rec(b"CELL", cell_id, b"".join(sf(k, v) for k, v in templates["cell"][1]), templates["cell"][0])
    children = grp(u32(cell_id), 6, grp(u32(cell_id), 8, b"".join(references)))
    # QASmoke's vanilla interior block/subblock are retained explicitly.
    cells = grp(u32(1), 2, grp(u32(9), 3, cell + children))
    header = sf(b"HEDR", struct.pack("<fII", 1.7, 5, 0xA00))
    header += sf(b"CNAM", zs("Living Physique test fixture"))
    header += sf(b"SNAM", zs("Offline-built actor API witnesses. Nonrelease; disposable game only."))
    for master in recipe["masters"]:
        header += sf(b"MAST", zs(master)) + sf(b"DATA", bytes(8))
    return rec(b"TES4", 0, header) + grp(b"NPC_", 0, b"".join(bases)) + grp(b"CELL", 0, cells)


def quest_source(recipe):
    plugin = recipe["plugin"]
    return {"FormKey": recipe["questLocalId"] + ":" + plugin,
            "EditorID": recipe["questEditorId"], "FormVersion": 44,
            "VirtualMachineAdapter": {"Scripts": [{"Name": recipe["script"], "Properties": [
                {"MutagenObjectType": "ScriptObjectProperty", "Name": actor["name"],
                 "Object": actor["referenceLocalId"] + ":" + plugin} for actor in recipe["actors"]]}],
                "FileName": "", "Aliases": []},
            "Name": {"TargetLanguage": "English", "Value": "LP actor API qualification"},
            "Flags": ["StartGameEnabled"], "Priority": 10, "NextAliasID": 0, "Aliases": []}


class Cursor:
    def __init__(self, data): self.data, self.at = data, 0

    def read(self, fmt):
        size = struct.calcsize(fmt)
        require(self.at + size <= len(self.data), "Truncated VMAD")
        result = struct.unpack_from(fmt, self.data, self.at)
        self.at += size
        return result[0] if len(result) == 1 else result

    def string(self):
        size = self.read("<H")
        require(self.at + size <= len(self.data), "Truncated VMAD string")
        result = self.data[self.at:self.at + size].decode("utf-8")
        self.at += size
        return result


def verify_plugin(blob, recipe):
    records = list(scan_records(blob))
    require(len(records) == 7, "Expected header, two NPCs, cell, two references and quest only")
    mapping = {}
    for kind, form, flags, payload in records:
        require((kind, form) not in mapping, "Duplicate record identity")
        mapping[kind, form] = flags, list(fields(payload))
    header = mapping[b"TES4", 0][1]
    require([text(v) for k, v in header if k == b"MAST"] == recipe["masters"], "Unexpected masters")
    actors = {}
    for actor in recipe["actors"]:
        base, reference = own(actor["baseLocalId"]), own(actor["referenceLocalId"])
        _, npc = mapping[b"NPC_", base]
        flags, ref = mapping[b"ACHR", reference]
        require(flags & 0x400, "Actor reference is not persistent")
        require(text(one(npc, b"EDID")) == "LPFixture" + actor["name"], "Wrong own NPC")
        require(text(one(ref, b"EDID")) == "LPFixture" + actor["name"] + "Ref", "Wrong own reference")
        require(struct.unpack("<I", one(ref, b"NAME"))[0] == base, "Reference points at wrong NPC")
        require(struct.unpack_from("<I", one(npc, b"ACBS"))[0] == recipe["actorFlags"], "NPC flags changed")
        require(struct.unpack("<I", one(npc, b"RNAM"))[0] == 0x13749, "NPC humanoid race changed")
        require(struct.unpack("<f", one(npc, b"NAM7"))[0] == recipe["actorWeight"], "NPC weight changed")
        require(not any(k.decode() in recipe["omitActorSubrecords"] for k, _ in npc), "Unexpected NPC inventory/package/script/template")
        transform = struct.unpack("<6f", one(ref, b"DATA"))
        require(list(transform) == actor["position"] + [0, 0, 0], "Reference transform changed")
        actors[actor["name"]] = {"referenceLocalId": actor["referenceLocalId"], "baseLocalId": actor["baseLocalId"],
                                  "persistent": True, "sex": "male", "weight": recipe["actorWeight"], "race": "00013749:Skyrim.esm"}
    cell = mapping[b"CELL", int(recipe["templates"]["cell"]["formId"], 16)][1]
    require(text(one(cell, b"EDID")) == "QASmoke", "Fixture cell changed")
    quest = mapping[b"QUST", own(recipe["questLocalId"])][1]
    require(text(one(quest, b"EDID")) == recipe["questEditorId"], "Quest editor ID changed")
    qflags = struct.unpack_from("<H", one(quest, b"DNAM"))[0]
    require(qflags == 1, "Quest must only be StartGameEnabled")
    require(not any(k in {b"ALST", b"ALFR", b"CTDA"} for k, _ in quest), "Unexpected aliases/quest conditions")
    cursor = Cursor(one(quest, b"VMAD"))
    require(cursor.read("<HHH") == (5, 2, 1), "VMAD version/format/script count changed")
    require(cursor.string() == recipe["script"] and cursor.read("<B") == 0, "Wrong quest script")
    require(cursor.read("<H") == 2, "Wrong actor property count")
    properties = {}
    for _ in range(2):
        name = cursor.string()
        require(name not in properties and cursor.read("<BB") == (1, 1), "Wrong/duplicate actor object property")
        unused, alias, form = cursor.read("<HhI")
        require(unused == 0 and alias == -1, "Actor property must be an ordinary reference, not alias")
        properties[name] = form
    require(properties == {a["name"]: own(a["referenceLocalId"]) for a in recipe["actors"]}, "VMAD actor wiring changed")
    require(cursor.read("<BH") == (2, 0) and cursor.string() == "" and cursor.read("<H") == 0,
            "Unexpected quest fragment/alias payload")
    require(cursor.at == len(cursor.data), "Trailing VMAD data")
    return {"plugin": recipe["plugin"], "masters": recipe["masters"], "recordCount": len(records),
            "cell": "QASmoke", "questLocalId": recipe["questLocalId"], "startGameEnabled": True,
            "script": recipe["script"], "vmadObjectFormat": 2, "actorProperties": {k: f"{v & 0xFFFFFF:06X}" for k, v in properties.items()},
            "actors": actors, "fullIdentityPolicy": "Resolve current full IDs from actual installed load order; these local IDs are not live identities."}


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("out", "esm", "compiler", "spriggit", "flags", "api"):
        parser.add_argument("--" + name, type=Path, required=True)
    parser.add_argument("--import-path", action="append", type=Path, required=True)
    parser.add_argument("--translation-cache", type=Path)
    args = parser.parse_args(argv)
    out = args.out.absolute()
    for parent in (out, *out.parents):
        if parent.exists(): require(not parent.is_symlink() and not parent.is_junction(), "Output ancestry contains link/junction")
    out = out.resolve()
    allowed = [REPO / "target", REPO.parents[1] / "Builds"]
    require(any(out.is_relative_to(path) for path in allowed) and not out.exists(), "Use a NEW Builds or ignored target output")
    for name in ("esm", "compiler", "spriggit", "flags", "api"):
        setattr(args, name, getattr(args, name).resolve(strict=True))
    imports = [p.resolve(strict=True) for p in args.import_path]
    require(all(p.is_dir() for p in imports), "Import paths must be directories")
    sources = [ROOT / "build.py", ROOT / "recipe.json", ROOT / "LPActorIntegrationQuest.psc", ROOT / "README.md", args.api, args.flags]
    for folder in imports: sources.extend(sorted(folder.rglob("*.psc")))
    captured = {p: p.read_bytes() for p in sources}
    recipe = json.loads(captured[ROOT / "recipe.json"])
    require(recipe["schemaVersion"] == 1 and recipe["masters"] == ["Skyrim.esm"] and len(recipe["actors"]) == 2, "Unexpected fixture recipe")
    require("SubmitActivityFor(Actor subject" in captured[args.api].decode("utf-8-sig"), "Matching Actor API declaration required")
    out.mkdir(parents=True)
    report = {"status": "incomplete", "installed": False, "gameStarted": False, "gameQualified": False, "commands": [],
              "inputs": {str(p): {"sha256": digest(v), "bytes": len(v)} for p, v in captured.items()}}
    try:
        temporary = out / "temporary"
        temporary.mkdir()
        env = dict(os.environ, TEMP=str(temporary), TMP=str(temporary), DOTNET_CLI_TELEMETRY_OPTOUT="1")
        if args.translation_cache:
            cache = args.translation_cache.resolve(strict=True)
            require(cache.name == "0.41.0" and cache.parent.name == "Spriggit.Yaml.Skyrim", "Expected explicit Spriggit0.41 translation cache")
            require((cache / "Spriggit.Yaml.Skyrim.exe").is_file(), "Translation executable missing")
            shutil.copytree(cache, temporary / "Spriggit/Translations/Spriggit.Yaml.Skyrim/0.41.0")
            report["translationInputs"] = {str(p): digest(p.read_bytes()) for p in sorted(cache.rglob("*")) if p.is_file()}
        for path in (args.compiler, args.spriggit, args.esm):
            report["inputs"][str(path)] = {"sha256": digest(path.read_bytes()), "bytes": path.stat().st_size}

        def run(command, name):
            item = {"argv": list(map(str, command)), "returnCode": None}
            report["commands"].append(item)
            result = subprocess.run(item["argv"], cwd=ROOT, env=env, capture_output=True, timeout=55)
            (out / (name + ".stdout.log")).write_bytes(result.stdout)
            (out / (name + ".stderr.log")).write_bytes(result.stderr)
            item["returnCode"] = result.returncode
            require(result.returncode == 0, name + " failed; inspect command logs")

        seed = out / "seed" / recipe["plugin"]
        seed.parent.mkdir()
        seed.write_bytes(build_seed(args.esm.read_bytes(), recipe))
        source = out / "generated-source"
        run([args.spriggit, "serialize", "--InputPath", seed, "--OutputPath", source,
             "--GameRelease", "SkyrimSE", "--PackageName", "Spriggit.Yaml", "--PackageVersion", "0.41.0"], "seed-serialize")
        write_json(source / "Quests" / (recipe["questEditorId"] + " - " + recipe["questLocalId"] + "_" + recipe["plugin"] + ".yaml"), quest_source(recipe))
        closure = out / "compiler-imports"
        closure.mkdir()
        for path, data in captured.items():
            if path.suffix.lower() != ".psc" or path == args.api: continue
            target = closure / path.name
            require(not target.exists() or target.read_bytes() == data, "Conflicting import " + path.name)
            target.write_bytes(data)
        (closure / "LivingPhysique.psc").write_bytes(captured[args.api])
        package = out / "package"
        scripts = package / "Scripts"
        scripts.mkdir(parents=True)
        run([args.compiler, "--game", "skyrim", "--async-read", "0", "--async-write", "0",
             "--flags", args.flags, "--import", closure, "--output", scripts,
             closure / (recipe["script"] + ".psc")], "papyrus-compile")
        pex = scripts / (recipe["script"] + ".pex")
        require(pex.is_file() and pex.read_bytes()[:4] in (b"\xfaW\xc0\xde", b"\xde\xc0W\xfa"), "Expected compiled Skyrim PEX")
        plugin = package / recipe["plugin"]
        run([args.spriggit, "deserialize", "--InputPath", source, "--OutputPath", plugin], "plugin-build")
        facts = verify_plugin(plugin.read_bytes(), recipe)
        write_json(out / "plugin-readback.json", facts)
        roundtrip_source = out / "roundtrip-source"
        run([args.spriggit, "serialize", "--InputPath", plugin, "--OutputPath", roundtrip_source,
             "--GameRelease", "SkyrimSE", "--PackageName", "Spriggit.Yaml", "--PackageVersion", "0.41.0"], "roundtrip-serialize")
        rebuilt = out / "roundtrip" / recipe["plugin"]
        rebuilt.parent.mkdir()
        run([args.spriggit, "deserialize", "--InputPath", roundtrip_source, "--OutputPath", rebuilt], "roundtrip-rebuild")
        require(verify_plugin(rebuilt.read_bytes(), recipe) == facts, "Roundtrip changed verified fixture wiring")
        require(all(p.read_bytes() == data for p, data in captured.items()), "Fixture/compiler source changed during build")
        report.update(status="built-offline-runtime-unqualified", binaryWiringVerified=True, spriggitRoundtripVerified=True,
                      identities=facts, outputs=[{"path": str(p.relative_to(package)).replace("\\", "/"), "sha256": digest(p.read_bytes()), "bytes": p.stat().st_size}
                      for p in sorted(package.rglob("*")) if p.is_file()])
        print(json.dumps({"status": report["status"], "package": str(package), "identities": facts}))
        return 0
    except (ValueError, OSError, KeyError, subprocess.SubprocessError, zlib.error) as error:
        report.update(status="failed-offline-not-ready", error=str(error))
        print(str(error), file=sys.stderr)
        return 1
    finally:
        write_json(out / "build-report.json", report)


if __name__ == "__main__":
    raise SystemExit(main())
