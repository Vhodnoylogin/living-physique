"""Synthetic custody/phase tests; dummy ESS/SKSE bytes are never game saves.

Regular tests use a controlled receipt emitter and only this repository. Set
LP_INVENTORY_453_PACKET to an exact staged packet to additionally exercise its
unmodified StepReceipt and Session.log producer against the pinned 32 steps and
the optional 46-step potion control.
"""

from copy import deepcopy
from hashlib import sha256
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import threading
import unittest

import build_checkpoint_steps as checkpoints
import collect_inventory_attempt as collector


HERE = Path(__file__).resolve().parent
APPLE = "0x00064B2E"
CONSUME = "consume-exact-selected-apple"
POTION_CONSUME = "consume-exact-selected-potion"
CONSUME_ACTIONS = {CONSUME: ("standalone-apple", APPLE, True, 3),
                   POTION_CONSUME: ("standalone-potion", checkpoints.POTION, False, 5)}
PRODUCER_PINS = {
    "runner.py": "dea0d215cfc80209b4e3d720919692d5d4d6998234531e13c2f20f272fccc599",
    "scenario_evidence.py": "671384320e35a2223ff3d606766573b3265eb42120320772b5319e126051b158",
    "restart_budget.py": "051642ea2365a3c3428cac21e527aaf7cb49daa48c32029eb433137634b72b69",
}
SCENARIO_SHA = "7d5acf045f8dc0c28ca3b69cb3cb4aa7e6566632f77e013b862aeb68e248f6bc"


def read(path):
    return json.loads(path.read_bytes())


def write(path, value):
    path.write_text(json.dumps(value, indent=2, allow_nan=False) + "\n", encoding="utf-8")


def digest(path):
    return sha256(path.read_bytes()).hexdigest()


def declaration(*, potion=False):
    """Compile this repository's public checkpoint declaration for a test fixture."""
    paused = read(HERE.parent / "fixtures/live-acceptance/paused-standalone-apple.steps.json")
    semantic = checkpoints.build(paused, None, None, None, 32, prepare=True, potion_category_flag=8 if potion else None)
    steps = []
    for source in semantic:
        if source["operation"] == "player.read":
            args = {"kind": "living_physique_actor_v1", "actorFormId": "0x00000014", "readSurvivalGlobals": False}
            tool = "inspect"
        else:
            args = {"operation": source["operation"], **source.get("parameters", {})}
            tool = "platform"
        assertions = [{"path": rule["field"].removeprefix("lp."),
                       **{key: value for key, value in rule.items() if key != "field"}}
                      for rule in source.get("assert", [])]
        steps.append({"name": source["name"], "tool": tool, "args": args, "timeout": source["timeout"],
                      **{key: source[key] for key in ("poll", "observe") if key in source}, "assert": assertions})
    return {"schemaVersion": 1, "steps": steps, "cell": "QASmoke", "startMode": "new-game"}


def checkpoint(*, paused=False, meals=0):
    result = {"contract": "living_physique.actor_readback", "schemaVersion": 1, "actorFormId": "0x00000014",
        "session": 8, "available": True, "ready": True, "hasState": True, "admissionActive": True,
        "inventoryOpen": paused, "worldPaused": paused, "nutritionMode": 1, "admittedMeals": meals,
        "pendingReceipts": 0, "cached": {"baseFormId": "0x00000007", "incarnation": 9, "revision": 3,
            "conditions": [0.] * 6, "day": 10., "nutritionDay": 10., "nutritionSource": 1,
            "reserve": meals / 42, "pendingCommands": 0}}
    if meals:
        result["lastAdmittedMeal"] = {"foodFormId": APPLE, "day": 10., "survival": {
            "available": False, "enabled": False, "modeKnown": False, "hunger": 0., "wellFedThreshold": .1}}
    return result


def menu(count, item=APPLE, food=True):
    return {"menu": {"open": True, "worldPaused": True, "pausesGame": True, "sampleId": 12 - count,
        "selection": {"status": "selected", "formId": item}, "worldCellFormId": "0x00032AE7",
        "item": {"formId": item, "ownerFormId": "0x00000014", "food": food, "poison": False,
                 "formType": "ALCH", "count": count}}}


class InventoryFixture:
    """A complete fabricated run: tests transport custody, never engine behavior."""

    def __init__(self, root, scenario=None, producer=None):
        self.root = root
        root.mkdir(exist_ok=True)
        self.scenario_path = root / "scenario.json"
        self.scenario = deepcopy(scenario or declaration())
        write(self.scenario_path, self.scenario)
        self.state = {"id": "synthetic-inventory-run", "gameEdition": "se", "scenario": self.scenario,
                      "scenarioHash": digest(self.scenario_path), "checks": []}
        self.game = {"pid": 42, "birth": 123.5, "path": "synthetic/SkyrimSE.exe"}
        self.pairs, self.saves, self.transitions = {}, {}, {}
        for offset, tag in enumerate(("baseline", "fed"), start=1):
            stem = "Autotest_synthetic_inventory_run_" + tag
            ess, skse = root / (stem + ".ess"), root / (stem + ".skse")
            ess.write_bytes(b"TESV_SAVEGAME\x00explicit synthetic fixture " + tag.encode())
            skse.write_bytes(b"SKSE explicit synthetic fixture " + tag.encode())
            self.pairs[tag] = ess, skse
            save = {"completed": True, "ownedByAttempt": True, "stem": stem,
                    "essSha256": digest(ess), "skseSha256": digest(skse)}
            self.saves[tag] = {"save": save}
            self.transitions[tag] = {"completed": True, "saveTag": tag, "beforeGame": self.game,
                "afterGame": self.game, "worldGeneration": 3 + offset,
                "events": [{"topic": "lifecycle", "data": {"event": phase}}
                           for phase in ("preLoadGame", "postLoadGame")],
                "loadIntent": {"saveTag": tag, "game": self.game, "stem": stem,
                    "requestAttempted": True, "acknowledged": True, "receipt": {"queued": True, "name": stem},
                    "files": {ext: {"sha256": save[ext + "Sha256"]} for ext in ("ess", "skse")}}}
        self.state["ownedLoadHistory"] = list(self.transitions.values())
        self.input = {"device": "keyboard", "action": "tapUi", "key": 28,
                      "owner": "autotest-" + self.state["id"], "durationMs": 50}
        edge = {"owner": self.input["owner"], "scancode": 28, "generation": 7, "accepted": True, "pending": False}
        self.input_receipt = {"contract": {"name": "devbench.input", "version": {"major": 2, "minor": 0}},
            "action": "tapUi", "scancode": 28, "down": edge, "up": {**edge, "released": True}, "stalled": False}
        self.responses = {step["name"]: self.response(step) for step in self.scenario["steps"]}
        self.state["seInventoryActions"] = {}
        for name, (action, _, _, world) in CONSUME_ACTIONS.items():
            if name not in self.responses:
                continue
            consume = self.responses[name]
            request = next(step["args"]["request"] for step in self.scenario["steps"] if step["name"] == name)
            self.state["seInventoryActions"][action] = {"request": request, "status": "completed",
                "inputState": "acknowledged", "keyboardNeutral": True, "game": self.game, "worldGeneration": world,
                "input": self.input, "inputReceipt": self.input_receipt,
                "beforeDispatchObservation": consume["beforeObservation"], "result": consume}
        self.journal, self.receipts = [], {}
        for index, step in enumerate(self.scenario["steps"]):
            extras = []
            if step["name"] in CONSUME_ACTIONS:
                extras.append({"kind": "tool", "tool": "input", "args": self.input, "result": self.input_receipt})
            if step["name"] in ("baseline-load", "fed-load"):
                tag = step["args"]["request"]["saveTag"]
                extras.append({"kind": "owned-load-completed", "runId": self.state["id"], "transition": self.transitions[tag]})
            if producer:
                producer(self, index, step, self.responses[step["name"]], extras)
            else:
                self.emit(index, step, self.responses[step["name"]], extras)
        if producer:
            self.journal = [json.loads(line) for line in (root / "steps.jsonl").read_text(encoding="utf-8").splitlines()]
        self.save()

    def response(self, step):
        name = step["name"]
        if step["tool"] == "inspect":
            meals = int(name in ("lp-committed-paused-apple", "fed-lp-before-save"))
            result = checkpoint(paused=name in ("lp-before-paused-apple", "lp-committed-paused-apple"), meals=meals)
            for offset, tag in enumerate(("baseline", "fed"), start=1):
                if name in (tag + "-lp-restored", tag + "-lp-after-morph"):
                    result["session"], result["cached"]["incarnation"] = 8 + offset, 9 + offset
            if name in ("lp-before-paused-potion", "lp-after-paused-potion", "lp-after-potion-closed"):
                result["inventoryOpen"] = result["worldPaused"] = name != "lp-after-potion-closed"
                result["session"], result["cached"]["incarnation"], result["cached"]["reserve"] = 10, 11, 1 / 42
            return result
        if name.startswith("scene-"):
            return {"world": {"ready": True}, "scene": {"playerLoaded": True, "cell": {"formId": "0x00032AE7"},
                    "position": [0., 0., 0.], "daysPassed": 10.}}
        if name in CONSUME_ACTIONS:
            _, item, food, _ = CONSUME_ACTIONS[name]
            return {"gameplay": {"completed": True}, "inventory": {"consumed": True, "itemFormId": item,
                "beforeCount": 1, "afterCount": 0, "quantityDeltaItems": -1, "open": True, "paused": True,
                "activation": "skyui-pc-enter"}, "beforeObservation": menu(1, item, food), "afterObservation": menu(0, item, food),
                "inputReceipt": self.input_receipt}
        for tag in ("baseline", "fed"):
            if name in (tag + "-save", tag + "-owned-pair"):
                return deepcopy(self.saves[tag])
            if name in (tag + "-load", tag + "-loaded-lifecycle"):
                return {"lifecycle": {"worldReady": True, "pidChanged": False, "generationChanged": True,
                    "oldReferenceTagsInvalidated": True, "worldGeneration": self.transitions[tag]["worldGeneration"]}}
        # Other declared checks are retained with satisfying controlled values.
        result = {}
        for rule in step.get("assert", []):
            value = rule.get("equals", 0.)
            target = result
            fields = rule["path"].split(".")
            for field in fields[:-1]:
                target = target.setdefault(field, {})
            target[fields[-1]] = value
        return result

    def emit(self, index, step, response, extras):
        receipt_id = f"{index + 1:032x}"
        context = {"receiptId": receipt_id, "section": "steps", "index": index, "requestAttempt": 1}
        status = "passed" if step.get("assert") else "observed"
        response_path = self.root / f"step-{index:03d}.json"
        write(response_path, response)
        self.journal.extend({**deepcopy(row), "scenarioStep": context} for row in extras)
        self.journal.append({"kind": "tool", "tool": step["tool"], "args": deepcopy(step["args"]),
                             "result": deepcopy(response), "scenarioStep": context})
        receipt = {"contract": "scenario-step-receipt/1", "schemaVersion": 1, "receiptId": receipt_id,
            "runId": self.state["id"], "step": {"section": "steps", "index": index, "name": step["name"],
                "argsSha256": sha256(collector.canonical(step["args"])).hexdigest()},
            "stepSha256": sha256(collector.canonical(step)).hexdigest(), "tool": step["tool"], "status": status,
            "requestAttempts": 1, "response": {"file": response_path.name, "sha256": digest(response_path)}}
        path = self.root / f"scenario-step-steps-{index:03d}-{receipt_id}.receipt.json"
        write(path, receipt)
        self.receipts[step["name"]] = path
        self.state["checks"].append({"name": step["name"], "result": status, "observation": deepcopy(response)})

    def save(self):
        write(self.root / "state.json", self.state)
        (self.root / "steps.jsonl").write_text("".join(json.dumps(row) + "\n" for row in self.journal), encoding="utf-8")

    def replace_response(self, name, response):
        """Relink all copies so negative tests challenge semantics, not a stale hash."""
        self.responses[name] = response
        index = next(i for i, step in enumerate(self.scenario["steps"]) if step["name"] == name)
        path = self.root / f"step-{index:03d}.json"
        write(path, response)
        receipt_path = self.receipts[name]
        receipt = read(receipt_path)
        receipt["response"]["sha256"] = digest(path)
        write(receipt_path, receipt)
        next(row for row in self.state["checks"] if row["name"] == name)["observation"] = deepcopy(response)
        for row in self.journal:
            if row.get("kind") == "tool" and row.get("tool") == self.scenario["steps"][index]["tool"] and row["scenarioStep"]["index"] == index:
                row["result"] = deepcopy(response)
        if name in CONSUME_ACTIONS:
            action = self.state["seInventoryActions"][CONSUME_ACTIONS[name][0]]
            action["result"] = deepcopy(response)
            action["beforeDispatchObservation"] = deepcopy(response["beforeObservation"])
        self.save()

    def collect(self):
        return collector.collect(self.root, self.scenario_path, self.pairs)


def emit_with_pinned_producer(packet, output):
    """Run only exact receipt/logger Python, with fabricated engine/tool replies."""
    package = packet / "executor/skyrim_autotest"
    for name, expected in PRODUCER_PINS.items():
        if digest(package / name) != expected:
            raise ValueError("Not the exact 453bdaf producer: " + name)
    original = packet / "inventory.scenario.json"
    if digest(original) != SCENARIO_SHA or read(original) != declaration():
        raise ValueError("Not the full pinned 32-step standalone subject")
    sys.path.insert(0, str(packet / "executor"))
    from skyrim_autotest import runner, scenarios
    from skyrim_autotest.restart_budget import step_identity
    from skyrim_autotest.scenario_evidence import StepReceipt
    scenario = read(original)
    scenarios.validate(scenario)

    def produce(fixture, index, step, response, extras):
        # Avoid Session construction/native discovery. Exercise the production
        # logging method itself, its ContextVar and atomic receipt file writer.
        session = type("SyntheticSession", (), {})()
        session.dir, session.state, session.lock = fixture.root, fixture.state, threading.RLock()
        with StepReceipt(session, step_identity("steps", index, step), step) as receipt:
            receipt.attempt = 1
            for row in extras:
                runner.Session.log(session, row["kind"], **{key: value for key, value in row.items() if key != "kind"})
            for rule in step.get("assert", []):
                if not scenarios.check(response, rule):
                    raise AssertionError("Synthetic reply does not satisfy pinned assertion: " + step["name"] + ":" + rule["path"])
            runner.Session.log(session, "tool", tool=step["tool"], args=step["args"], result=response)
            receipt.received(response)
            receipt.complete(response, bool(step.get("assert")))
            fixture.receipts[step["name"]] = fixture.root / (receipt.name + ".receipt.json")
        fixture.state["checks"].append({"name": step["name"], "result": "passed" if step.get("assert") else "observed",
                                         "observation": deepcopy(response)})

    fixture = InventoryFixture(output, scenario, produce)
    report = fixture.collect()
    extended = declaration(potion=True)
    scenarios.validate(extended)
    control = InventoryFixture(output / "potion", extended, produce).collect()
    print(json.dumps({"synthetic": True, "actualGame": False, "observations": len(report["observations"]),
                      "controlObservations": len(control["observations"]), "nonfoodControl": control["nonfoodControl"],
                      "receiptProducer": PRODUCER_PINS, "scenarioSha256": SCENARIO_SHA}))


class InventoryAttemptTests(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.fixture = InventoryFixture(self.root)

    def test_full_generated_subject_collects_originals_without_modifying_them(self):
        before = {path.name: path.read_bytes() for path in self.root.iterdir() if path.is_file()}
        report = self.fixture.collect()
        self.assertEqual(report["contract"], "living_physique.inventory_attempt/1")
        self.assertEqual(len(report["observations"]), 32)
        self.assertEqual(set(report["saves"]), {"baseline", "fed"})
        self.assertLess(report["observations"]["lp-before-paused-apple"]["line"], report["nativeUiTapLine"])
        self.assertEqual(before, {path.name: path.read_bytes() for path in self.root.iterdir() if path.is_file()})

    def test_nonfood_control_after_fed_restore_consumes_once_without_nutrition(self):
        extended = declaration(potion=True)
        self.assertEqual(extended["steps"][:32], self.fixture.scenario["steps"])
        report = InventoryFixture(self.root / "control", extended).collect()
        proof = report["nonfoodControl"]
        self.assertEqual(len(report["observations"]), 46)
        self.assertEqual(proof["itemFormId"], checkpoints.POTION)
        self.assertGreater(proof["nativeUiTapLine"], report["saves"]["fed"]["line"])
        self.assertEqual(proof["reserveBefore"], proof["reserveWhilePausedAfter"])
        self.assertEqual(proof["reserveAfterClose"], 1 / 42)
        self.assertEqual(proof["admittedMealsAfterClose"], 0)

    def test_nonfood_control_rejects_reserve_credit_and_late_admission(self):
        fixture = InventoryFixture(self.root / "control", declaration(potion=True))
        for label, changes, expected in (
            ("lp-after-paused-potion", {"reserve": 2 / 42}, "changed reserve"),
            ("lp-after-potion-closed", {"reserve": 2 / 42}, "added reserve"),
            ("lp-after-potion-closed", {"admittedMeals": 1}, "food-free session"),
        ):
            with self.subTest(label=label, changes=changes):
                original = deepcopy(fixture.responses[label])
                changed = deepcopy(original)
                if "reserve" in changes:
                    changed["cached"].update(changes)
                else:
                    changed.update(changes)
                fixture.replace_response(label, changed)
                with self.assertRaisesRegex(ValueError, expected):
                    fixture.collect()
                fixture.replace_response(label, original)

    def test_nonfood_control_rejects_wrong_classification_or_pre_reload_action(self):
        fixture = InventoryFixture(self.root / "control", declaration(potion=True))
        original = deepcopy(fixture.responses[POTION_CONSUME])
        changed = deepcopy(original)
        changed["beforeObservation"]["menu"]["item"]["food"] = True
        fixture.replace_response(POTION_CONSUME, changed)
        with self.assertRaisesRegex(ValueError, "consumed potion and pause"):
            fixture.collect()
        fixture.replace_response(POTION_CONSUME, original)
        fixture.state["seInventoryActions"]["standalone-potion"]["worldGeneration"] = 3
        fixture.save()
        with self.assertRaisesRegex(ValueError, "restored actor and food-free session"):
            fixture.collect()

    def test_accepted_poll_reply_must_match_the_receipts_final_attempt(self):
        path = self.fixture.receipts["lp-before-paused-apple"]
        receipt = read(path)
        receipt["requestAttempts"] = 2
        write(path, receipt)
        with self.assertRaisesRegex(ValueError, "accepted journal row"):
            self.fixture.collect()
        row = next(row for row in self.fixture.journal if row["scenarioStep"]["receiptId"] == receipt["receiptId"])
        rejected = deepcopy(row)
        rejected["result"]["ready"] = False
        self.fixture.journal.insert(self.fixture.journal.index(row), rejected)
        row["scenarioStep"]["requestAttempt"] = 2
        self.fixture.save()
        self.assertEqual(len(self.fixture.collect()["observations"]), 32)

    def test_duplicate_native_tap_or_execution_receipt_is_not_one_consumption(self):
        tap = next(row for row in self.fixture.journal if row.get("tool") == "input")
        self.fixture.journal.insert(self.fixture.journal.index(tap), deepcopy(tap))
        self.fixture.save()
        with self.assertRaisesRegex(ValueError, "unique native UI tap"):
            self.fixture.collect()
        self.fixture.journal.remove(tap)
        self.fixture.save()
        original = self.fixture.receipts[CONSUME]
        receipt = read(original)
        receipt["receiptId"] = "f" * 32
        # Preserve the prefix regardless of the consume step's current index.
        prefix = original.name.rsplit("-", 1)[0]
        write(self.root / (prefix + "-" + receipt["receiptId"] + ".receipt.json"), receipt)
        with self.assertRaisesRegex(ValueError, "one execution receipt"):
            self.fixture.collect()

    def test_foreign_run_receipt_cannot_be_relabelled_as_this_attempt(self):
        path = self.fixture.receipts[CONSUME]
        receipt = read(path)
        receipt["runId"] = "another-attempt"
        write(path, receipt)
        with self.assertRaisesRegex(ValueError, "foreign execution receipt"):
            self.fixture.collect()

    def test_duplicate_tap_cannot_hide_under_a_different_attempt_number(self):
        tap = deepcopy(next(row for row in self.fixture.journal if row.get("tool") == "input"))
        tap["scenarioStep"]["requestAttempt"] = 2
        self.fixture.journal.insert(0, tap)
        self.fixture.save()
        with self.assertRaisesRegex(ValueError, "unique native UI tap"):
            self.fixture.collect()

    def test_foreign_save_with_same_name_and_header_does_not_match_owned_bytes(self):
        foreign = self.root / "foreign"
        foreign.mkdir()
        ess, skse = self.fixture.pairs["baseline"]
        other = foreign / ess.name
        other.write_bytes(b"TESV_SAVEGAME valid header but different foreign contents")
        self.fixture.pairs["baseline"] = other, skse
        with self.assertRaisesRegex(ValueError, "Save pair bytes differ"):
            self.fixture.collect()

    def test_open_inventory_with_unpaused_lp_cannot_pass_with_relinked_hashes(self):
        result = deepcopy(self.fixture.responses["lp-committed-paused-apple"])
        result["worldPaused"] = False
        self.fixture.replace_response("lp-committed-paused-apple", result)
        with self.assertRaisesRegex(ValueError, "consistent Inventory and world pause"):
            self.fixture.collect()

    def test_native_inventory_item_and_pause_must_agree_with_summary(self):
        original = deepcopy(self.fixture.responses[CONSUME])
        cases = (("beforeObservation", "worldPaused", False), ("beforeObservation", "ownerFormId", "0x00000015"),
                 ("beforeObservation", "food", False), ("beforeObservation", "count", 2),
                 ("afterObservation", "worldPaused", False), ("afterObservation", "count", 1))
        for side, field, value in cases:
            with self.subTest(side=side, field=field):
                result = deepcopy(original)
                target = result[side]["menu"]
                if field != "worldPaused":
                    target = target["item"]
                target[field] = value
                self.fixture.replace_response(CONSUME, result)
                with self.assertRaisesRegex(ValueError, "Native Inventory observation"):
                    self.fixture.collect()

    def test_native_tap_and_load_completion_cannot_appear_after_accepted_reply(self):
        for kind in ("tool", "owned-load-completed"):
            with self.subTest(kind=kind):
                journal = deepcopy(self.fixture.journal)
                row = next(row for row in self.fixture.journal if row.get("kind") == kind and
                           (kind != "tool" or row.get("tool") == "input"))
                self.fixture.journal.remove(row)
                index = next(i for i, item in enumerate(self.fixture.journal) if item.get("tool") == "platform" and
                             item["scenarioStep"] == row["scenarioStep"])
                self.fixture.journal.insert(index + 1, row)
                self.fixture.save()
                with self.assertRaisesRegex(ValueError, "unique native UI tap|same-world journal binding"):
                    self.fixture.collect()
                self.fixture.journal = journal
                self.fixture.save()

    @unittest.skipUnless(os.environ.get("LP_INVENTORY_453_PACKET"), "optional exact 453bdaf staged producer")
    def test_exact_staged_stepreceipt_and_production_journal_collect_base_and_control(self):
        output = self.root / "real-producer-synthetic-replies"
        command = [sys.executable, "-B", "-X", "utf8", str(Path(__file__).resolve()), "--emit453",
                   os.environ["LP_INVENTORY_453_PACKET"], str(output)]
        result = subprocess.run(command, capture_output=True, text=True, encoding="utf-8", timeout=30)
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        report = json.loads(result.stdout)
        self.assertEqual(report["observations"], 32)
        self.assertEqual(report["controlObservations"], 46)
        self.assertEqual(report["nonfoodControl"]["admittedMealsAfterClose"], 0)
        self.assertTrue(report["synthetic"])
        self.assertFalse(report["actualGame"])


if __name__ == "__main__":
    if len(sys.argv) == 4 and sys.argv[1] == "--emit453":
        emit_with_pinned_producer(Path(sys.argv[2]).resolve(), Path(sys.argv[3]).resolve())
    else:
        unittest.main()
