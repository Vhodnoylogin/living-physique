"""Offline corruption tests for the independent fixture record reader.

Synthetic minimal records exercise refusal boundaries, not engine compatibility.
The real external build additionally reads Spriggit's emitted plugin twice.
"""
import importlib.util
import json
from pathlib import Path
import struct
import unittest

ROOT = Path(__file__).resolve().parent
spec = importlib.util.spec_from_file_location("lp_actor_fixture_builder", ROOT / "build.py")
builder = importlib.util.module_from_spec(spec)
spec.loader.exec_module(builder)
RECIPE = json.loads((ROOT / "recipe.json").read_text())


def vm_string(value):
    data = value.encode()
    return struct.pack("<H", len(data)) + data


def synthetic(*, wrong_reference=False, wrong_property=False, starts=True,
              duplicate_script=False, persistent=True, weight=100):
    b = builder
    header = b.sf(b"MAST", b.zs("Skyrim.esm"))
    rows = [b.rec(b"TES4", 0, header)]
    for actor in RECIPE["actors"]:
        npc = b.sf(b"EDID", b.zs("LPFixture" + actor["name"]))
        npc += b.sf(b"ACBS", b.u32(RECIPE["actorFlags"]) + bytes(20))
        npc += b.sf(b"RNAM", b.u32(0x13749)) + b.sf(b"NAM7", struct.pack("<f", weight))
        rows.append(b.rec(b"NPC_", b.own(actor["baseLocalId"]), npc))
        ref = b.sf(b"EDID", b.zs("LPFixture" + actor["name"] + "Ref"))
        ref += b.sf(b"NAME", b.u32(b.own("000801" if wrong_reference else actor["baseLocalId"])))
        ref += b.sf(b"DATA", struct.pack("<6f", *actor["position"], 0, 0, 0))
        rows.append(b.rec(b"ACHR", b.own(actor["referenceLocalId"]), ref, 0x400 if persistent else 0))
    rows.append(b.rec(b"CELL", 0x32AE7, b.sf(b"EDID", b.zs("QASmoke"))))
    vmad = struct.pack("<HHH", 5, 2, 2 if duplicate_script else 1)
    vmad += vm_string(RECIPE["script"]) + struct.pack("<BH", 0, 2)
    for actor in RECIPE["actors"]:
        vmad += vm_string(actor["name"]) + struct.pack("<BBHhI", 1, 1, 0, -1,
            b.own("000901" if wrong_property else actor["referenceLocalId"]))
    vmad += struct.pack("<BHHH", 2, 0, 0, 0)
    quest = b.sf(b"EDID", b.zs(RECIPE["questEditorId"]))
    quest += b.sf(b"DNAM", struct.pack("<HBBII", int(starts), 10, 255, 0, 0)) + b.sf(b"VMAD", vmad)
    rows.append(b.rec(b"QUST", b.own(RECIPE["questLocalId"]), quest))
    return b"".join(rows)


class ReadbackTests(unittest.TestCase):
    def test_minimal_finite_wiring(self):
        facts = builder.verify_plugin(synthetic(), RECIPE)
        self.assertEqual(facts["actorProperties"], {"Trained": "000900", "Control": "000901"})
        self.assertEqual(facts["recordCount"], 7)

    def test_wrong_base_vm_properties_flags_weight_and_count_refused(self):
        cases = ({"wrong_reference": True}, {"wrong_property": True}, {"starts": False},
                 {"duplicate_script": True}, {"persistent": False}, {"weight": 50})
        for change in cases:
            with self.subTest(change=change), self.assertRaises(ValueError):
                builder.verify_plugin(synthetic(**change), RECIPE)

    def test_truncated_records_and_fields_refused(self):
        valid = synthetic()
        for size in (0, 3, 23, len(valid) - 1):
            with self.subTest(size=size), self.assertRaises((ValueError, KeyError)):
                builder.verify_plugin(valid[:size], RECIPE)
        with self.assertRaises(ValueError):
            list(builder.fields(b"EDID" + struct.pack("<H", 65535) + b"x"))

    def test_duplicate_record_and_trailing_payload_refused(self):
        valid = synthetic()
        with self.assertRaises(ValueError):
            builder.verify_plugin(valid + builder.rec(b"NPC_", 0x1000800, b""), RECIPE)
        with self.assertRaises(ValueError):
            builder.verify_plugin(valid + b"x", RECIPE)


if __name__ == "__main__":
    unittest.main()
