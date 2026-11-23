"""Exercise the read-only inspector's SKSE envelope and record rejection."""

import json
from pathlib import Path
import struct
import subprocess
import sys
import tempfile


def wire(label, version, payload):
    packed = struct.pack("<4sII", label, version, len(payload)) + payload
    checksum = 2166136261
    for byte in packed:
        checksum = ((checksum ^ byte) * 16777619) & 0xFFFFFFFF
    return packed + struct.pack("<I", checksum)


def record(label, version, payload=b""):
    return struct.pack("<4sII", label, version, len(payload)) + payload


def plugin(label, *records):
    data = b"".join(records)
    return struct.pack("<4sII", label, len(records), len(data)) + data


def cosave(*plugins):
    return struct.pack("<4sIIII", b"SKSE", 1, 0, 0, len(plugins)) + b"".join(plugins)


def main():
    inspector = str(Path(sys.argv[1]).resolve())
    actors = record(b"LPAS", 1, wire(b"LPDF", 2, b'{"actors":[]}'))
    inbox = record(b"LPIN", 3, wire(b"LPIN", 3, b"[]"))
    valid = cosave(plugin(b"OTHR", record(b"LPAS", 5, b"opaque")), plugin(b"LPYH", actors, inbox))
    food = [1, 20, 0, 0x64B2E, False, False, False, "", 1, 10.125,
            [1, 7, 0x13746], [0, 0, 0], None, [2, 3, 14, 1, 8]]
    pending = wire(b"LPIN", 4, json.dumps([food]).encode())
    current_inbox = record(b"LPIN", 4, pending)
    current = cosave(plugin(b"LPYH", actors, current_inbox))
    explicit = record(b"LPNM", 1, b"\x02")
    broken_actor = actors[:-1] + bytes([actors[-1] ^ 1])
    cases = {
        "truncated": valid[:-1],
        "trailing": valid + b"x",
        "wrong-owner": cosave(plugin(b"OTHR", actors, inbox)),
        "duplicate-owner": cosave(plugin(b"LPYH", actors, inbox), plugin(b"LPYH", actors, inbox)),
        "duplicate-record": cosave(plugin(b"LPYH", actors, inbox, inbox)),
        "missing-inbox": cosave(plugin(b"LPYH", actors)),
        "mismatched-inbox": cosave(plugin(b"LPYH", actors, record(b"LPIN", 3, pending))),
        "zero-inbox-version": cosave(plugin(b"LPYH", actors, record(b"LPIN", 0, pending))),
        "unknown-inbox-version": cosave(plugin(b"LPYH", actors, record(b"LPIN", 5, wire(b"LPIN", 5, b"[]")))),
        "checksum": cosave(plugin(b"LPYH", broken_actor, inbox)),
        "invalid-marker": cosave(plugin(b"LPYH", actors, inbox, record(b"LPRR", 1))),
        "nonfinite-clock": cosave(plugin(b"LPYH", actors, inbox, record(b"LPCK", 1, struct.pack("<d", float("inf"))))),
        "orphan-nutrition-selection": cosave(plugin(b"LPYH", explicit)),
        "duplicate-nutrition-selection": cosave(plugin(b"LPYH", actors, current_inbox, explicit, explicit)),
        "unsupported-nutrition-selection-version": cosave(plugin(b"LPYH", actors, current_inbox, record(b"LPNM", 2, b"\x01"))),
        "empty-nutrition-selection": cosave(plugin(b"LPYH", actors, current_inbox, record(b"LPNM", 1))),
        "overlong-nutrition-selection": cosave(plugin(b"LPYH", actors, current_inbox, record(b"LPNM", 1, b"\x01\x00"))),
        "invalid-nutrition-selection": cosave(plugin(b"LPYH", actors, current_inbox, record(b"LPNM", 1, b"\x03"))),
        "invalid-nutrition-sentinel": cosave(plugin(b"LPYH", actors, current_inbox, record(b"LPNM", 1, b"\xfe"))),
    }
    valid_cases = [(valid, 3, 0, None), (current, 4, 1, None)]
    for value, selection in ((0, {"authority": "explicit", "mode": 0}), (1, {"authority": "explicit", "mode": 1}),
                             (2, {"authority": "explicit", "mode": 2}), (0xff, {"authority": "file"})):
        marker = record(b"LPNM", 1, bytes([value]))
        valid_cases.append((cosave(plugin(b"LPYH", actors, current_inbox, marker)), 4, 1, selection))
    with tempfile.TemporaryDirectory() as directory:
        path = Path(directory) / "synthetic.skse"
        for data, version, receipts, selection in valid_cases:
            path.write_bytes(data)
            result = subprocess.run([inspector, str(path)], capture_output=True, check=True, timeout=10)
            decoded = json.loads(result.stdout)
            if (decoded["actorFormat"] != "LPDF" or decoded["inboxVersion"] != version or
                    decoded["actors"] or decoded["pendingReceipts"] != receipts or
                    decoded["nutritionSelection"] != selection):
                raise RuntimeError(f"Valid envelope did not decode: {decoded}")
        for label, data in cases.items():
            path.write_bytes(data)
            result = subprocess.run([inspector, str(path)], capture_output=True, timeout=10)
            if result.returncode != 1 or result.stdout or path.read_bytes() != data:
                raise RuntimeError(f"{label}: accepted, emitted an ambiguous result or modified the co-save")
    print(f"{len(valid_cases)} valid and {len(cases)} invalid SKSE envelopes checked")


if __name__ == "__main__":
    main()
