"""Exact native synthetic food/idle chains; no game or clock/global injection."""

from copy import deepcopy
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

from compare_food_reserve_series import APPLE, FAT, LEAN, WAIT_IDS, compare, consumption
from live_modes.projection_oracle import REGIONS, f32
from stock_pacing import ROOT, exchange, read
from swim_morph_storage import storage_request
from test_compare_native_game_waits import wait_row


class ConsumptionShapeTests(unittest.TestCase):
    def test_eight_to_zero_uses_actual_integer_item_counts(self):
        for count in range(8, 0, -1):
            receipt = {"gameplay": {"completed": True, "action": "inventory-consume-selected"}, "inventory": {
                "consumed": True, "itemFormId": APPLE, "open": True, "paused": True,
                "beforeCount": count, "afterCount": count - 1, "quantityDeltaItems": -1}}
            consumption(receipt, count)
            for key, value in (("beforeCount", float(count)), ("afterCount", count), ("quantityDeltaItems", -2), ("paused", False)):
                broken = deepcopy(receipt); broken["inventory"][key] = value
                with self.subTest(count=count, field=key), self.assertRaises(ValueError): consumption(broken, count)


@unittest.skipUnless(os.environ.get("LP_FOOD_RESERVE_NATIVE"), "explicit exact native CLI required")
class NativeFoodReserveSeriesTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.native = [str(Path(os.environ["LP_FOOD_RESERVE_NATIVE"]).resolve())]
        cls.stock = {"settings": read(ROOT / "src/main/resources/settings.json"),
                     "profiles": [read(path) for path in sorted((ROOT / "src/main/resources/profiles").glob("*.json"))]}

    def fixture(self, mode):
        config = deepcopy(self.stock); config["settings"]["nutrition"]["mode"] = mode
        common = {"schema": 1, "config": config, "profile": "himbo"}
        sample = {"available": mode == "survival", "enabled": mode == "survival", "modeKnown": True,
                  "hunger": f32(.05) if mode == "survival" else 0., "wellFedThreshold": f32(.08) if mode == "survival" else .08}
        def call(**request): return exchange(self.native, [{**common, **request}])[0]
        def snapshot(result, revision, meals, paused, raw_hunger=50):
            raw = {"contract": "living_physique.actor_readback", "schemaVersion": 1,
                "actorFormId": "0x00000014", "session": 7, "admittedMeals": meals, "nutritionMode": 1 if mode == "standalone" else 2,
                "available": True, "ready": True, "hasState": True, "admissionActive": True,
                "worldPaused": paused, "inventoryOpen": paused, "pendingReceipts": 0,
                "cached": {"baseFormId": "0x00000007", "incarnation": 9, "revision": revision,
                    "day": result["day"], "nutritionDay": result["nutrition"]["day"], "reserve": result["nutrition"]["reserve"],
                    "conditions": [result["regions"][name]["condition"] for name in REGIONS], "pendingCommands": 0,
                    "nutritionSource": 1 if mode == "standalone" else 2}}
            if meals: raw["lastAdmittedMeal"] = {"foodFormId": APPLE, "day": 10.0002, "survival": deepcopy(sample)}
            if mode == "survival": raw["officialSurvivalGlobals"] = {
                "providerLoaded": True, "enabled": 1., "hunger": float(raw_hunger), "maximum": 1000., "stage1": 80.}
            return raw
        def scene(day):
            return {"playerLoaded": True, "daysPassed": day, "position": [1., 2., 3.],
                    "cell": {"editorId": "QASmoke", "formId": "0x00032AE7"}}
        def storage(result, morph, at):
            anchor = {"ok": True, "sessionId": "SYNTHETIC-observer", "loadGeneration": 2,
                "refs": [{"status": "available", "loaded3D": True, "disabled": False, "deleted": False,
                          "identity": {"form": "0x00000014", "runtimeHandle": 123, "loadGeneration": 2}}]}
            return {"kind": "tool", "tool": "platform", "at": at, "args": storage_request(morph),
                "result": {"actor": {"reference": "0x00000014", "base": "0x00000007", "loaded3D": True,
                    "sex": "male", "weight": 100.}, "incarnation": {
                        "sessionId": "SYNTHETIC-observer", "loadGeneration": 2, "runtimeHandle": 123},
                    "providerObservation": anchor, "morph": {"value": result["morphs"][morph]}}}
        initial = call(op="initial", day=10.)
        state = call(op="advance", day=10.0001, state=initial["state"], survival=sample)
        capture = {"nutritionMode": mode, "beforePlayer": snapshot(state, 1, 0, True), "meals": []}
        for index in range(8):
            state = call(op="feed", day=10.0002, state=state["state"], portions=1., survival=sample)
            receipt = {"gameplay": {"completed": True, "action": "inventory-consume-selected"}, "inventory": {
                "consumed": True, "itemFormId": APPLE, "open": True, "paused": True,
                "beforeCount": 8-index, "afterCount": 7-index, "quantityDeltaItems": -1}}
            capture["meals"].append({"consume": receipt, "player": snapshot(state, index+2, index+1, True)})
        fed = call(op="advance", day=10.0004, state=state["state"], survival=sample)
        capture["fedPlayer"] = snapshot(fed, 10, 8, False)
        game = {"pid": 1234, "birth": 5678, "path": "C:/SYNTHETIC/SkyrimSE.exe"}
        capture["waits"] = [wait_row(name, 10.0005+index, 11.0005+index, monotonic=1000+index*10,
                                     game=game, generation=2) for index, name in enumerate(WAIT_IDS)]
        lean_day = 17.0006
        lean = call(op="advance", day=lean_day, state=fed["state"], survival={**sample, "hunger": f32(.9)} if mode == "survival" else sample)
        capture["leanPlayer"] = snapshot(lean, 20, 8, False, 900)
        capture["scenes"] = {"beforeInventory": scene(10.00015), "afterInventory": scene(10.0003), "afterWait": scene(17.0007)}
        capture.update(fedMorph=storage(fed, FAT, 100.), leanMorph=storage(lean, FAT, 200.), leanShape=storage(lean, LEAN, 201.))
        return capture, config

    def test_both_modes_prove_surplus_depletion_and_independent_owned_shapes(self):
        for mode in ("standalone", "survival"):
            with self.subTest(mode=mode):
                capture, config = self.fixture(mode)
                original = deepcopy(capture)
                report = compare(capture, self.native, config)
                self.assertTrue(report["pass"])
                self.assertGreater(report["fedReserve"], .16)
                self.assertLessEqual(report["leanReserve"], -.1)
                self.assertGreater(report["sameLeanMuscleFatContributionDifference"], .002)
                self.assertFalse(report["visibleMeshQualified"])
                self.assertEqual(capture, original)

    def test_each_food_credit_must_be_individual_with_no_hidden_action_or_session(self):
        capture, config = self.fixture("standalone")
        for key, value in (("admittedMeals", 3), ("session", 8), ("pendingReceipts", 1)):
            broken = deepcopy(capture); broken["meals"][0]["player"][key] = value
            with self.subTest(key=key), self.assertRaises(ValueError): compare(broken, self.native, config)
        for key, value in (("reserve", .2), ("conditions", [.01]*6), ("pendingCommands", 1)):
            broken = deepcopy(capture); broken["meals"][0]["player"]["cached"][key] = value
            with self.subTest(key=key), self.assertRaises(ValueError): compare(broken, self.native, config)

    def test_unpaused_endpoints_allow_nonnegative_queued_work_without_claiming_its_history(self):
        capture, config = self.fixture("standalone")
        capture["fedPlayer"]["cached"]["pendingCommands"] = 2
        capture["leanPlayer"]["cached"]["pendingCommands"] = 3
        self.assertTrue(compare(capture, self.native, config)["pass"])
        for count in (-1, True, 1.):
            broken = deepcopy(capture); broken["leanPlayer"]["cached"]["pendingCommands"] = count
            with self.subTest(count=count), self.assertRaises(ValueError): compare(broken, self.native, config)

    def test_hungry_frozen_sample_unavailable_source_and_new_calibration_refuse_survival_surplus(self):
        capture, config = self.fixture("survival")
        for field, value in (("hunger", f32(.08)), ("available", False), ("wellFedThreshold", f32(.07))):
            broken = deepcopy(capture); broken["meals"][0]["player"]["lastAdmittedMeal"]["survival"][field] = value
            with self.subTest(field=field), self.assertRaises(ValueError): compare(broken, self.native, config)
        broken = deepcopy(capture); broken["leanPlayer"]["officialSurvivalGlobals"]["maximum"] = 2000.
        with self.assertRaises(ValueError): compare(broken, self.native, config)

    def test_calendar_replay_and_world_changes_cannot_count_as_seven_waits(self):
        capture, config = self.fixture("standalone")
        for field, value in (("worldGeneration", 3), ("game", {"pid": 999, "birth": 5678, "path": "C:/SkyrimSE.exe"})):
            broken = deepcopy(capture); broken["waits"][3]["result"]["evidence"][field] = value
            with self.subTest(field=field), self.assertRaises(ValueError): compare(broken, self.native, config)
        broken = deepcopy(capture); broken["waits"][3] = deepcopy(broken["waits"][2])
        with self.assertRaises(ValueError): compare(broken, self.native, config)
        broken = deepcopy(capture); broken["waits"][0]["result"]["wait"]["after"]["daysPassed"] -= .5
        with self.assertRaises(ValueError): compare(broken, self.native, config)

    def test_no_depletion_or_no_measured_lean_shape_never_passes_wide_survival_bounds(self):
        capture, config = self.fixture("survival")
        for key, field, value in (("leanPlayer", "reserve", .17), ("leanPlayer", "conditions", [0.]*6)):
            broken = deepcopy(capture); broken[key]["cached"][field] = value
            with self.subTest(field=field), self.assertRaises(ValueError): compare(broken, self.native, config)
        broken = deepcopy(capture); broken["leanShape"]["result"]["morph"]["value"] = 0.
        with self.assertRaises(ValueError): compare(broken, self.native, config)

    def test_foreign_key_wrong_incarnation_and_fabricated_fat_value_are_rejected(self):
        capture, config = self.fixture("standalone")
        for key, mutate in (("key", lambda item: item["fedMorph"]["args"]["request"].update(key="OtherMod")),
                            ("incarnation", lambda item: item["leanShape"]["result"]["incarnation"].update(runtimeHandle=999)),
                            ("number", lambda item: item["fedMorph"]["result"]["morph"].update(value=.9))):
            broken = deepcopy(capture); mutate(broken)
            with self.subTest(key=key), self.assertRaises(ValueError): compare(broken, self.native, config)

    def test_cli_pins_original_capture_tools_and_resources(self):
        capture, config = self.fixture("standalone")
        with tempfile.TemporaryDirectory(prefix="lp-food-series-") as directory:
            root = Path(directory); (root/"profiles").mkdir()
            capture_path, output = root/"capture.json", root/"report.json"
            capture_path.write_text(json.dumps(capture), encoding="utf-8")
            (root/"settings.json").write_text(json.dumps(config["settings"]), encoding="utf-8")
            for profile in config["profiles"]:
                (root/"profiles"/(profile["id"]+".json")).write_text(json.dumps(profile), encoding="utf-8")
            command = [sys.executable, "-B", str(Path(__file__).with_name("compare_food_reserve_series.py")),
                       "--capture", str(capture_path), "--resources", str(root), "--native", self.native[0], "--output", str(output)]
            process = subprocess.run(command, capture_output=True, text=True, timeout=60)
            self.assertEqual(process.returncode, 0, process.stderr)
            self.assertTrue(json.loads(output.read_bytes())["pass"])
            again = subprocess.run(command, capture_output=True, text=True, timeout=60)
            self.assertNotEqual(again.returncode, 0)


if __name__ == "__main__": unittest.main()
