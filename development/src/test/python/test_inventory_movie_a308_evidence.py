"""Exercise the full LP Inventory ledger with a308's intact producer and mock transport."""

from copy import deepcopy
from hashlib import sha256
import json
import os
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
from threading import Event, RLock
import unittest
from unittest.mock import patch
from zipfile import ZipFile

from collect_inventory_attempt import collect
from inventory_movie_evidence import (
    JOURNAL_EXECUTORS, PHOTO_ARCHIVE_SHA, PHOTO_PLAN_ARCHIVE_SHA, REGIONAL_PHOTO_ARCHIVE_SHA, ROUTE, WORLD_EVENTS,
)
from test_collect_inventory_attempt import InventoryFixture, SCENARIO_SHA, digest, read, write
from test_inventory_movie_evidence import CELL, SWF, movie


SELECTED = "apple-selected-while-paused"


def emit(archive, scenario, output, contradiction=None):
    if digest(archive) not in JOURNAL_EXECUTORS or digest(scenario) != SCENARIO_SHA:
        raise ValueError("Expected an exact journal-enabled portable and 32-step LP Inventory scenario")
    sys.path[0:0] = [str(archive), str(archive) + "/tests"]
    from skyrim_autotest import inventory_movie, runner, scenarios, se_gameplay, skyui_navigation
    from skyrim_autotest.restart_budget import step_identity
    from skyrim_autotest.scenario_evidence import StepReceipt
    from test_inventory_actions import transition_sample
    from test_skyui_navigation import sky_sample

    class Session:
        log = runner.Session.log
        tool = runner.Session.tool

        def __init__(self, fixture):
            self.dir, self.state, self.lock = fixture.root, fixture.state, RLock()
            self.heartbeat_failed = Event()

        def save(self):
            pass

    class Transport:
        def __init__(self):
            self.sample = 0
            self.generation = 0
            self.opened = self.selected = False
            self.apples = 1
            self.events = []

        def sample_menu(self, arguments):
            self.sample += 1
            if "itemFormId" in arguments:
                raw = sky_sample(self.sample, selected=1 if self.selected else None, count=self.apples)
                nav = raw["inventory"].pop("navigation")
                if arguments.get("navigation") is True:
                    nav.update(category={"index": 2, "flag": 32, "count": 1,
                                         "entries": [{"index": 2, "flag": 32, "selectable": True}]},
                               selectedOrdinal=0 if self.selected else None, rows=[nav["rows"][1]])
                    raw["inventory"]["navigation"] = nav
            else:
                raw = transition_sample(self.sample, self.opened)
            raw["assetIdentity"] = movie(self.sample, self.opened)["providerObservation"]["assetIdentity"]
            return raw

        def menu_event(self, opening):
            self.events.append({"seq": len(self.events) + 1, "frame": 421, "topic": "menu",
                                "data": {"name": "InventoryMenu", "opening": opening}})

        def native_input(self, arguments):
            action = arguments["action"]
            contract = se_gameplay.INPUT_CONTRACT
            if action == "status":
                return {"contract": contract, "ready": True, "held": []}
            keys = (23, 15, *skyui_navigation.SCANCODES.values())
            if action == "capabilities":
                return {"contract": contract, "capabilities": {"keyboard": {
                    "version": 1, "available": True, "ready": True, "injection": "Skyrim.BSInputEventQueue",
                    "encoding": "DirectInputScanCode", "actions": ["tapUi"],
                    "keys": [{"scancode": key, "engineDevice": "keyboard"} for key in keys]}}}
            if action != "tapUi":
                raise AssertionError(f"Unexpected input request: {arguments}")
            key = arguments["key"]
            if key in (23, 15):
                self.opened = key == 23
                self.menu_event(self.opened)
            elif key == skyui_navigation.SCANCODES["down"]:
                self.selected = True
            elif key == skyui_navigation.SCANCODES["accept"] and self.selected and self.apples == 1:
                self.apples -= 1
                if contradiction == "consume":
                    self.menu_event(False)
                    self.menu_event(True)
            else:
                raise AssertionError(f"Unexpected Inventory scancode: {key}")
            self.generation += 1
            edge = {"generation": self.generation, "accepted": True, "pending": False,
                    "owner": arguments["owner"], "scancode": key}
            return {"contract": contract, "action": "tapUi", "scancode": key,
                    "down": edge, "up": {**edge, "released": True}}

        def request(self, port, route, arguments=None, timeout=None):
            if route == "api/health":
                return {"pid": 42}
            if route == "api/tool/inspect" and arguments == {"kind": "scene"}:
                return {"playerLoaded": True, "cell": {"editorId": "QASmoke", "formId": CELL}}
            if route == "api/tool/menu" and arguments.get("action") == "list":
                return {"openMenus": [], "menuStates": [], "messageBoxOpen": False}
            if route.startswith("api/events?since="):
                return {"headSeq": len(self.events), "events": self.events[int(route.split("=")[1]):]}
            if route == "api/tool/inventory_menu" and arguments.get("assetIdentity") is True:
                return self.sample_menu(arguments)
            if route == "api/tool/input":
                return self.native_input(arguments)
            raise AssertionError(f"Unexpected native request: {route} {arguments}")

    native = Transport()

    def prepare(session, fixture):
        state = session.state
        state.update(configuration={"game_edition": "se", "inventory_movie": {"sha256": SWF}},
                     seInventoryActions={}, game=fixture.game, gameplayBootstrap={"completed": True},
                     testProfile="synthetic-profile", port=8920, ownedWorldGeneration=3,
                     initialWorldTransition={"worldGeneration": 3, "completed": True, "afterGame": fixture.game,
                                             "cursor": 0, "scene": {"cell": {"formId": CELL}}})
        initial = session.tool("inventory_menu", {"assetIdentity": True})
        admission = {"runId": state["id"], "stage": "before-scenario", "outcome": "schema-compatible",
                     "game": fixture.game, "port": state["port"], "worldGeneration": 3, "assetObservation": initial,
                     "inventoryMovie": inventory_movie.validate(initial, SWF)}
        state["inventoryEquipmentCapability"] = admission
        session.log("inventory-equipment-capability", **admission)
        write(output / "result.json", {"id": state["id"], "inventoryEquipmentCapability": admission})
        sources = output / "executor-source"
        sources.mkdir()
        hashes = state["executorHashes"] = {}
        with ZipFile(archive) as zipped:
            for member in zipped.namelist():
                source = Path(member)
                if source.parent.as_posix() == "skyrim_autotest" and source.suffix in (".py", ".h", ".json"):
                    raw = zipped.read(member)
                    (sources / source.name).write_bytes(raw)
                    hashes[source.name] = sha256(raw).hexdigest()

    def produce(fixture, index, step, response, extras):
        session = Session(fixture)
        with patch.object(runner, "request", side_effect=native.request), patch.object(runner.native, "alive", return_value=True):
            if index == 0:
                # The fixture is still being built, so bind its original identity here.
                prepare(session, fixture)
            with StepReceipt(session, step_identity("steps", index, step), step) as receipt:
                receipt.attempt = 1
                if contradiction == "between" and step["name"] == SELECTED:
                    native.menu_event(False)
                    native.menu_event(True)
                if inventory_movie.input_action(step) or step["name"] == SELECTED:
                    response = session.tool(step["tool"], step["args"])
                else:
                    for row in extras:
                        session.log(row["kind"], **{key: value for key, value in row.items() if key != "kind"})
                    session.log("tool", tool=step["tool"], args=step["args"], result=response)
                if not all(scenarios.check(response, rule) for rule in step.get("assert", [])):
                    raise AssertionError(f"Synthetic response fails the original assertion: {step['name']}")
                receipt.received(response)
                receipt.complete(response, asserted=bool(step.get("assert")))
        fixture.state["checks"].append({"name": step["name"], "result": "passed" if step.get("assert") else "observed",
                                        "observation": response})

    fixture = InventoryFixture(output, read(scenario), produce)
    fixture.scenario_path.write_bytes(scenario.read_bytes())
    fixture.state["scenarioHash"] = SCENARIO_SHA
    fixture.save()


class InventoryModernArchiveTests(unittest.TestCase):
    @unittest.skipUnless(os.environ.get("LP_INVENTORY_REGIONAL_ARCHIVE") and os.environ.get("LP_INVENTORY_MOVIE_SCENARIO"),
                         "set the exact regional photo portable and frozen Inventory scenario")
    def test_current_ui_journal_requires_current_owned_load_evidence(self):
        self.check_archive("LP_INVENTORY_REGIONAL_ARCHIVE", REGIONAL_PHOTO_ARCHIVE_SHA)

    @unittest.skipUnless(os.environ.get("LP_INVENTORY_PHOTO_ARCHIVE") and os.environ.get("LP_INVENTORY_MOVIE_SCENARIO"),
                         "set the exact photo archive portable and frozen Inventory scenario")
    def test_photo_archive_ui_journal_requires_current_owned_load_evidence(self):
        self.check_archive("LP_INVENTORY_PHOTO_ARCHIVE", PHOTO_ARCHIVE_SHA)

    @unittest.skipUnless(os.environ.get("LP_INVENTORY_PHOTO_PLAN_ARCHIVE") and os.environ.get("LP_INVENTORY_MOVIE_SCENARIO"),
                         "set the exact photo plan portable and frozen Inventory scenario")
    def test_photo_plan_archive_ui_journal_requires_current_owned_load_evidence(self):
        self.check_archive("LP_INVENTORY_PHOTO_PLAN_ARCHIVE", PHOTO_PLAN_ARCHIVE_SHA)

    def check_archive(self, variable, archive_sha):
        archive = Path(os.environ[variable]).resolve()
        scenario = Path(os.environ["LP_INVENTORY_MOVIE_SCENARIO"]).resolve()
        self.assertEqual(digest(archive), archive_sha)
        root = Path(self.enterContext(TemporaryDirectory())) / "run"
        result = subprocess.run([sys.executable, "-B", "-X", "utf8", str(Path(__file__).resolve()),
                                 "--emit", str(archive), str(scenario), str(root)],
                                timeout=40, capture_output=True, text=True, encoding="utf-8")
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        pairs = {tag: tuple(next(root.glob("*_" + tag + suffix)) for suffix in (".ess", ".skse"))
                 for tag in ("baseline", "fed")}
        # The live collector must accept the newly produced UI journal and then
        # fail closed on the old fixture's incomplete load/process evidence.
        with self.assertRaisesRegex(ValueError, "Original baseline load archive is unverified"):
            collect(root, root / "scenario.json", pairs, executor_archive=archive)


@unittest.skipUnless(os.environ.get("LP_INVENTORY_JOURNAL_ARCHIVE") and os.environ.get("LP_INVENTORY_MOVIE_SCENARIO"),
                     "set the exact a308 portable and frozen Inventory scenario")
class InventoryMovieA308EvidenceTests(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(TemporaryDirectory())) / "run"
        self.archive = Path(os.environ["LP_INVENTORY_JOURNAL_ARCHIVE"]).resolve()
        self.scenario = Path(os.environ["LP_INVENTORY_MOVIE_SCENARIO"]).resolve()
        self.generate(self.root)
        self.journal = self.root / "steps.jsonl"
        self.original = [json.loads(line) for line in self.journal.read_bytes().splitlines()]
        self.proof = self.collect()

    def generate(self, target, contradiction=None):
        arguments = [sys.executable, "-B", "-X", "utf8", str(Path(__file__).resolve()), "--emit",
                     str(self.archive), str(self.scenario), str(target)]
        if contradiction is not None:
            arguments.append(contradiction)
        result = subprocess.run(arguments, timeout=40, capture_output=True, text=True, encoding="utf-8")
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)

    def collect(self):
        pairs = {tag: tuple(next(self.root.glob("*_" + tag + suffix)) for suffix in (".ess", ".skse"))
                 for tag in ("baseline", "fed")}
        report = collect(self.root, self.root / "scenario.json", pairs, executor_archive=self.archive)
        return report["inventoryMovieEvidence"]

    def replace_journal(self, rows):
        self.journal.write_text("".join(json.dumps(row) + "\n" for row in rows), encoding="utf-8")

    def test_real_producer_binds_observed_ui_input_and_menu_events(self):
        self.assertEqual(self.proof["executorRevision"], JOURNAL_EXECUTORS[digest(self.archive)])
        actions = self.proof["actions"]
        self.assertEqual(tuple(action["action"] for action in actions), ROUTE)
        self.assertEqual([p["scancode"] for action in actions for p in action["pulses"]], [23, 208, 28, 15])
        self.assertEqual([p["generation"] for action in actions for p in action["pulses"]], [1, 2, 3, 4])
        self.assertGreater(actions[2]["sampleWindow"]["sampleCount"], len(actions[2]["sampleIds"]))
        for action, opening in ((actions[0], True), (actions[3], False)):
            self.assertEqual(action["menuEvents"]["status"], "observed-stream")
            self.assertIs(action["menuEvents"]["menuTransitions"][0]["opening"], opening)
        self.assertEqual(self.proof["pausedMenuEvents"][0]["menuTransitions"], [])
        self.assertFalse(self.proof["continuousPauseProven"])

    def test_refuses_wrong_scan_code_missing_input_checkpoint_or_neutral_status(self):
        pulse, = self.proof["actions"][1]["pulses"]
        for defect, reason in (("key", "native pulse differs"), ("checkpoint", "declared native UI pulses"),
                               ("neutral", "neutral native keyboard")):
            with self.subTest(defect=defect):
                rows = deepcopy(self.original)
                if defect == "key":
                    rows[pulse["nativeReplyLine"] - 1]["args"]["key"] = 200
                elif defect == "checkpoint":
                    rows.pop(pulse["checkpointLine"] - 1)
                else:
                    rows[pulse["neutralAfterLine"] - 1]["result"]["held"] = [208]
                self.replace_journal(rows)
                with self.assertRaisesRegex(ValueError, reason):
                    self.collect()

    def test_rejects_off_step_native_tap_in_open_inventory(self):
        rows = deepcopy(self.original)
        steps = read(self.root / "scenario.json")["steps"]
        selected_step = next(index for index, step in enumerate(steps) if step["name"] == SELECTED)
        selected = next(index for index, row in enumerate(rows) if row.get("tool") == "platform"
                        and row.get("scenarioStep", {}).get("index") == selected_step)
        pulse = self.proof["actions"][2]["pulses"][0]
        extra = deepcopy(rows[pulse["nativeReplyLine"] - 1])
        extra["scenarioStep"] = rows[selected]["scenarioStep"]
        rows.insert(selected, extra)
        self.replace_journal(rows)
        with self.assertRaisesRegex(ValueError, "Undeclared native input"):
            self.collect()

    def test_refuses_original_close_and_reopen_despite_consistent_pause_samples(self):
        self.root = self.root.parent / "contradictory-run"
        self.generate(self.root, "consume")
        with self.assertRaisesRegex(ValueError, "menu events contradict"):
            self.collect()

    def test_refuses_original_close_and_reopen_between_inventory_actions(self):
        self.root = self.root.parent / "between-action-run"
        self.generate(self.root, "between")
        with self.assertRaisesRegex(ValueError, "menu events contradict"):
            self.collect()

    def test_refuses_projected_selection_forgery_with_consistent_outer_receipt(self):
        opening = self.proof["actions"][0]
        rows = deepcopy(self.original)
        accepted = rows[opening["acceptedLine"] - 1]
        context = accepted["scenarioStep"]
        reply = accepted["result"]
        before = reply["beforeObservation"]
        self.assertEqual(before["providerObservation"]["inventory"]["selection"], {"status": "closed"})
        before["menu"]["selection"] = {"status": "selected", "formId": "0x00064B2E"}
        marker = rows[opening["pulses"][0]["checkpointLine"] - 1]
        marker["before"] = before

        index, receipt_id = context["index"], context["receiptId"]
        response_path = self.root / f"step-{index:03d}.json"
        receipt_path = self.root / f"scenario-step-steps-{index:03d}-{receipt_id}.receipt.json"
        write(response_path, reply)
        receipt = read(receipt_path)
        receipt["response"]["sha256"] = digest(response_path)
        write(receipt_path, receipt)

        state_path = self.root / "state.json"
        state = read(state_path)
        request = accepted["args"]["request"]
        action = state["seInventoryActions"][request["actionId"]]
        action.update(result=reply, beforeDispatchObservation=before)
        state["checks"][index]["observation"] = reply
        write(state_path, state)
        self.replace_journal(rows)
        with self.assertRaisesRegex(ValueError, "Inventory projection differs from its original native UI item or menu"):
            self.collect()

    def test_missing_event_stream_remains_unavailable_without_claiming_continuous_pause(self):
        self.replace_journal([row for row in self.original if row.get("kind") not in WORLD_EVENTS])
        proof = self.collect()
        self.assertFalse(proof["continuousPauseProven"])
        self.assertTrue(proof["actions"][2]["sampleWindow"]["openAndUiPausedAtAllSamples"])
        for event in (*[action["menuEvents"] for action in proof["actions"]], *proof["pausedMenuEvents"]):
            self.assertEqual(event["status"], "unavailable")
            self.assertFalse(event["continuousPauseProven"])


if __name__ == "__main__":
    if len(sys.argv) in (5, 6) and sys.argv[1] == "--emit":
        emit(*(Path(value).resolve() for value in sys.argv[2:5]), contradiction=sys.argv[5] if len(sys.argv) == 6 else None)
    else:
        unittest.main()
