import unittest

from build_survival_meal_steps import build
from stock_pacing import ROOT, read


class SurvivalMealStepTests(unittest.TestCase):
    def setUp(self):
        self.paused = read(ROOT / "src/test/fixtures/live-acceptance/paused-standalone-apple.steps.json")

    def test_observed_clock_brackets_the_only_consume_without_saves(self):
        steps = build(self.paused, 32, observed_clock=True)
        self.assertEqual(steps[0]["name"], "scene-before-inventory")
        names = [entry["name"] for entry in steps]
        self.assertEqual(names[names.index("inventory-close") + 1], "scene-after-inventory")
        self.assertEqual(names.count("consume-exact-selected-apple"), 1)
        for name in ("scene-before-inventory", "scene-after-inventory"):
            scene = steps[names.index(name)]
            self.assertEqual(scene["operation"], "state.read")
            self.assertIn({"field": "world.ready", "equals": True}, scene["assert"])

    def test_exact_saves_use_owned_pairs_in_the_observed_clock_order(self):
        steps = build(self.paused, None, prepare=True, observed_clock=True, exact_saves=True)
        names = [entry["name"] for entry in steps]
        before = names.index("scene-before-inventory")
        after = names.index("inventory-close")
        self.assertEqual(names[before - 2:before], ["survival-before-save", "survival-before-owned-pair"])
        self.assertEqual(names[after + 1:after + 4], ["survival-after-save", "survival-after-owned-pair",
                                                    "scene-after-inventory"])
        for tag in ("survival-before", "survival-after"):
            save = steps[names.index(tag + "-save")]
            self.assertEqual(save["parameters"]["request"], {"action": "save_game", "saveTag": tag,
                                                               "scope": "owned-disposable-profile"})
        self.assertLess(names.index("verify-one-apple-before-inventory"), before - 2)

    def test_closed_menu_only_requires_an_idle_queue_in_legacy_mode(self):
        idle = {"field": "lp.cached.pendingCommands", "equals": 0}
        self.assertIn(idle, build(self.paused, None)[-1]["assert"])
        requested = build(self.paused, None, observed_clock=True)
        self.assertNotIn(idle, requested[-1]["assert"])
        self.assertIn(idle, next(step for step in requested if step["name"] == "lp-committed-paused-apple")["assert"])

    def test_exact_saves_require_observed_clock(self):
        with self.assertRaisesRegex(ValueError, "Exact saves require observed-clock"):
            build(self.paused, None, exact_saves=True)

    def test_reload_requires_the_exact_observed_clock_fixture(self):
        for exact_saves, observed_clock in ((False, False), (False, True), (True, False)):
            with self.subTest(exact_saves=exact_saves, observed_clock=observed_clock):
                with self.assertRaisesRegex(ValueError, "Reload verification requires exact saves and observed-clock"):
                    build(self.paused, None, exact_saves=exact_saves, observed_clock=observed_clock,
                          verify_reload=True)

    def test_reload_appends_one_owned_load_and_brackets_the_restored_player_and_item(self):
        options = {"prepare": True, "observed_clock": True, "exact_saves": True}
        exact = build(self.paused, 32, **options)
        with_reload = build(self.paused, 32, **options, verify_reload=True)
        self.assertEqual(with_reload[:len(exact)], exact)
        self.assertEqual(sum(step["name"] == "consume-exact-selected-apple" for step in with_reload), 1)
        before_load, load, lifecycle, before, restored, inventory, after = with_reload[len(exact):]
        for scene in (before_load, before, after):
            self.assertEqual(scene["operation"], "state.read")
            self.assertIn({"field": "world.ready", "equals": True}, scene["assert"])
        self.assertEqual(load["operation"], "input.perform")
        self.assertEqual(load["parameters"]["request"], {
            "action": "load_game", "saveTag": "survival-after", "scope": "owned-disposable-profile",
        })
        self.assertEqual(lifecycle["parameters"]["request"],
                         {"observation": "lifecycle.state", "afterSaveTag": "survival-after"})
        self.assertIn({"field": "lifecycle.pidChanged", "equals": False}, lifecycle["assert"])
        self.assertIn({"field": "lifecycle.generationChanged", "equals": True}, lifecycle["assert"])
        self.assertIn({"field": "lifecycle.oldReferenceTagsInvalidated", "equals": True}, lifecycle["assert"])
        self.assertEqual(restored["operation"], "player.read")
        self.assertIs(restored["poll"], True)
        self.assertIn({"field": "lp.ready", "equals": True}, restored["assert"])
        self.assertIn({"field": "lp.worldPaused", "equals": False}, restored["assert"])
        self.assertIn({"field": "lp.admittedMeals", "equals": 0}, restored["assert"])
        self.assertIn({"field": "lp.pendingReceipts", "equals": 0}, restored["assert"])
        self.assertIn({"field": "lp.cached.pendingCommands", "equals": 0}, restored["assert"])
        self.assertIn({"field": "lp.nutritionMode", "equals": 2}, restored["assert"])
        self.assertIn({"field": "lp.cached.nutritionSource", "equals": 2}, restored["assert"])
        self.assertIn({"field": "lp.officialSurvivalGlobals.enabled", "equals": 1}, restored["assert"])
        self.assertIn({"field": "lp.officialSurvivalGlobals.hunger", "exists": True}, restored["assert"])
        self.assertEqual(inventory["operation"], "menu.read")
        self.assertEqual(inventory["parameters"]["request"],
                         {"menu": "InventoryMenu", "inventorySelection": True, "itemFormId": "0x00064B2E"})
        self.assertIn({"field": "menu.item.count", "equals": 0}, inventory["assert"])


if __name__ == "__main__":
    unittest.main()
