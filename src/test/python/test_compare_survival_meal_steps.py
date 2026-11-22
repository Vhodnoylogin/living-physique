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


if __name__ == "__main__":
    unittest.main()
