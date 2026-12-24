"""Recorded-shape offline controls for one ordinary melee evidence chain."""

from copy import deepcopy
from hashlib import sha256
import unittest

from melee_hit_evidence import verify_capture
from scenario_receipts import canonical
from swim_fenced_hold import INPUT


PLAYER = "0x00000014"
TARGET = "0xFF000800"
WEAPON = "0x0001397E"


def example(step, context, world, host):
    args = step["args"]
    identity = {"section": "steps", "index": context["index"], "name": step["name"],
                "argsSha256": sha256(canonical(args)).hexdigest()}
    command = "scenario-" + sha256(canonical(identity)).hexdigest()
    capture_id = "a" * 32
    envelope = {"contract": "devbench-engine-hit/1", "pid": world["game"]["pid"],
                "processCreatedFileTime100ns": world["game"]["birth"], "worldEpoch": 7, "captureId": capture_id,
                "player": {"form": PLAYER, "handle": 55}, "target": {"form": TARGET, "handle": 56},
                "armedQpc": 10_000, "deadlineQpc": 11_000, "qpcFrequency": 1000}
    arm = {**envelope, "action": "arm"}
    event = {"sequence": 1, "qpcTicks": 10_300, "causeForm": PLAYER, "targetForm": TARGET,
             "sourceForm": WEAPON, "projectileForm": "0x00000000", "flags": 0}
    finish = {**envelope, "action": "finish", "closedQpc": 10_500, "lossCount": 0, "expired": False, "records": [event]}
    annotated = {**event, **dict.fromkeys(("powerAttack", "sneakAttack", "bashAttack", "blocked"), False)}
    player = {"sessionId": "synthetic", "loadGeneration": 2, "runtimeHandle": 55}
    target = {**player, "runtimeHandle": 56}
    key = 256
    owner = "autotest-" + world["runId"]
    edge = {"owner": owner, "scancode": key, "generation": 3, "accepted": True, "pending": False}
    tap = {"action": "tap", "contract": INPUT, "scancode": key, "down": edge, "up": {**edge, "released": True}}
    capture = {"captureId": capture_id, "status": "verified", "commandId": command, "target": TARGET,
               "expectedWeapon": WEAPON, "world": world, "module": host, "arm": arm, "finish": finish,
               "event": annotated, "pulseStartQpc": 10_100, "finishReturnedQpc": 10_501, "inputReceipt": tap,
               "playerIncarnation": player, "targetIncarnation": target}
    response = {"inputReceipt": tap, "combat": {"engineHit": {"captureId": capture_id, "worldEpoch": 7,
                "pulseStartQpc": 10_100, "closedQpc": 10_500, "qpcFrequency": 1000, "event": annotated}}}

    def tool(name, args, result):
        return {"kind": "tool", "tool": name, "args": args, "result": result, "scenarioStep": context}

    def anchor(ref, evidence):
        return tool("inspect", {"kind": "world_observer", "refs": [ref]},
                    {"ok": True, "sessionId": evidence["sessionId"], "loadGeneration": evidence["loadGeneration"],
                     "refs": [{"status": "available", "loaded3D": True, "deleted": False, "disabled": False,
                               "identity": {"form": ref, "runtimeHandle": evidence["runtimeHandle"],
                                            "loadGeneration": evidence["loadGeneration"]}}]})

    request = {"device": "keyboard", "action": "tap", "key": key, "owner": owner, "durationMs": 80}
    witnesses = [anchor(PLAYER, player), anchor(TARGET, target)]
    rows = [tool("papyrus", {"script": "Input", "function": "GetMappedKey", "args": ["Right Attack/Block", 1]},
                 {"called": True, "returned": key}),
            *witnesses, tool("engine_hits", {"action": "arm", "captureId": capture_id, "targetRef": TARGET, "maximumMs": 1000}, arm),
            tool("input", request, tap), tool("engine_hits", {"action": "finish", "captureId": capture_id}, finish),
            *deepcopy(witnesses), {"kind": "engine-hit-verified", **capture, "scenarioStep": context}]
    return {command: capture}, rows, response


class MeleeHitEvidenceTests(unittest.TestCase):
    def setUp(self):
        self.step = {"name": "ordinary-attack-exact-target", "args": {"operation": "input.perform",
                     "request": {"action": "attack", "requireEngineHit": True, "durationSeconds": .08}}}
        self.context = {"index": 5, "section": "steps", "receiptId": "b" * 32, "requestAttempt": 1}
        self.world = {"runId": "SYNTHETIC", "game": {"pid": 72, "birth": 552}, "worldGeneration": 2, "port": 7834}
        self.host = {"sha256": "c" * 64}
        self.attempts, self.rows, self.response = example(self.step, self.context, self.world, self.host)

    def verify(self):
        state = {"engineHitAttempts": self.attempts, "id": self.world["runId"]}
        return verify_capture(list(enumerate(self.rows, 1)), state, self.step, self.context, self.world, TARGET,
                              WEAPON, self.host, len(self.rows) + 1, self.response)

    def test_accepts_one_original_pulse_and_matching_normal_hit(self):
        self.assertEqual([self.verify()[name] for name in ("arm", "input", "finish", "verified")], [4, 5, 6, 9])

    def test_rejects_second_native_input_even_under_a_foreign_receipt(self):
        self.rows.insert(5, {**self.rows[4], "scenarioStep": {**self.context, "receiptId": "e" * 32}})
        with self.assertRaisesRegex(ValueError, "one arm, one attack input"):
            self.verify()

    def test_rejects_raw_finish_that_disagrees_with_platform_response(self):
        self.rows[5] = {**self.rows[5], "result": {**self.rows[5]["result"], "lossCount": 1}}
        with self.assertRaisesRegex(ValueError, "original hit finish"):
            self.verify()

    def test_rejects_missing_post_finish_target_anchor(self):
        del self.rows[7]
        with self.assertRaisesRegex(ValueError, "anchors do not bracket"):
            self.verify()


if __name__ == "__main__":
    unittest.main()
