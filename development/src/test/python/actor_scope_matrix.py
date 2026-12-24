"""Prepare and compare all eight actor-scope configurations on fresh Skyrim saves."""

import argparse
from copy import deepcopy
from itertools import product
import json
from pathlib import Path
import re
import shutil

from compare_live_meal import number, require
from live_modes.projection_oracle import REGIONS
from stock_pacing import pin, read


ROLES = ("player", "companion", "npc")
SWITCHES = ("player", "companions", "otherNPCs")
FORM = re.compile(r"0x[0-9A-F]{8}")
STARTUP = re.compile(r"Deferred simulation ready: 0 saved actors; "
                     r"player=(true|false), companions=(true|false), (otherNPCs|allNPCs)=(true|false)$")


def static_form(value):
    return isinstance(value, str) and FORM.fullmatch(value) and 0 < int(value, 16) < 0xFF000000


def validate_fixture(fixture):
    require(static_form(fixture.get("cell")) and isinstance(fixture.get("actors"), dict) and
            set(fixture["actors"]) == set(ROLES), "Expected a pinned common cell and three actor roles")
    actors = fixture["actors"]
    require(all(isinstance(actor, dict) and set(actor) == {"reference", "base"} and
                all(static_form(value) for value in actor.values()) for actor in actors.values()) and
            actors["player"]["reference"] == "0x00000014" and
            len({actor["reference"] for actor in actors.values()}) == len(ROLES),
            "Expected the player and two distinct persistent actor references with exact bases")


def configurations(stock):
    require(stock.get("enabled") is True and stock.get("nutrition", {}).get("mode") == "off",
            "Cold scope tests require enabled fitness-only settings")
    for switches in product((False, True), repeat=len(SWITCHES)):
        name = "scope-" + "".join(str(int(value)) for value in switches)
        overlay = deepcopy(stock)
        overlay["actors"] = dict(zip(SWITCHES, switches))
        yield name, overlay, dict(zip(ROLES, switches))


def check_engine(raw, role, expected, cell):
    refs = raw.get("refs")
    require(type(raw.get("count")) is int and raw["count"] == 1 and isinstance(refs, list) and len(refs) == 1,
            f"{role}: expected one exact native actor reference")
    observed = refs[0]
    require(observed.get("formId") == expected["reference"] and observed.get("formType") == "ACHR" and
            observed.get("base", {}).get("formId") == expected["base"] and observed.get("cell", {}).get("formId") == cell,
            f"{role}: actor identity, base or common cell changed")
    actor = observed.get("actor", {})
    require(actor.get("loaded3D") is True and actor.get("alive") is True,
            f"{role}: no independently observed living and loaded actor")
    if role != "player":
        require(actor.get("playerTeammate") is (role == "companion"), f"{role}: native teammate role differs")


def check_lp(observed, role, identity, selected):
    require(observed.get("contract") == "living_physique.actor_readback" and
            type(observed.get("schemaVersion")) is int and observed["schemaVersion"] == 1 and
            observed.get("actorFormId") == identity["reference"],
            f"{role}: missing or mismatched exact LP actor observation")
    require(all(observed.get(key) is True for key in ("available", "ready")) and
            observed.get("worldPaused") is False and observed.get("inventoryOpen") is False and
            type(observed.get("nutritionMode")) is int and observed["nutritionMode"] == 0 and
            type(observed.get("session")) is int and observed["session"] >= 0,
            f"{role}: LP is unavailable, paused, or running different settings")
    require(observed.get("admissionActive") is selected and observed.get("hasState") is selected,
            f"{role}: actual cold-start admission or state differs from selected scope")
    if selected:
        state = observed.get("cached", {})
        require(state.get("baseFormId") == identity["base"] and
                type(state.get("incarnation")) is int and state["incarnation"] > 0 and
                isinstance(state.get("conditions"), list) and len(state["conditions"]) == len(REGIONS) and
                all(number(value, -1, 1) for value in state["conditions"]),
                f"{role}: selected actor has no valid numerical incarnation")
    else:
        require("cached" not in observed, f"{role}: unselected cold-start actor unexpectedly has cached state")
    return observed["session"]


def check_startup(line, switches, expected):
    legacy = "otherNPCs" not in switches
    third_key = "allNPCs" if legacy else "otherNPCs"
    raw_flags = tuple(switches.get(key) for key in ("player", "companions", third_key))
    require(all(type(flag) is bool for flag in raw_flags), "Scope settings need three boolean switches")
    player, companions, others = raw_flags
    effective = (player, companions or (legacy and others), others)
    require(expected == dict(zip(ROLES, effective)), "Expected selection differs from the installed actor settings")

    startup = STARTUP.search(line) if isinstance(line, str) else None
    require(startup is not None,
            "Startup should report an empty saved actor set and the exact installed scope")
    log_player, log_companions, log_key, log_others = startup.groups()
    # Old logs reported the raw inclusive switches. The current Runtime reports
    # the effective independent switches, including after reading legacy JSON.
    startup_flags = raw_flags if log_key == "allNPCs" else effective
    observed = tuple(value == "true" for value in (log_player, log_companions, log_others))
    require((log_key == "otherNPCs" or legacy) and observed == startup_flags,
            "Startup should report an empty saved actor set and the exact installed scope")


def compare_case(capture, fixture, overlay, checksum, expected):
    validate_fixture(fixture)
    require(capture.get("settingsSha256") == checksum, "Capture is not bound to the exact case settings")
    check_startup(capture.get("startupLine"), overlay["actors"], expected)
    actors = capture.get("actors", {})
    require(isinstance(actors, dict) and set(actors) == set(ROLES), "Capture is missing an independently observed role")
    sessions = set()
    selected = {}
    for role in ROLES:
        identity = fixture["actors"][role]
        parts = actors[role]
        for boundary in ("before", "after"):
            check_engine(parts[boundary], role, identity, fixture["cell"])
        payload = parts["readback"]
        sessions.add(check_lp(payload, role, identity, expected[role]))
        selected[role] = payload["admissionActive"]
    require(len(sessions) == 1, "All actor observations must belong to the same LP session")
    return selected


def write(path, value):
    path.write_text(json.dumps(value, indent=2, allow_nan=False) + "\n", encoding="utf-8")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("resources", "fixture", "output"):
        parser.add_argument(f"--{name}", type=Path, required=True)
    parser.add_argument("--captures", type=Path, help="Directory with one raw scope-XYZ.json per combination")
    args = parser.parse_args()
    fixture = read(args.fixture)
    validate_fixture(fixture)
    stock_path = args.resources / "settings.json"
    profiles = sorted((args.resources / "profiles").glob("*.json"))
    require(bool(profiles), "Expected exact shipped profile files")
    cases = list(configurations(read(stock_path)))
    args.output.mkdir(parents=True, exist_ok=True)
    for profile in profiles:
        output = args.output / "profiles" / profile.name
        output.parent.mkdir(exist_ok=True)
        shutil.copyfile(profile, output)
    result = {"fixture": pin(args.fixture), "stock": pin(stock_path), "profiles": [pin(path) for path in profiles],
              "scope": "Fresh actor selection. Requires independently pinned real saves and raw live observations.",
              "cases": {}}
    for name, overlay, expected in cases:
        path = args.output / name / "settings.json"
        path.parent.mkdir(exist_ok=True)
        write(path, overlay)
        identity = pin(path)
        result["cases"][name] = {"settings": identity, "switches": overlay["actors"], "expected": expected}
        if args.captures:
            source = args.captures / f"{name}.json"
            result["cases"][name].update(
                capture=pin(source), observed=compare_case(read(source), fixture, overlay, identity["sha256"], expected))
    write(args.output / "scope-matrix.json", result)


if __name__ == "__main__":
    main()
