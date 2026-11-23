import unittest

from build_dry_motion_idle_steps import HOLD_IDS, MORPHS, RETURN_START_X, SAVE_TAG, WAIT_IDS, build


class DryMotionIdleScenarioTests(unittest.TestCase):
    def test_declares_fenced_motion_before_save_and_ordinary_idle(self):
        scenario = build()
        self.assertEqual((scenario["startMode"], scenario["cell"]), ("new-game", "QASmoke"))
        steps = {step["name"]: step for step in scenario["steps"]}
        names = list(steps)
        actions = {name: step["args"].get("request", {}) for name, step in steps.items()
                   if step["args"].get("operation") == "input.perform"}
        self.assertEqual(list(actions), [*HOLD_IDS, SAVE_TAG + "-save", *WAIT_IDS])
        self.assertEqual([(actions[name]["direction"], actions[name]["durationSeconds"], actions[name]["locomotion"])
                          for name in HOLD_IDS], [("forward", 2, "not-swimming"), ("back", 2, "not-swimming")])
        self.assertIn({"path": "settled.1.position.0", "min": RETURN_START_X}, steps[HOLD_IDS[0]]["assert"])
        self.assertTrue(all(actions[name]["hours"] == 24 and actions[name]["actionId"] == name for name in WAIT_IDS))
        self.assertLess(names.index("trained-player"), names.index(SAVE_TAG + "-save"))
        for name, morph in MORPHS.items():
            self.assertGreater(names.index(name), names.index(WAIT_IDS[-1]))
            self.assertEqual(steps[name]["args"]["request"]["morph"], morph)
            self.assertEqual(steps[name]["args"]["request"]["key"], "LivingPhysique.Morphs")
            self.assertIn({"path": "morph.value", "max": -.004}, steps[name]["assert"])
