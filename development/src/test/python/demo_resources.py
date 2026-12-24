"""Check the two review ZIPs against the inventories for the HIMBO demo."""
import argparse
from hashlib import sha256
import json
from pathlib import Path
from zipfile import ZipFile

SRC = Path(__file__).resolve().parents[2]
DEMO = SRC / "test/resources/morphbench-demo"
PROFILE = "SKSE/Plugins/LivingPhysique/profiles/himbo.json"
ASSETS = (b"Gamebryo File Format", b"NetImmerse File Format", b"TRIP", b"FRTRI",
          b"DDS ", b"BSA\x00", b"PK\x03\x04", b"Rar!", b"7z\xbc\xaf\x27\x1c")


def inspect_archive(path, allowed):
    """Check exact members, CRC and signatures. This is not a license scanner."""
    with ZipFile(path) as archive:
        names = archive.namelist()
        if sorted(names) != sorted(allowed) or len(set(names)) != len(names):
            raise ValueError(f"Contents differ from the reviewed inventory of {path}")
        files = {}
        for name in names:
            data = archive.read(name)
            if not data or data.startswith(ASSETS):
                raise ValueError(f"Empty or unexpected asset in {name}")
            files[name] = sha256(data).hexdigest()
    return files


def check_packages(game, editor):
    inventory = json.loads((DEMO / "members.json").read_bytes())
    payload = inspect_archive(game, inventory["game"])
    addon = inspect_archive(editor, inventory["editor"])
    with ZipFile(game) as archive:
        profile = json.loads(archive.read(PROFILE))
    if profile != json.loads((SRC / "main/resources/profiles/himbo.json").read_bytes()):
        raise ValueError("The game must ship the regular HIMBO profile")
    if profile == json.loads((DEMO / "himbo.json").read_bytes()):
        raise ValueError("The calibration sample must remain separate")
    return {"game": payload, "editor": addon}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("game", type=Path)
    parser.add_argument("editor", type=Path)
    args = parser.parse_args()
    print(json.dumps(check_packages(args.game, args.editor), indent=2))
