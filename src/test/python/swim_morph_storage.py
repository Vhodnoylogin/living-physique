"""Verify native RaceMenu storage reads for the stock HIMBO swimming witnesses."""

from build_checkpoint_steps import PLAYER
from compare_live_meal import number, require
from compare_player_activity_capture import observed_keyed_value
from scenario_receipts import canonical


WITNESSES = ("ArmsFore", "LegsThigh", "TorsoBackSize")
STORAGE_READS = {("ActorBase", "GetSex"), ("ActorBase", "GetRace"), ("ActorBase", "GetWeight"),
                 ("Actor", "GetRace"), ("NiOverride", "GetBodyMorph")}
FLOAT_TOLERANCE = 2e-8


def storage_request(name):
    return {"operation": "world.read", "request": {"quantity": "body-morph-storage", "actor": PLAYER,
                                                     "morph": name, "key": "LivingPhysique.Morphs"}}


def anchor_identity(raw, expected_handle):
    rows = raw.get("refs")
    require(raw.get("ok") is True and isinstance(rows, list) and len(rows) == 1,
            "Missing original player observer anchor")
    row = rows[0]
    identity = row.get("identity", {})
    session, generation = raw.get("sessionId"), raw.get("loadGeneration")
    require(isinstance(session, str) and bool(session) and type(generation) is int and generation >= 0 and
            row.get("status") == "available" and row.get("loaded3D") is True and
            row.get("disabled") is False and row.get("deleted") is False and
            identity.get("form") == PLAYER["reference"] and type(identity.get("runtimeHandle")) is int and
            identity["runtimeHandle"] == expected_handle and identity.get("loadGeneration") == generation,
            "Native storage observer belongs to a different player incarnation")
    return {"sessionId": session, "loadGeneration": generation, "runtimeHandle": expected_handle}


def verify_storage(rows, context, args, response, name, expected_handle):
    """Bind the final successful platform read to its original VM value and anchors."""
    require(args == storage_request(name), "Wrong RaceMenu storage request")
    original = [(line, row) for line, row in rows if row.get("kind") == "tool" and
                canonical(row.get("scenarioStep")) == canonical(context)]
    results = [(line, row) for line, row in original if row.get("tool") == "platform" and
               canonical(row.get("args")) == canonical(args) and canonical(row.get("result")) == canonical(response)]
    require(len(results) == 1, "Missing unique original RaceMenu platform response")
    result_line, result = results[0]
    value = observed_keyed_value(result, name)
    require(response["actor"].get("sex") == "male", "Expected the installed HIMBO profile on a male player")
    witnesses = [(line, row) for line, row in original if row.get("tool") == "inspect" and
                 row.get("args") == {"kind": "world_observer", "refs": [PLAYER["reference"]]}]
    calls = [(line, row) for line, row in original if row.get("tool") == "papyrus" and
             row.get("args", {}).get("script") == "NiOverride" and row["args"].get("function") == "GetBodyMorph"]
    require(len(witnesses) == 3 and len(calls) == 1, "Missing original storage VM read or its three observer anchors")
    vm_line, vm = calls[0]
    require(witnesses[0][0] < witnesses[1][0] < vm_line < witnesses[2][0] < result_line and
            vm["args"].get("action") == "call" and vm["args"].get("args") ==
            [{"form": PLAYER["reference"]}, name, "LivingPhysique.Morphs"] and "self" not in vm["args"] and
            number(vm.get("result", {}).get("returned"), -1, 1) and vm["result"]["returned"] == value,
            "Original VM read did not return the observed ownership-key value")
    incarnation = response.get("incarnation")
    require(canonical(response.get("providerObservation")) == canonical(witnesses[0][1]["result"]) and
            all(canonical(anchor_identity(row["result"], expected_handle)) == canonical(incarnation)
                for _, row in witnesses), "Original storage observations disagree on the player incarnation")
    return result_line, result


def compare_storage(rows, expected, epsilon, *, sign):
    require(isinstance(rows, dict) and set(rows) == set(WITNESSES), "Expected all three RaceMenu storage witnesses")
    observed = {}
    for name in WITNESSES:
        value, target = observed_keyed_value(rows[name], name), expected[name]
        require(sign * value >= epsilon - FLOAT_TOLERANCE and sign * target >= epsilon and
                abs(value - target) <= epsilon + FLOAT_TOLERANCE,
                f"{name} storage differs from the signed native target and application deadband")
        observed[name] = value
    return observed
