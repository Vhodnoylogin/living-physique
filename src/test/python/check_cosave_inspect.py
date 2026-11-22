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
    broken_actor = actors[:-1] + bytes([actors[-1] ^ 1])
    cases = {
        "truncated": valid[:-1],
        "trailing": valid + b"x",
        "wrong-owner": cosave(plugin(b"OTHR", actors, inbox)),
        "duplicate-owner": cosave(plugin(b"LPYH", actors, inbox), plugin(b"LPYH", actors, inbox)),
        "duplicate-record": cosave(plugin(b"LPYH", actors, inbox, inbox)),
        "missing-inbox": cosave(plugin(b"LPYH", actors)),
        "mismatched-inbox": cosave(plugin(b"LPYH", actors, record(b"LPIN", 2, wire(b"LPIN", 3, b"[]")))),
        "checksum": cosave(plugin(b"LPYH", broken_actor, inbox)),
        "invalid-marker": cosave(plugin(b"LPYH", actors, inbox, record(b"LPRR", 1))),
        "nonfinite-clock": cosave(plugin(b"LPYH", actors, inbox, record(b"LPCK", 1, struct.pack("<d", float("inf"))))),
    }
    with tempfile.TemporaryDirectory() as directory:
        path = Path(directory) / "synthetic.skse"
        path.write_bytes(valid)
        result = subprocess.run([inspector, str(path)], capture_output=True, check=True, timeout=10)
        decoded = json.loads(result.stdout)
        if decoded["actorFormat"] != "LPDF" or decoded["inboxVersion"] != 3 or decoded["actors"] or decoded["pendingReceipts"]:
            raise RuntimeError(f"Valid envelope did not decode: {decoded}")
        for label, data in cases.items():
            path.write_bytes(data)
            result = subprocess.run([inspector, str(path)], capture_output=True, timeout=10)
            if result.returncode != 1 or result.stdout or path.read_bytes() != data:
                raise RuntimeError(f"{label}: accepted, emitted an ambiguous result or modified the co-save")
    print(f"One valid and {len(cases)} invalid SKSE envelopes checked")


if __name__ == "__main__":
    main()
