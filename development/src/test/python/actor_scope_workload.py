"""Stage a matched actor workload and verify LP-owned morph storage by scope."""

import argparse
from pathlib import Path
import re

from actor_scope_matrix import (ROLES, check_lp, compare_case, configurations, validate_fixture, write)
from compare_live_meal import number, require
from compare_save_checkpoint import digest
from live_modes.projection_oracle import REGIONS
from stock_pacing import exchange, read
from swim_morph_storage import storage_request


ACTIVITY = "smithing"
UNITS = 100.0
PROBES = {"himbo": ("ArmsFore", "LegsThigh"), "cbbe": ("MuscleArms", "Thighs"),
          "3ba": ("MuscleArms", "Thighs"), "bhunp": ("Biceps", "ThighThicker")}
TOLERANCE = 1e-6


def submission(identity):
    return {"action": "call", "script": "LivingPhysique", "function": "SubmitActivityFor",
            "args": [{"form": identity["reference"]}, ACTIVITY, UNITS], "timeoutMs": 8000}


def expect_paths(values):
    return [{"path": path, "equals": value} for path, value in values.items()]


def near(path, value):
    return [{"path": path, "min": value - TOLERANCE}, {"path": path, "max": value + TOLERANCE}]


def prepare_expectations(native, config, fixture):
    validate_fixture(fixture)
    sexes = fixture.get("sexes", {})
    require(isinstance(sexes, dict) and set(sexes) == set(ROLES) and all(sex in ("male", "female") for sex in sexes.values()),
            "Identify each fixture actor's engine sex")
    expected = {}
    for sex in sorted(set(sexes.values())):
        profile = config["settings"][f"{sex}Profile"]
        require(profile in PROBES, f"Scope workload needs a supported stock body profile for {sex}")
        prefix = {"schema": 1, "config": config, "profile": profile, "day": 0}
        neutral, = exchange(native, [{**prefix, "op": "initial"}])
        trained, = exchange(native, [{**prefix, "op": "activity", "activity": ACTIVITY, "units": UNITS,
                                      "state": neutral["state"]}])
        response, unchanged = PROBES[profile]
        require(neutral["morphs"][response] == neutral["morphs"][unchanged] == trained["morphs"][unchanged] == 0 and
                trained["morphs"][response] > config["settings"]["morphEpsilon"] + TOLERANCE,
                f"{profile}: chosen workload must cross the normal write threshold and isolate an unchanged morph")
        expected[sex] = {"profile": profile, "response": response, "unchanged": unchanged,
                         "trained": trained["morphs"][response],
                         "conditions": [trained["regions"][name]["condition"] for name in REGIONS]}
    return {role: {**expected[sex], "sex": sex} for role, sex in sexes.items()}


def build_steps(fixture, expected, selected, *, reader_kind="living_physique_actor"):
    steps = []
    for phase in ("before", "after"):
        if phase == "after":
            for role in ROLES:
                steps.append({"name": f"{role}-one-workload", "tool": "papyrus", "args": submission(fixture["actors"][role]),
                              "assert": expect_paths({"called": True, "returnedType": "bool", "returned": selected[role]})})
        for role in ROLES:
            actor, oracle = fixture["actors"][role], expected[role]
            prefix = f"{role}-{phase}"
            engine = {"count": 1, "refs.0.formId": actor["reference"], "refs.0.base.formId": actor["base"],
                      "refs.0.cell.formId": fixture["cell"], "refs.0.actor.alive": True, "refs.0.actor.loaded3D": True}
            if role != "player":
                engine["refs.0.actor.playerTeammate"] = role == "companion"
            steps.append({"name": f"{prefix}-engine", "tool": "inspect", "args": {"kind": "refs", "formId": actor["reference"]},
                          "assert": expect_paths(engine)})
            cache = {"available": True, "ready": True, "actorFormId": actor["reference"], "hasState": selected[role],
                     "admissionActive": selected[role], "nutritionMode": 0, "pendingReceipts": 0,
                     "worldPaused": False, "inventoryOpen": False}
            rules = expect_paths(cache)
            if selected[role]:
                rules += expect_paths({"cached.baseFormId": actor["base"], "cached.pendingCommands": 0})
                conditions = oracle["conditions"] if phase == "after" else [0.] * len(REGIONS)
                for index, value in enumerate(conditions):
                    rules += near(f"cached.conditions.{index}", value)
            steps.append({"name": f"{prefix}-lp", "tool": "inspect", "args": {"kind": reader_kind,
                          "actorFormId": actor["reference"], "readSurvivalGlobals": False},
                          "assert": rules, "poll": True, "timeout": 45})
            for probe in ("response", "unchanged"):
                value = oracle["trained"] if phase == "after" and selected[role] and probe == "response" else 0.
                steps.append({"name": f"{prefix}-{probe}", "tool": "platform", "args": storage_request(oracle[probe], actor),
                              "assert": expect_paths({"actor.reference": actor["reference"], "actor.base": actor["base"],
                                      "actor.loaded3D": True, "actor.sex": oracle["sex"]}) + near("morph.value", value),
                              "poll": True, "timeout": 45})
    return steps


def receipt_scenario(fixture, name, expected, selected):
    validate_fixture(fixture)
    cell, pair = fixture.get("cellEditorId"), fixture.get("fixture")
    require(isinstance(cell, str) and re.fullmatch(r"[A-Za-z0-9_]+", cell) and cell != "VRPlayroom01",
            "Receipt scenario requires the saved fixture's SE cell EditorID")
    require(isinstance(pair, dict) and set(pair) == {"saveStem", "essSha256", "skseSha256"} and
            isinstance(pair["saveStem"], str) and re.fullmatch(r"[A-Za-z0-9_-]+", pair["saveStem"]) and
            all(isinstance(pair[key], str) and re.fullmatch(r"[0-9a-f]{64}", pair[key])
                for key in ("essSha256", "skseSha256")), "Receipt scenario requires a pinned ESS/SKSE pair")
    return {"schemaVersion": 1, "name": "LP cold actor workload " + name, "cell": cell, "fixture": pair,
            "steps": build_steps(fixture, expected, selected, reader_kind="living_physique_actor_v1")}


def tool_result(row, step):
    require(isinstance(row, dict) and row.get("kind") == "tool" and
            row.get("tool") == step["tool"] and row.get("args") == step["args"] and isinstance(row.get("result"), dict),
            f"Missing exact original tool request and result for {step['name']}")
    return row["result"]


def compare_observations(capture, fixture, overlay, overlay_sha, expected, selected, steps):
    rows = capture.get("rows", [])
    require(isinstance(rows, list) and len(rows) == len(steps), "One successful tool row is needed per declared step, in order")
    observed = {step["name"]: tool_result(row, step) for row, step in zip(rows, steps, strict=True)}
    timestamps = [row.get("at") for row in rows]
    require(all(number(at, 0, 2**63) for at in timestamps) and timestamps == sorted(timestamps),
            "Original tool rows must retain their ordered attempt timestamps")
    cold = {**capture, "actors": {role: {"before": observed[f"{role}-before-engine"],
         "after": observed[f"{role}-after-engine"], "readback": observed[f"{role}-before-lp"]} for role in ROLES}}
    compare_case(cold, fixture, overlay, overlay_sha, selected)
    results = {}
    for role in ROLES:
        identity, oracle = fixture["actors"][role], expected[role]
        before, after = (observed[f"{role}-{phase}-lp"] for phase in ("before", "after"))
        result = observed[f"{role}-one-workload"]
        require(result.get("called") is True and result.get("returnedType") == "bool" and result.get("returned") is selected[role],
                f"{role}: one workload submission must have the expected disposition")
        require(check_lp(after, role, identity, selected[role]) == before["session"] and
                before.get("pendingReceipts") == after.get("pendingReceipts") == 0,
                f"{role}: workload crossed an LP session or unresolved receipt boundary")
        if selected[role]:
            a, b = before["cached"], after["cached"]
            require(a["incarnation"] == b["incarnation"] and a.get("pendingCommands") == b.get("pendingCommands") == 0 and
                    type(a.get("revision")) is int and type(b.get("revision")) is int and b["revision"] > a["revision"] and
                    number(a.get("day"), 0, 2**63 - 1024) and number(b.get("day"), a["day"], 2**63 - 1024) and
                    all(abs(value) <= TOLERANCE for value in a["conditions"]) and
                    all(abs(actual - value) <= TOLERANCE for actual, value in zip(b["conditions"], oracle["conditions"], strict=True)),
                    f"{role}: fresh and trained snapshots differ from the same native workload")
        storage = {}
        storage_actors = []
        incarnations = []
        for phase in ("before", "after"):
            for probe in ("response", "unchanged"):
                record = observed[f"{role}-{phase}-{probe}"]
                actor = record.get("actor", {})
                require(actor.get("reference") == identity["reference"] and actor.get("base") == identity["base"] and
                        actor.get("loaded3D") is True and actor.get("sex") == oracle["sex"] and number(actor.get("weight"), 0, 100),
                        f"{role}: SKEE storage read lacks the exact fixture actor, sex and weight")
                incarnation = record.get("incarnation", {})
                require(isinstance(incarnation, dict) and incarnation.get("sessionId") and
                        type(incarnation.get("loadGeneration")) is int and type(incarnation.get("runtimeHandle")) is int and
                        incarnation["runtimeHandle"] > 0, f"{role}: storage read has no native incarnation witness")
                incarnations.append(incarnation)
                storage_actors.append(actor)
                value = record.get("morph", {}).get("value")
                predicted = oracle["trained"] if phase == "after" and selected[role] and probe == "response" else 0.
                require(number(value, predicted - TOLERANCE, predicted + TOLERANCE),
                        f"{role}: {phase} owned {oracle[probe]} differs from the expected value")
                storage[f"{phase}-{oracle[probe]}"] = value
        require(all(actor == storage_actors[0] for actor in storage_actors) and
                all(row == incarnations[0] for row in incarnations), f"{role}: actor identity or weight changed across LP application")
        results[role] = {"selected": selected[role], "profile": oracle["profile"], "storage": storage}
    return results


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("resources", "fixture", "native", "output"):
        parser.add_argument(f"--{name}", type=Path, required=True)
    parser.add_argument("--captures", type=Path, help="Optional directory with one evidence document per scope")
    parser.add_argument("--receipt-scenarios", action="store_true",
                        help="Stage saved-fixture Autotest scenarios for the standalone v1 LP reader")
    args = parser.parse_args()
    stock_path = args.resources / "settings.json"
    profiles = sorted((args.resources / "profiles").glob("*.json"))
    paths = (stock_path, *profiles, args.native, args.fixture)
    pins = {str(path.resolve()): digest(path) for path in paths}
    fixture = read(args.fixture)
    config = {"settings": read(stock_path), "profiles": [read(path) for path in profiles]}
    expected = prepare_expectations([str(args.native.resolve())], config, fixture)
    results = {}
    for name, overlay, selected in configurations(config["settings"]):
        scenario = receipt_scenario(fixture, name, expected, selected) if args.receipt_scenarios else None
        steps = scenario["steps"] if scenario else build_steps(fixture, expected, selected)
        root = args.output / name
        root.mkdir(parents=True, exist_ok=True)
        overlay_file = root / "settings.json"
        write(overlay_file, overlay)
        row = {"settingsSha256": digest(overlay_file), "selected": selected, "steps": len(steps)}
        if scenario:
            path = root / "workload.scenario.json"
            write(path, scenario)
            row["scenarioSha256"] = digest(path)
        else:
            write(root / "workload.steps.json", steps)
        if args.captures:
            path = args.captures / f"{name}.json"
            pins[str(path.resolve())] = digest(path)
            row["observed"] = compare_observations(read(path), fixture, overlay, row["settingsSha256"], expected, selected, steps)
        results[name] = row
    require(all(digest(Path(path)) == value for path, value in pins.items()), "An input changed during verification")
    write(args.output / "scope-workload.json", {"fixture": fixture, "workload": {"activity": ACTIVITY, "units": UNITS},
          "expected": expected, "cases": results, "inputs": pins,
          "scope": "Cold-scope actor activity and keyed morph storage. Owned process, fixture and raw tool-row custody are required."})


if __name__ == "__main__":
    main()
