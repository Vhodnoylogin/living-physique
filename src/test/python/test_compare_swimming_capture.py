from copy import deepcopy
import unittest

from compare_swimming_capture import continuous_scene_days, swim_seconds
from live_modes.projection_oracle import REGIONS
from stock_pacing import ROOT, read


class SwimmingCaptureTests(unittest.TestCase):
    settings = read(ROOT / "src/main/resources/settings.json")

    def test_all_six_loads_must_agree_on_uncapped_duration(self):
        swim = self.settings["activities"]["swim"]
        loads = [{"dailyLoad": 30 * swim["scale"] * swim["regions"][name]} for name in REGIONS]
        self.assertAlmostEqual(swim_seconds(loads, swim, 1), 30)
        mixed = deepcopy(loads)
        mixed[-1]["dailyLoad"] += .003
        with self.assertRaisesRegex(ValueError, "do not share one"):
            swim_seconds(mixed, swim, 1)
        loads[0]["dailyLoad"] = 1.
        with self.assertRaisesRegex(ValueError, "below their daily cap"):
            swim_seconds(loads, swim, 1)

    def test_motion_scenes_allow_displacement_but_require_one_day_and_cell(self):
        scenes = {key: {"playerLoaded": True, "cell": {"formId": "0x00012345"},
                        "position": [index * 100, 0, 0], "daysPassed": 10 + index / 100}
                  for index, key in enumerate(("before", "swimStart", "swimEnd", "after"))}
        self.assertEqual(continuous_scene_days(scenes), [10, 10.01, 10.02, 10.03])
        scenes["after"]["daysPassed"] = 11
        with self.assertRaisesRegex(ValueError, "one observed calendar day"):
            continuous_scene_days(scenes)
        scenes["after"]["cell"]["formId"] = "0x00012346"
        with self.assertRaisesRegex(ValueError, "one cell"):
            continuous_scene_days(scenes)


if __name__ == "__main__":
    unittest.main()
