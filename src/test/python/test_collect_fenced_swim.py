"""Synthetic 17a30fb journal shape and LP endpoint custody; no keyboard or game."""

from copy import deepcopy
from hashlib import sha256
import unittest

import collect_swim_attempt as attempt
import collect_swim_movement as movement
import swim_fenced_hold as hold
import test_collect_swim_attempt as fixtures


class FencedSwimTests(unittest.TestCase):
    def setUp(self):
        self.attempt = fixtures.SwimAttemptTests()
        self.attempt.setUp()
        self.addCleanup(self.attempt.doCleanups)
        f = self.attempt.fixture
        self.fixture = f
        self.workout_index = attempt.ORDER.index("workout")
        f.spec["workoutMode"] = "fenced-hold"
        f.spec["producer"]["revision"] = hold.FENCED_REVISION
        f.spec["devbenchDll"] = f.pin("devbench.dll", b"synthetic fenced host; never loaded")
        f.state["configuration"]["se_motion"] = {"devbenchSha256": f.spec["devbenchDll"]["sha256"],
                                                     "locomotionSha256": f.spec["observerDll"]["sha256"]}
        game = f.state["game"]
        world = {"game": game, "worldGeneration": 3, "runId": f.state["id"], "port": 8930}
        f.state.update(port=world["port"], ownedWorldGeneration=3)
        observer = f.wrappers["outerBefore"]["evidence"]["provider"]
        capability = {"world": world, "maximumMaxHoldMs": 60000, "fencedHold": hold.FENCE,
                      "devbenchModule": {"basis": "unique loaded module path and stable disk image",
                                         "sha256": f.spec["devbenchDll"]["sha256"]},
                      "observer": {"module": observer["module"], "session": f'{game["pid"]}:{game["birth"]}',
                                   "epoch": 7, "inputSchemaSha256": observer["inputSchemaSha256"]}}
        f.state["seMotionCapability"] = capability

        step = f.scenario["steps"][self.workout_index]
        step["tool"] = "platform"
        step["args"] = {"operation": "input.perform", "request": {"domain": "se-gameplay", "action": "move-hold",
                        "actionId": "lp-fenced-swim", "direction": "forward", "locomotion": "swimming",
                        "durationSeconds": 2, "minimumTravelGameUnits": 20}}
        step["assert"] = [{"path": "status", "equals": "completed"}]
        step["timeout"] = 32
        record = {"status": "completed", "actionId": "lp-fenced-swim", "control": "Forward", "locomotion": "swimming",
                  "requestedDurationSeconds": 2, "world": world, "keyboardNeutral": True, "heldSamples": [],
                  "downIntentHostNs": 99_900_000_000, "downAcknowledgedHostNs": 100_000_000_000,
                  "upIntentHostNs": 102_000_000_000}
        self.record = record
        original = deepcopy(f.wrappers["workout"]["result"]["samples"])
        self.block = [{"kind": "phase", "name": "scenario: " + step["name"], "deadline": 2000.}]

        def tool(name, args, result):
            self.block.append({"kind": "tool", "tool": name, "args": args, "result": result})

        def sample(raw, sequence, clock, moving):
            native = raw["sample"]
            native.update(sequence=sequence, requestNonce=f"{sequence:032x}", producerMonotonicNs=clock)
            raw["locomotion"]["moving"] = moving
            tool("inspect", {"kind": movement.PROVIDER, "action": "snapshot", "timeoutMs": 1000,
                             "requestNonce": native["requestNonce"]}, raw)
            return {"player": "0x00000014", "base": "0x00000007", "handle": 85, "cell": "0x000032AE",
                    "worldspace": "0x00000000", "position": raw["player"]["position"], "moving": moving,
                    "swimming": True, "producerNs": clock, "sequence": sequence, "epoch": 7, "nonce": native["requestNonce"]}

        owner = "autotest-motion-" + "a"*32
        key, generation = 17, 5
        for action in ("down", "up"):
            wire = {"action": action, "owner": owner, "key": key}
            if action == "down":
                wire["maxHoldMs"] = 12000
            else:
                wire["expectedGeneration"] = generation
            record[action+"Request"] = wire
            record[action+"Receipt"] = {"action": action, "contract": hold.INPUT, "device": "keyboard", "owner": owner,
                                          "scancode": key, "generation": generation, "accepted": True,
                                          "pending": False, "released": action == "up", "frame": 123}

        def status(remaining):
            held = [] if remaining is None else [{"owner": owner, "scancode": key, "generation": generation, "remainingMs": remaining}]
            tool("input", {"action": "status"}, {"contract": hold.INPUT, "device": "keyboard", "ready": True, "held": held})

        record["baseline"] = sample(deepcopy(original[0]["result"]), 2, 5_500_000_000, False)
        tool("input", record["downRequest"], record["downReceipt"])
        for i, row in enumerate(original):
            before = 11800 - i*500
            status(before)
            summary = sample(row["result"], 3+i, row["sample"]["clock"], True)
            host_start = 100_150_000_000 + i*500_000_000
            summary.update(leaseGeneration=generation, hostRequestedNs=host_start, hostReceivedNs=host_start+10_000_000,
                           leaseBeforeRemainingMs=before, leaseAfterRemainingMs=before-10)
            record["heldSamples"].append(summary)
            status(before-10)
            self.block.append({"kind": "se-motion-held-sample", "actionId": record["actionId"], "sample": summary})
        tool("input", record["upRequest"], record["upReceipt"])
        status(None)
        record["settled"] = [sample(deepcopy(original[-1]["result"]), 6+i, 7_200_000_000+i*200_000_000, False) for i in range(2)]
        record["movement"] = {"distanceGameUnits": 40., "qualifiedSampleCount": 3, "sampleSpanNs": 1_000_000_000,
                               "maximumGapNs": 500_000_000, "firstProducerNs": 6_000_000_000, "lastProducerNs": 7_000_000_000}
        self.block.append({"kind": "se-motion-completed", "actionId": record["actionId"], "movement": record["movement"]})
        tool("platform", step["args"], record)
        old = self.attempt.blocks["workout"]
        start = next(index for index, row in enumerate(f.journal) if row is old[0])
        f.journal[start:start+len(old)] = self.block

        outer = f.wrappers["outerAfter"]
        nonce = outer["result"]["sample"]["requestNonce"]
        outer["result"]["sample"].update(sequence=8, requestNonce=f"{8:032x}")
        outer["evidence"]["provider"]["sample"]["sequence"] = 8
        for row in self.attempt.blocks["outerAfter"]:
            if row.get("kind") == "tool" and row.get("args", {}).get("requestNonce") == nonce:
                row["args"]["requestNonce"] = f"{8:032x}"
        f.wrappers["workout"] = record
        f.state["checks"][self.workout_index]["observation"] = record
        f.state["seMotionAttempts"] = {record["actionId"]: record}
        for key in ("testExtensionPlan", "testExtensionAttempts"):
            del f.state[key][f"steps:{self.workout_index}"]
        self.save()

    def save(self):
        self.attempt.save()
        f = self.fixture
        f.spec["workout"]["stepIndex"] = self.workout_index
        f.pin("collect.json", f.spec)
        self.attempt.spec["movementManifest"]["sha256"] = sha256((f.root/"collect.json").read_bytes()).hexdigest()
        f.pin("attempt.json", self.attempt.spec)

    def test_fenced_workout_feeds_existing_captured_save_and_calendar_format(self):
        report = self.attempt.collect()
        self.assertEqual(report["movementEvidence"]["workoutMode"], "fenced-hold")
        self.assertEqual(len(report["movementEvidence"]["positiveSamplePairs"]), 2)
        self.assertEqual(report["movementEvidence"]["minimumEligibleSeconds"], 0)
        self.assertEqual(report["movementEvidence"]["maximumEligibleSeconds"], 6.)
        self.assertFalse(report["activityDeliveryProven"])

    def test_lease_receipt_cannot_relabel_another_generation(self):
        self.record["upReceipt"]["generation"] = 6
        self.save()
        with self.assertRaisesRegex(ValueError, "same original owner, key and generation"):
            self.attempt.collect()

    def test_rewritten_ledger_still_has_to_match_two_raw_lease_witnesses(self):
        self.record["heldSamples"][1]["leaseAfterRemainingMs"] -= 1
        self.save()
        with self.assertRaisesRegex(ValueError, "native lease after sample"):
            self.attempt.collect()

    def test_rewritten_summary_does_not_prove_displacement(self):
        self.record["movement"]["distanceGameUnits"] = 60.
        self.save()
        with self.assertRaisesRegex(ValueError, "differs from the original native object positions"):
            self.attempt.collect()

    def test_missing_raw_neutral_receipt_invalidates_after_release_stop(self):
        self.fixture.journal = [row for row in self.fixture.journal if not (row.get("tool") == "input" and row["result"].get("held") == [])]
        self.save()
        with self.assertRaisesRegex(ValueError, "post-release neutral keyboard"):
            self.attempt.collect()
