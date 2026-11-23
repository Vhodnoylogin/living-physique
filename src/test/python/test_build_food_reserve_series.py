"""Check the normal Inventory and elapsed-time actions in the food reserve subject."""

import unittest

from build_food_reserve_series import IDLE_DAYS, MEALS, build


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


if __name__ == "__main__":
    unittest.main()
