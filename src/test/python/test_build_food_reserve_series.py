"""Check the normal Inventory and elapsed-time actions in the food reserve subject."""

import unittest

from build_food_reserve_series import IDLE_DAYS, MEALS, build
from collect_food_reserve_attempt import collect_meal


class FoodReserveBuilderTests(unittest.TestCase):
    def setUp(self):
        self.fixture = {"saveStem": "STATIC", "essSha256": "1" * 64, "skseSha256": "2" * 64}

    def test_only_survival_reads_official_globals(self):
        base = build("StaticDry", self.fixture, "standalone", 32)
        survival = build("StaticDry", self.fixture, "survival", 32)
        for dry, official in zip(base["steps"], survival["steps"], strict=True):
            if dry["tool"] == "inspect":
                self.assertFalse(dry["args"]["readSurvivalGlobals"])
                self.assertTrue(official["args"]["readSurvivalGlobals"])
            else:
                self.assertEqual(dry, official)

    def test_counts_actions_and_two_checkpoint_loads(self):
        scenario = build("StaticDry", self.fixture, "standalone", 32, fixture_day=100.)
        steps = scenario["steps"]
        names = [row["name"] for row in steps]
        self.assertEqual(len(names), len(set(names)))
        consume = [row for row in steps if row["args"].get("request", {}).get("action") == "inventory-consume-selected"]
        waits = [row for row in steps if row["args"].get("request", {}).get("action") == "wait_game_hours"]
        saves = [row for row in steps if row["args"].get("request", {}).get("action") == "save_game"]
        loads = [row for row in steps if row["args"].get("request", {}).get("action") == "load_game"]
        self.assertEqual([next(rule["equals"] for rule in row["assert"] if rule["path"] == "inventory.afterCount")
                          for row in consume], list(range(MEALS - 1, -1, -1)))
        self.assertTrue(all("poll" not in row for row in (*consume, *waits, *saves, *loads)))
        self.assertEqual([row["args"]["request"]["hours"] for row in waits], [24] * IDLE_DAYS)
        self.assertEqual([row["args"]["request"]["saveTag"] for row in saves + loads],
                         ["food-reserve-fed", "food-reserve-lean"] * 2)
        self.assertLess(names.index("food-reserve-fed-load"), names.index("food-reserve-lean-load"))
        self.assertIn({"path": "cached.day", "min": 100 + IDLE_DAYS * 23.9 / 24},
                      steps[names.index("food-lean-player")]["assert"])

    def test_rejects_a_double_tap_even_if_the_accepted_count_is_right(self):
        scenario = build("StaticDry", self.fixture, "standalone", 32)
        step = next(row for row in scenario["steps"] if row["name"] == "consume-apple-1")
        request = step["args"]["request"]
        item = {"food": True, "poison": False, "count": MEALS,
                "formId": request["itemFormId"], "ownerFormId": "0x00000014"}
        before = {"menu": {"item": item, "open": True, "worldPaused": True}}
        after = {"menu": {**before["menu"], "item": {**item, "count": MEALS-1}}}
        context = {"receiptId": "test"}
        key = {"action": "tapUi", "key": 28}
        response = {"beforeObservation": before, "afterObservation": after, "inputReceipt": {"accepted": True}}
        state = {"seInventoryActions": {request["actionId"]: {"status": "completed", "inputState": "acknowledged",
                 "keyboardNeutral": True, "request": request, "result": response, "input": key,
                 "inputReceipt": response["inputReceipt"], "beforeDispatchObservation": before}}}
        row = {"tool": "input", "kind": "tool", "args": key, "result": response["inputReceipt"], "scenarioStep": context}
        self.assertEqual(collect_meal([(3, row)], step, context, 5, response, state, 1), 3)
        with self.assertRaisesRegex(ValueError, "original ordinary food input"):
            collect_meal([(3, row), (4, row)], step, context, 5, response, state, 1)


if __name__ == "__main__":
    unittest.main()
