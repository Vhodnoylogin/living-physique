"""Replay startup evidence emitted by the reviewed executor over a synthetic transport."""

from copy import deepcopy
from hashlib import sha256
import json
import os
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest

from inventory_movie_evidence import JOURNAL_EXECUTORS, TAGGED_LIFECYCLE_ARCHIVES
from inventory_runtime_evidence import QASMOKE, verify_runtime_saves, verify_runtime_startup


SOURCE_PROFILE = "Synthetic LP Inventory Profile"


# Only the native transport, elapsed time and process ownership are simulated.
# The archive runs the real startup, world tracker, tool and journal producers.
PRODUCE = """
from copy import deepcopy
import json
from pathlib import Path
import sys
from threading import Event, RLock
from unittest.mock import patch

sys.path.insert(0, sys.argv[1])
from skyrim_autotest import bootstrap, runner, startup_ui
from skyrim_autotest.config import configure, template
from skyrim_autotest.platform import Backend

directory = Path(sys.argv[2])
profile = sys.argv[3]
declared = template('se')
declared.update(runtime='runtime', se_new_game_ui=True)
declared['inspect_dependencies'] = {'living_physique_actor_v1': {
    'inputSchemaSha256': 'a'*64,
    'modules': {'DevBench.dll': 'b'*64, 'LivingPhysique.dll': 'c'*64, 'LivingPhysiqueReadbackSE.dll': 'd'*64},
    'probe': {'args': {'actorFormId': '0x00000014'}, 'equals': {'actorFormId': '0x00000014'}},
}}
configuration = configure(declared, base=directory)
scenario = {'startMode': 'new-game', 'cell': 'QASmoke'}


class Clock:
    now = 100.0

    def monotonic(self):
        return self.now

    def sleep(self, seconds):
        self.now += seconds


class Session:
    capture_probe_cursor = runner.Session.capture_probe_cursor
    log = runner.Session.log
    tool = runner.Session.tool

    def __init__(self):
        game = {'pid': 42, 'birth': 1000, 'path': str(Path(configuration['game']) / 'SkyrimSE.exe')}
        self.dir, self.lock, self.heartbeat_failed = directory, RLock(), Event()
        self.state = {'id': 'synthetic-lp-inventory', 'game': game, 'port': 8934, 'scenario': scenario,
                      'configuration': configuration, 'testProfileName': 'Autotest-synthetic-lp-inventory',
                      'preflight': {'gameEdition': 'se', 'profile': profile},
                      'seStartupAdmission': {'completed': True, 'game': game, 'cursor': 41},
                      'readinessApi': {'contract': 'official-menu-blockedBy'}}

    def phase(self, phase, budget):
        self.state['phase'] = phase

    def save(self):
        pass

    def wait_task_queue(self):
        pass


class Transport:
    def __init__(self):
        self.events = []
        self.event('menu', name='Main Menu', opening=True)
        self.state = 'Main'
        self.entries = [{'index': 0, 'text': '$CONTINUE', 'disabled': True},
                        {'index': 1, 'text': '$NEW', 'disabled': False}]
        self.selected = None

    def event(self, topic, **data):
        self.events.append({'seq': 41 + len(self.events), 'frame': 20, 'topic': topic, 'data': data})

    def gfx(self, args):
        operation = args['path'].removeprefix(startup_ui.MOVIE)
        if args['op'] == 'get':
            values = {'.strCurrentState': self.state, '.MainList.entryList.length': len(self.entries),
                      '.MainList.entryList': self.entries, '.MainList.selectedEntry': self.selected}
            return {'ok': True, 'truncated': False, 'value': values[operation]}
        if args['op'] == 'set' and operation == '.MainList.selectedIndex':
            self.selected = self.entries[args['value']]
        elif operation == '.MainList.onItemPress' and self.selected == self.entries[1]:
            self.state = 'MainConfirm'
        elif operation == '.onAcceptPress' and self.state == 'MainConfirm':
            self.state = 'World'
            self.event('menu', name='Main Menu', opening=False)
            self.event('menu', name='Loading Menu', opening=True)
            self.event('lifecycle', event='newGame')
            self.event('scene.cellLoaded', cell='QASmoke')
            self.event('menu', name='Loading Menu', opening=False)
        else:
            raise AssertionError(args)
        return {'ok': True}

    def request(self, port, route, args=None, **kwargs):
        if route == 'ping':
            return {'ok': True, 'profile': 'Autotest-synthetic-lp-inventory', 'game': 'SkyrimSE',
                    'modsPath': configuration['mods'], 'overwrite': configuration['overwrite']}
        if route == 'api/health':
            return {'ok': True, 'pid': 42, 'frame': 10, 'port': port, 'exe': 'SkyrimSE.exe', 'vr': False}
        if route == 'api/events' or route.startswith('api/events?since='):
            since = int(route.split('=')[1]) if '=' in route else 0
            return {'headSeq': self.events[-1]['seq'], 'events': [e for e in self.events if e['seq'] > since]}
        if route == 'api/tool/gfx':
            return deepcopy(self.gfx(args))
        if route == 'api/tool/inspect' and args == {'kind': 'scene'} and self.state == 'World':
            return {'playerLoaded': True, 'cell': {'editorId': 'QASmoke', 'formId': '0x00032AE7'}}
        if route == 'api/tool/menu' and args == {'action': 'list'} and self.state == 'World':
            return {'openMenus': [], 'messageBoxOpen': False, 'blockedBy': []}
        raise AssertionError((route, args, self.state))


session, transport, clock = Session(), Transport(), Clock()
with patch.object(runner, 'request', side_effect=transport.request), \
     patch.object(runner.native, 'alive', return_value=True), \
     patch.object(bootstrap.time, 'monotonic', clock.monotonic), \
     patch.object(bootstrap.time, 'sleep', clock.sleep):
    session.log('mo2-ping', result=runner.request(configuration['bridge_port'], 'ping'))
    bootstrap.prepare_gameplay(session, scenario)
    transport.event('menu', name='HUD Menu', opening=True)
    Backend(session, clock.monotonic()+20).guard_world()

rows = [json.loads(line) for line in (directory / 'steps.jsonl').read_text(encoding='utf-8').splitlines()]
print(json.dumps({'state': session.state, 'scenario': scenario, 'rows': list(enumerate(rows, 1)), 'declared': declared}))
"""


class RuntimeStartupEvidenceTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        archive = os.environ.get("LP_INVENTORY_CURRENT_ARCHIVE")
        if not archive:
            raise unittest.SkipTest("Set LP_INVENTORY_CURRENT_ARCHIVE to the exact reviewed portable archive")
        archive = Path(archive).resolve()
        cls.archive = archive.read_bytes()
        pin = sha256(cls.archive).hexdigest()
        if pin not in JOURNAL_EXECUTORS:
            raise ValueError("Expected a reviewed journal-enabled portable archive")
        cls.tagged = pin in TAGGED_LIFECYCLE_ARCHIVES
        directory = TemporaryDirectory(prefix="lp-synthetic-inventory-startup-")
        cls.addClassCleanup(directory.cleanup)
        cls.directory = Path(directory.name)
        result = subprocess.run([sys.executable, "-I", "-B", "-X", "utf8", "-c", PRODUCE,
                                 str(archive), str(cls.directory), SOURCE_PROFILE],
                                capture_output=True, encoding="utf-8", timeout=20)
        if result.returncode:
            raise RuntimeError(result.stderr)
        cls.fixture = json.loads(result.stdout)

    def setUp(self):
        data = deepcopy(self.fixture)
        self.state, self.scenario, self.rows = data["state"], data["scenario"], data["rows"]
        self.approved = {"configuration": data["declared"], "directory": self.directory}

    def rows_of_kind(self, kind):
        return [(line, row) for line, row in self.rows if row["kind"] == kind]

    def verify(self):
        return verify_runtime_startup(self.state, self.scenario, self.rows, len(self.rows) + 1,
                                      self.approved, SOURCE_PROFILE, self.archive, tagged=self.tagged)

    def test_native_new_game_and_original_completion_survive_later_cursor_progress(self):
        initial_line, completion = self.rows_of_kind("initial-world-completed")[0]
        self.assertGreater(self.state["initialWorldTransition"]["cursor"], completion["transition"]["cursor"])
        proof = self.verify()
        self.assertEqual(proof["initialWorldLine"], initial_line)
        self.assertEqual(proof["sourceProfile"], SOURCE_PROFILE)
        self.assertEqual(proof["worldGeneration"], 1)
        self.assertEqual(proof["cell"]["formId"], "0x00032AE7")
        self.assertEqual(proof["fixtureRoute"]["transport"], "already-in-fixture")
        self.assertEqual([call["operation"] for call in proof["nativeCalls"]], ["select-new", "confirm-new"])
        self.assertEqual(proof["expectedModules"]["devbench.dll"], "b"*64)
        self.assertTrue(proof["originalLifecycleLines"])
        self.assertLess(max(proof["originalLifecycleLines"]), initial_line)

    def test_rejects_original_lifecycle_cursor_gap(self):
        _, row = self.rows_of_kind("owned-save-lifecycle-envelope")[0]
        row["cursorRequested"] += 1
        with self.assertRaisesRegex(ValueError, "cursor gap"):
            self.verify()

    def test_rejects_envelope_tag_for_a_different_world_transition(self):
        _, row = self.rows_of_kind("owned-save-lifecycle-envelope")[0]
        row["transitionKey"] = "ownedLoadTransition"
        with self.assertRaisesRegex(ValueError, "cursor gap|do not corroborate"):
            self.verify()

    def test_rejects_different_active_mo2_profile(self):
        self.rows_of_kind("mo2-ping")[0][1]["result"]["profile"] = "Unrelated profile"
        with self.assertRaisesRegex(ValueError, "Original MO2 session differs"):
            self.verify()

    def test_rejects_new_game_health_from_another_process(self):
        self.rows_of_kind("new-game-request")[0][1]["before"]["pid"] += 1
        with self.assertRaisesRegex(ValueError, "request, process and observed world are not bound"):
            self.verify()

    def test_rejects_consistent_but_unapproved_native_confirmation_arguments(self):
        _, intent = next((line, row) for line, row in self.rows_of_kind("startup-ui-intent")
                         if row["operation"] == "confirm-new")
        original = intent["arguments"]
        _, call = next((line, row) for line, row in self.rows_of_kind("tool")
                       if row["tool"] == "gfx" and row["args"] == original)
        altered = {**original, "path": original["path"].replace(".onAcceptPress", ".onCancelPress")}
        intent["arguments"] = call["args"] = altered
        with self.assertRaisesRegex(ValueError, "native startup request does not match"):
            self.verify()

    def test_rejects_run_configuration_different_from_approved_configuration(self):
        self.approved["configuration"]["bridge_port"] += 1
        with self.assertRaisesRegex(ValueError, "Recorded run configuration differs"):
            self.verify()


class RuntimeSaveEvidenceTests(unittest.TestCase):
    def test_both_pairs_keep_their_original_files_source_world_and_destination(self):
        game = {"pid": 42, "path": "C:/synthetic/SkyrimSE.exe", "birth": 789}
        state = {"game": game, "ownedSaves": {}, "ownedLoadHistory": []}
        observations, pairs, hashes = {}, {}, {}
        with TemporaryDirectory() as temporary:
            for offset, tag in enumerate(("baseline", "fed"), 1):
                files = {}
                pairs[tag] = tuple(Path(temporary) / f"{tag}.{ext}" for ext in ("ess", "skse"))
                for path in pairs[tag]:
                    data = path.name.encode("utf-8")
                    path.write_bytes(data)
                    files[path.suffix[1:]] = {"bytes": len(data), "sha256": sha256(data).hexdigest()}
                hashes[tag] = {extension + "Sha256": evidence["sha256"] for extension, evidence in files.items()}
                state["ownedSaves"][tag] = {"stem": tag, "sourceGame": game, "sourceWorldGeneration": 1,
                                           "completed": True, "ownedByAttempt": True, "cell": dict(QASMOKE), "files": files}
                state["ownedLoadHistory"].append({"destinationCell": dict(QASMOKE), "scene": {"cell": dict(QASMOKE)}})
                observations[f"{tag}-owned-pair"] = {"response": {"save": {"stem": tag, "cell": dict(QASMOKE)}}}
                observations[f"{tag}-loaded-lifecycle"] = {"response": {"lifecycle": {"destinationCell": dict(QASMOKE),
                                                                                   "worldGeneration": 1 + offset}}}
            proof = verify_runtime_saves(state, observations, pairs, hashes, 1)
            self.assertEqual([save["loadedWorldGeneration"] for save in proof.values()], [2, 3])
            for defect in ("source world", "destination", "bytes"):
                altered = deepcopy(state)
                if defect == "source world":
                    altered["ownedSaves"]["fed"]["sourceWorldGeneration"] = 2
                elif defect == "destination":
                    altered["ownedLoadHistory"][1]["destinationCell"]["formId"] = "0x00000001"
                else:
                    altered["ownedSaves"]["fed"]["files"]["skse"]["bytes"] += 1
                with self.subTest(defect=defect), self.assertRaisesRegex(ValueError, "original|Original"):
                    verify_runtime_saves(altered, observations, pairs, hashes, 1)


if __name__ == "__main__":
    unittest.main()
