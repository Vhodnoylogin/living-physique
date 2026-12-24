"""Synthetic 17a30fb/4b29fadc journals and LP endpoint custody; no keyboard or game."""

from copy import deepcopy
from hashlib import sha256
import ast
import math
import os
from pathlib import Path
from types import SimpleNamespace
import unittest

import collect_swim_attempt as attempt
import collect_swim_movement as movement
import swim_fenced_hold as hold
import test_collect_swim_attempt as fixtures


def modernize_hold(block, record):
    """Add the exact 4b29 status brackets to a controlled synthetic hold."""
    neutral = {"contract": deepcopy(hold.INPUT), "device": "keyboard", "ready": True, "held": []}
    block.insert(1, {"kind": "tool", "tool": "input", "args": {"action": "status"}, "result": deepcopy(neutral)})
    record.update(evidenceVersion=1, baselineKeyboardStatus=deepcopy(neutral),
                  releaseKeyboardStatus=deepcopy(neutral), commandId="synthetic-command-"+record["actionId"])
    for observation in record["heldSamples"]:
        index = next(index for index, row in enumerate(block) if row.get("tool") == "inspect" and
                     row["args"].get("requestNonce") == observation["nonce"])
        observation.update(leaseBeforeStatus=deepcopy(block[index-1]["result"]),
                           leaseAfterStatus=deepcopy(block[index+1]["result"]))


def make_fenced_series(case, count=2, gap_seconds=30, revision=hold.RECEIPT_REVISION):
    """Turn FencedSwimTests.setUp into a synthetic series; attach save_series().

    Returns ordered hold records. All native/input replies remain explicit fakes;
    only the declaration, summary and journal contracts model the pinned producer.
    The gap moves both independent clock domains, without equating their offsets.
    """
    f, index = case.fixture, case.workout_index
    original = deepcopy(case.block)
    original_step = deepcopy(f.scenario["steps"][index])
    records, blocks, steps = [], [], []
    for ordinal in range(count):
        block, step = deepcopy(original), deepcopy(original_step)
        old_action = case.record["actionId"]
        action = old_action+"-"+str(ordinal+1)
        step["name"] += " segment "+str(ordinal+1)
        step["args"]["request"]["actionId"] = action
        seen = set()

        def transform(value):
            if isinstance(value, (dict, list)):
                if id(value) in seen: return
                seen.add(id(value))
            if isinstance(value, dict):
                for key, item in value.items():
                    if key == "actionId" and item == old_action: value[key] = action
                    elif key == "name" and item == "scenario: "+original_step["name"]: value[key] = "scenario: "+step["name"]
                    elif key == "owner" and type(item) is str: value[key] = "autotest-motion-"+f"{ordinal+1:032x}"
                    elif key in ("generation", "expectedGeneration", "leaseGeneration"): value[key] = item+ordinal
                    elif key in ("producerMonotonicNs", "producerNs", "firstProducerNs", "lastProducerNs"):
                        value[key] = item+round(ordinal*gap_seconds*1e9)
                    elif key in ("downIntentHostNs", "downAcknowledgedHostNs", "upIntentHostNs", "hostRequestedNs", "hostReceivedNs"):
                        value[key] = item+round(ordinal*gap_seconds*1e9)
                    elif key == "sequence": value[key] = item+6*ordinal
                    elif key in ("nonce", "requestNonce"): value[key] = f"{int(item, 16)+6*ordinal:032x}"
                    elif key == "position": value[key] = [item[0]+40*ordinal, *item[1:]]
                    else: transform(item)
            elif isinstance(value, list):
                for item in value: transform(item)
        transform(block)
        record = block[-1]["result"]
        if revision == hold.RECEIPT_REVISION: modernize_hold(block, record)
        records.append(record); blocks.append(block); steps.append(step)
    begin = next(i for i, row in enumerate(f.journal) if row is case.block[0])
    f.journal[begin:begin+len(case.block)] = [row for block in blocks for row in block]
    f.scenario["steps"][index:index+1] = steps
    f.state["checks"][index:index+1] = [{"name": step["name"], "result": "passed", "observation": record}
                                           for step, record in zip(steps, records)]
    seen = set()

    def remap(value):
        if isinstance(value, (dict, list)):
            if id(value) in seen: return
            seen.add(id(value))
        if isinstance(value, dict):
            if set(value) == {"section", "index", "name", "argsSha256"} and value["index"] > index:
                value["index"] += count-1
            for item in value.values(): remap(item)
        elif isinstance(value, list):
            for item in value: remap(item)
    for value in (f.state, f.wrappers, f.journal): remap(value)
    for key in ("testExtensionPlan", "testExtensionAttempts"):
        f.state[key] = {f'steps:{value["step"]["index"] if key == "testExtensionPlan" else value["evidence"]["step"]["index"]}': value
                        for value in f.state[key].values()}
    outer = f.wrappers["outerAfter"]
    old_nonce = outer["result"]["sample"]["requestNonce"]
    native = outer["result"]["sample"]
    native.update(sequence=8+6*(count-1), requestNonce=f"{8+6*(count-1):032x}",
                  producerMonotonicNs=8_000_000_000+round((count-1)*gap_seconds*1e9))
    outer["result"]["player"]["position"][0] = 40.*count
    cursor = outer["evidence"]["provider"]["sample"]
    cursor.update(sequence=native["sequence"], clock=native["producerMonotonicNs"])
    for row in case.attempt.blocks["outerAfter"]:
        if row.get("tool") == "inspect" and row.get("args", {}).get("requestNonce") == old_nonce:
            row["args"]["requestNonce"] = native["requestNonce"]
    f.state["seMotionAttempts"] = {record["actionId"]: record for record in records}
    f.spec.update(workoutMode="fenced-series", producer={"revision": revision})
    f.wrappers["workout"] = records[0]
    case.records, case.series_blocks = records, blocks

    def save_series():
        case.attempt.save()
        f.spec.pop("workout", None)
        indices = {step["name"]: index for index, step in enumerate(f.scenario["steps"])}
        f.spec["workouts"] = [{**f.pin(f"hold-{number+1}.json", record), "stepIndex": indices[steps[number]["name"]]}
                              for number, record in enumerate(records)]
        f.pin("collect.json", f.spec)
        case.attempt.spec["movementManifest"] = {"path": "collect.json", "sha256": sha256((f.root/"collect.json").read_bytes()).hexdigest()}
        f.pin("attempt.json", case.attempt.spec)
    case.save_series = save_series
    save_series()
    return records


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

    def test_modern_single_hold_requires_original_embedded_statuses(self):
        self.fixture.spec["producer"]["revision"] = hold.RECEIPT_REVISION
        modernize_hold(self.block, self.record)
        # The new baseline status precedes the original first raw sample.
        start = next(i for i, row in enumerate(self.fixture.journal) if row is self.block[0])
        self.fixture.journal.insert(start+1, self.block[1])
        self.save()
        self.assertTrue(self.fixture.collect()["pass"])
        self.record["heldSamples"][0]["leaseBeforeStatus"]["held"][0]["remainingMs"] -= 1
        self.save()
        with self.assertRaisesRegex(ValueError, "native lease before sample"): self.fixture.collect()

    @unittest.skipUnless(os.environ.get("LP_AUTOTEST_MOTION_SOURCE"), "exact 4b29 motion source required")
    def test_exact_4b29_hold_emitter_with_controlled_transport_is_accepted(self):
        path = Path(os.environ["LP_AUTOTEST_MOTION_SOURCE"])
        data = path.read_bytes()
        self.assertEqual(sha256(data).hexdigest(), "0aab23cf302982b349520d2ef2f72594ba7d95e713d8a34357e307d7cfb9275b")
        names = {"_status", "_generation", "_lease", "_edge", "_movement", "_hold"}
        nodes = [node for node in ast.parse(data.decode(), filename=str(path)).body
                 if isinstance(node, ast.FunctionDef) and node.name in names]
        self.assertEqual({node.name for node in nodes}, names)
        clock = SimpleNamespace(now=100., sequence=2, moving=True, position=0.)
        world = self.record["world"]
        phase = self.block[0]
        baseline_row = deepcopy(next(row for row in self.block if row.get("tool") == "inspect"))
        neutral = {"contract": deepcopy(hold.INPUT), "device": "keyboard", "ready": True, "held": []}
        block = [phase, {"kind": "tool", "tool": "input", "args": {"action": "status"}, "result": deepcopy(neutral)}, baseline_row]
        record = {key: deepcopy(self.record[key]) for key in ("actionId", "control", "locomotion", "requestedDurationSeconds", "world", "baseline")}
        record.update(evidenceVersion=1, commandId="synthetic-exact-emitter", baselineKeyboardStatus=deepcopy(neutral), heldSamples=[])
        pressed = {"value": False, "expires": 0.}
        session = SimpleNamespace(log=lambda kind, **fields: block.append({"kind": kind, **deepcopy(fields)}))

        class Backend:
            def __init__(self, owner_session, end): self.s, self.end = owner_session, end
            def remaining(self): return self.end-clock.now
            def pause(self, seconds): clock.now += seconds
            def call(self, tool, args):
                if args["action"] == "status":
                    result = deepcopy(neutral)
                    if pressed["value"]:
                        result["held"] = [{"owner": "autotest-motion-"+"a"*32, "scancode": 17, "generation": 5,
                                           "remainingMs": math.ceil((pressed["expires"]-clock.now)*1000)}]
                else:
                    pressed["value"] = args["action"] == "down"
                    if pressed["value"]: pressed["expires"] = clock.now+args["maxHoldMs"]/1000
                    result = {"action": args["action"], "contract": deepcopy(hold.INPUT), "device": "keyboard",
                              "owner": args["owner"], "scancode": args["key"], "generation": 5, "accepted": True,
                              "pending": False, "released": args["action"] == "up", "frame": 123}
                block.append({"kind": "tool", "tool": tool, "args": deepcopy(args), "result": deepcopy(result)})
                return result

        def observe(backend):
            clock.now += .01
            clock.sequence += 1
            if clock.moving: clock.position += 20.
            raw = deepcopy(baseline_row["result"])
            raw["sample"].update(sequence=clock.sequence, requestNonce=f"{clock.sequence:032x}",
                                 producerMonotonicNs=5_500_000_000+round((clock.now-100)*1e9))
            raw["player"]["position"][0] = clock.position
            raw["locomotion"]["moving"] = clock.moving
            native = raw["sample"]
            block.append({"kind": "tool", "tool": "inspect", "args": {"kind": movement.PROVIDER, "action": "snapshot",
                          "timeoutMs": 1000, "requestNonce": native["requestNonce"]}, "result": raw})
            return {"player": "0x00000014", "base": "0x00000007", "handle": 85, "cell": "0x000032AE",
                    "worldspace": "0x00000000", "position": raw["player"]["position"], "moving": clock.moving,
                    "swimming": True, "producerNs": native["producerMonotonicNs"], "sequence": clock.sequence,
                    "epoch": 7, "nonce": native["requestNonce"]}

        namespace = {"math": math, "INPUT_CONTRACT": hold.INPUT, "Backend": Backend, "_world": lambda backend: world,
                     "CLEANUP_RESERVE": 10, "SAMPLE_INTERVAL": .5, "MAX_GAP_NS": 1_500_000_000,
                     "time": SimpleNamespace(monotonic=lambda: clock.now, monotonic_ns=lambda: round(clock.now*1e9))}
        exec(compile(ast.Module(body=nodes, type_ignores=[]), str(path), "exec"), namespace)
        def save(status, **fields): record.update(status=status, **fields)
        namespace["_hold"](Backend(session, 132.), world, self.record["downRequest"], 2., observe, record, save)
        clock.moving = False
        settled = [observe(None)]
        clock.now += .2
        settled.append(observe(None))
        record.update(status="completed", settled=settled, movement=namespace["_movement"](record["heldSamples"], 20))
        session.log("se-motion-completed", actionId=record["actionId"], movement=record["movement"])
        step = self.fixture.scenario["steps"][self.workout_index]
        block.append({"kind": "tool", "tool": "platform", "args": step["args"], "result": record})
        start = next(i for i, row in enumerate(self.fixture.journal) if row is phase)
        self.fixture.journal[start:start+len(self.block)] = block
        outer = self.fixture.wrappers["outerAfter"]
        old_nonce = outer["result"]["sample"]["requestNonce"]
        sequence = clock.sequence+1
        outer["result"]["sample"].update(sequence=sequence, requestNonce=f"{sequence:032x}")
        outer["evidence"]["provider"]["sample"]["sequence"] = sequence
        for row in self.attempt.blocks["outerAfter"]:
            if row.get("tool") == "inspect" and row["args"].get("requestNonce") == old_nonce:
                row["args"]["requestNonce"] = f"{sequence:032x}"
        self.fixture.wrappers["workout"] = record
        self.fixture.state["checks"][self.workout_index]["observation"] = record
        self.fixture.state["seMotionAttempts"] = {record["actionId"]: record}
        self.fixture.spec["producer"]["revision"] = hold.RECEIPT_REVISION
        self.save()
        self.assertTrue(self.fixture.collect()["pass"])
        self.assertEqual(len(record["heldSamples"]), 4)
        self.assertNotIn("incompleteSample", record)


class FencedSeriesTests(unittest.TestCase):
    def setUp(self):
        self.case = FencedSwimTests()
        self.case.setUp()
        self.addCleanup(self.case.doCleanups)
        self.records = make_fenced_series(self.case)
        self.fixture = self.case.fixture

    def collect(self): return self.fixture.collect()

    def test_two_original_holds_exclude_gap_and_retain_each_raw_witness(self):
        report = self.collect()
        self.assertEqual(report["producerRevision"], hold.RECEIPT_REVISION)
        self.assertEqual(report["metadataContractBasis"], hold.RECEIPT_REVISION)
        self.assertEqual(len(report["artifacts"]["workouts"]), 2)
        self.assertEqual([row["stepIndex"] for row in report["checkpointPositions"]["workouts"]], [5, 6])
        self.assertEqual(len(report["positiveSamplePairs"]), 4)
        self.assertEqual({row["segmentNumber"] for row in report["positiveSamplePairs"]}, {1, 2})
        self.assertEqual(report["minimumEligibleSeconds"], 0)
        self.assertAlmostEqual(report["maximumEligibleSeconds"], 9.8)
        self.assertEqual(report["outerProducerSeconds"], 33.)
        self.assertEqual([row["producerSeconds"] for row in report["segmentOpportunities"]], [1.9, 1.9])
        self.assertEqual(report["totalSamplerAllowanceSeconds"], 6.)
        lines = {row["line"] for row in report["originalJournalRows"]}
        for index, row in enumerate(self.fixture.journal, 1):
            if row.get("tool") == "input" or row.get("kind", "").startswith("se-motion-"):
                self.assertIn(index, lines)
        self.assertFalse(report["activityDeliveryProven"])
        self.assertFalse(report["gameQualified"])
        self.assertNotIn("postReleaseSamples", report)
        self.assertNotIn("upLine", report["segmentOpportunities"][0])

    def include_route_probe_frames(self):
        f = self.fixture
        f.scenario["swimRouteProbe"] = True
        seen = set()

        def leave_sequence_space(value):
            if not isinstance(value, (dict, list)) or id(value) in seen:
                return
            seen.add(id(value))
            if isinstance(value, dict):
                if type(value.get("sequence")) is int:
                    value["sequence"] *= 2
                for item in value.values():
                    leave_sequence_space(item)
            else:
                for item in value:
                    leave_sequence_space(item)

        for tree in (f.state, f.journal, f.wrappers):
            leave_sequence_space(tree)
        moving_after_release = []
        for ordinal, (block, record) in enumerate(zip(self.case.series_blocks, self.records, strict=True)):
            context = {"section": "steps", "receiptId": f"{100 + ordinal:032x}",
                       "index": self.case.workout_index + ordinal, "requestAttempt": 1}
            for row in block[1:]:
                row["scenarioStep"] = deepcopy(context)
            first_nonce = record["settled"][0]["nonce"]
            first = next(row for row in block if row.get("args", {}).get("requestNonce") == first_nonce)
            gliding = deepcopy(first)
            native = gliding["result"]["sample"]
            native.update(sequence=native["sequence"] - 1, requestNonce=f"{200 + ordinal:032x}",
                          producerMonotonicNs=native["producerMonotonicNs"] - 100_000_000)
            gliding["args"]["requestNonce"] = native["requestNonce"]
            gliding["result"]["player"]["position"][0] -= 2.
            gliding["result"]["locomotion"]["moving"] = True
            index = next(index for index, row in enumerate(f.journal) if row is first)
            f.journal.insert(index, gliding)
            moving_after_release.append(gliding)
        self.case.save_series()
        return moving_after_release

    def test_route_keeps_all_original_post_release_samples_and_both_neutral_endpoints(self):
        gliding = self.include_route_probe_frames()
        report = self.collect()
        retained = {row["line"]: row["row"] for row in report["originalJournalRows"]}
        for leg, (rows, opportunity) in enumerate(zip(report["postReleaseSamples"], report["segmentOpportunities"], strict=True)):
            self.assertEqual([row["moving"] for row in rows], [True, False, False])
            self.assertTrue(all(row["swimming"] for row in rows))
            self.assertEqual(retained[rows[0]["line"]], gliding[leg])
            self.assertEqual(rows[-1]["line"], opportunity["settledLine"])
            self.assertLess(opportunity["upLine"], opportunity["neutralLine"])
            self.assertLess(opportunity["neutralLine"], rows[0]["line"])
            self.assertLess(rows[-1]["line"], opportunity["movementCompletionLine"])
            self.assertEqual([row["nonce"] for row in rows[-2:]], [row["nonce"] for row in self.records[leg]["settled"]])

    def test_route_refuses_failed_post_release_transport(self):
        gliding, _ = self.include_route_probe_frames()
        gliding.update(kind="tool-error", error="controlled snapshot timeout")
        del gliding["result"]
        self.case.save_series()
        with self.assertRaisesRegex(ValueError, "failed native transport"):
            self.collect()

    def test_route_refuses_wrong_attempt_or_native_sample_phase(self):
        gliding, _ = self.include_route_probe_frames()
        gliding["scenarioStep"]["requestAttempt"] = 2
        self.case.save_series()
        with self.assertRaisesRegex(ValueError, "movement receipt scope"):
            self.collect()
        gliding["scenarioStep"]["requestAttempt"] = 1
        gliding["result"]["sample"]["phase"] = "skse_ui_task"
        self.case.save_series()
        with self.assertRaisesRegex(ValueError, "native sample phase"):
            self.collect()

    def test_route_refuses_fresh_sample_beyond_the_reported_settled_pair(self):
        self.include_route_probe_frames()
        nonce = self.records[0]["settled"][-1]["nonce"]
        index = next(index for index, row in enumerate(self.fixture.journal) if row.get("args", {}).get("requestNonce") == nonce)
        later = deepcopy(self.fixture.journal[index])
        sample = later["result"]["sample"]
        sample.update(sequence=sample["sequence"] + 1, requestNonce="d" * 32,
                      producerMonotonicNs=sample["producerMonotonicNs"] + 50_000_000)
        later["args"]["requestNonce"] = sample["requestNonce"]
        self.fixture.journal.insert(index + 1, later)
        self.case.save_series()
        with self.assertRaisesRegex(ValueError, "differ from the settled pair"):
            self.collect()

    def test_legacy_series_retains_legacy_single_contract_without_modern_fields(self):
        case = FencedSwimTests(); case.setUp(); self.addCleanup(case.doCleanups)
        make_fenced_series(case, revision=hold.FENCED_REVISION)
        self.assertTrue(case.fixture.collect()["pass"])

    def test_four_segments_can_have_long_gaps_without_crediting_or_pairing_them(self):
        case = FencedSwimTests(); case.setUp(); self.addCleanup(case.doCleanups)
        make_fenced_series(case, count=4, gap_seconds=600)
        report = case.fixture.collect()
        self.assertAlmostEqual(report["maximumEligibleSeconds"], 19.6)
        self.assertEqual(report["outerProducerSeconds"], 1803.)
        self.assertEqual(len(report["positiveSamplePairs"]), 8)
        self.assertEqual(report["totalSamplerAllowanceSeconds"], 12.)

    def test_omitted_or_reused_workout_is_refused(self):
        pins = deepcopy(self.fixture.spec["workouts"])
        for mutation in ("omit", "duplicate", "reverse"):
            self.fixture.spec["workouts"] = deepcopy(pins)
            if mutation == "omit": self.fixture.spec["workouts"].pop()
            if mutation == "duplicate": self.fixture.spec["workouts"][1] = deepcopy(pins[0])
            if mutation == "reverse": self.fixture.spec["workouts"].reverse()
            self.fixture.pin("collect.json", self.fixture.spec)
            with self.subTest(mutation=mutation), self.assertRaises(ValueError): self.collect()

    def test_omitted_middle_hold_is_refused_with_two_valid_survivors(self):
        case = FencedSwimTests(); case.setUp(); self.addCleanup(case.doCleanups)
        make_fenced_series(case, count=3)
        case.fixture.spec["workouts"].pop(1)
        case.fixture.pin("collect.json", case.fixture.spec)
        with self.assertRaisesRegex(ValueError, "omits or reorders"): case.fixture.collect()

    def test_original_lease_owner_or_key_generation_cannot_be_reused(self):
        for mutation in ("owner", "generation"):
            case = FencedSwimTests(); case.setUp(); self.addCleanup(case.doCleanups)
            records = make_fenced_series(case)
            seen = set()

            def rewrite(value):
                if isinstance(value, (dict, list)):
                    if id(value) in seen: return
                    seen.add(id(value))
                if isinstance(value, dict):
                    for key, item in value.items():
                        if mutation == "owner" and key == "owner": value[key] = records[0]["downRequest"]["owner"]
                        elif mutation == "generation" and key in ("generation", "expectedGeneration", "leaseGeneration"):
                            value[key] = records[0]["downReceipt"]["generation"]
                        else: rewrite(item)
                elif isinstance(value, list):
                    for item in value: rewrite(item)
            rewrite(case.series_blocks[1])
            case.save_series()
            with self.subTest(mutation=mutation), self.assertRaisesRegex(ValueError, "reuse an action, native lease"):
                case.fixture.collect()

    def test_opportunity_is_bounded_by_original_step_budget(self):
        record = self.records[1]
        record["settled"][-1]["producerNs"] += 40_000_000_000
        nonce = record["settled"][-1]["nonce"]
        raw = next(row["result"] for row in self.case.series_blocks[1]
                   if row.get("tool") == "inspect" and row["args"]["requestNonce"] == nonce)
        raw["sample"]["producerMonotonicNs"] = record["settled"][-1]["producerNs"]
        self.case.save_series()
        with self.assertRaisesRegex(ValueError, "exceeds its original step timeout"): self.collect()

    def test_unlisted_input_or_ledger_in_a_gap_is_refused(self):
        original = list(self.fixture.journal)
        insert_at = next(index for index, row in enumerate(original) if row is self.case.series_blocks[1][0])
        extras = [{"kind": "tool", "tool": "input", "args": {"action": "down"}, "result": {}},
                  deepcopy(self.case.series_blocks[0][-2])]
        for extra in extras:
            self.fixture.journal = original[:insert_at]+[extra]+original[insert_at:]
            self.case.save_series()
            with self.subTest(extra=extra["kind"]), self.assertRaises(ValueError): self.collect()

    def test_epoch_water_and_host_overlap_fail_even_when_summary_is_rewritten(self):
        original = deepcopy(self.case.series_blocks[1])
        for mutation in ("epoch", "water", "host"):
            block = self.case.series_blocks[1]
            record = self.records[1]
            if mutation == "epoch":
                native = next(row["result"] for row in block if row.get("tool") == "inspect")
                native["sample"]["lifecycleEpoch"] = native["lifecycleEpoch"] = 8
                record["baseline"]["epoch"] = 8
            elif mutation == "water":
                raw = next(row["result"] for row in block if row.get("tool") == "inspect")
                raw["locomotion"]["swimming"] = record["baseline"]["swimming"] = False
            else:
                record["downIntentHostNs"] = self.records[0]["upIntentHostNs"]
            self.case.save_series()
            with self.subTest(mutation=mutation), self.assertRaises(ValueError): self.collect()
            # Restore the aliased block/record together for the next mutation.
            restored = deepcopy(original)
            first = next(index for index, row in enumerate(self.fixture.journal) if row is block[0])
            self.fixture.journal[first:first+len(block)] = restored
            self.case.series_blocks[1] = restored
            self.records[1] = restored[-1]["result"]
            self.fixture.state["checks"][6]["observation"] = self.records[1]
            self.fixture.state["seMotionAttempts"][self.records[1]["actionId"]] = self.records[1]


if __name__ == "__main__": unittest.main()
