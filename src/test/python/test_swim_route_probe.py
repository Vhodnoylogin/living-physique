"""Test route geometry and discrete kinematics with controlled observations."""

from copy import deepcopy
import math
import unittest

from swim_route_probe import HOLD_SECONDS, build, corridor, summarize


GEOMETRY = {
    "target": {"form": "0x000096F3", "editorId": "RiverwoodBridge", "world": "0x0000003C", "waterHeight": -250.},
    "cellBounds": {"minimumXY": [20480, -40960], "maximumXY": [24576, -36864]},
    "terrainAndNavmeshCorridorCandidates": [{
        "startXY": [21760, -40576], "endXY": [23296, -40576], "length": 1536, "screenedWidth": 128,
        "terrainRectangle": [21760, -40640, 23296, -40512], "minimumTerrainDepth": 158.,
        "fiveParallelLinesWaterNavmeshCovered": True,
    }],
}
FIXTURE = {"saveStem": "unplayable-test", "essSha256": "1" * 64, "skseSha256": "2" * 64}


def observation(x, sequence, y=-40576.):
    return {"position": [float(x), y, -220.], "producerNs": sequence * 500_000_000,
            "sequence": sequence, "nonce": f"{sequence:032x}", "moving": True, "swimming": True}


def checked_movement():
    forward = {
        "baseline": observation(22528, 1), "heldSamples": [observation(x, i) for i, x in enumerate((22560, 22595, 22630), 2)],
        "settled": [observation(22660, 6), observation(22661, 7)],
    }
    back = {
        "baseline": observation(22661, 8), "heldSamples": [observation(x, i) for i, x in enumerate((22635, 22600, 22565), 9)],
        "settled": [observation(22529, 13), observation(22530, 14)],
    }
    return {
        "artifacts": {"outerBefore": {"result": {"player": observation(22528, 1)}},
                      "outerAfter": {"result": {"player": observation(22530, 15)}}, "workouts": [forward, back]},
        "positiveSamplePairs": [
            {"segmentNumber": leg, "sampleNumbers": [i, i + 1], "elapsedProducerSeconds": .5}
            for leg, start in ((1, 1), (2, 4)) for i in (start, start + 1)],
        "postReleaseSamples": [[observation(22655, 5), *forward["settled"]],
                               [observation(22542, 12), *back["settled"]]],
    }


class RouteProbeTests(unittest.TestCase):
    def test_builder_checks_center_corridor_and_two_short_released_directions(self):
        route = corridor(GEOMETRY, 0)
        self.assertEqual(route["startWindow"], [[22512., 22544.], [-40592., -40560.]])
        self.assertEqual(route["insetBounds"], [[21792.01, 23263.99], [-40607.99, -40544.01]])
        scenario = build(GEOMETRY, "a" * 64, 0, FIXTURE)
        self.assertEqual(scenario["fixture"], FIXTURE)
        self.assertEqual(len(scenario["steps"]), 6)
        for index, direction in ((2, "forward"), (4, "back")):
            step = scenario["steps"][index]
            self.assertEqual(step["args"]["request"]["durationSeconds"], HOLD_SECONDS)
            self.assertEqual(step["args"]["request"]["direction"], direction)
            self.assertIn({"path": "settled.1.position.0", "max": route["insetBounds"][0][1]}, step["assert"])

    def setUp(self):
        self.route = corridor(GEOMETRY, 0)
        self.headings = [{"position": observation(x, i)["position"], "rotation": [0., 0., math.pi / 2]}
                         for i, x in ((1, 22528), (8, 22661))]

    def test_reports_observed_speed_drift_and_axis_budgets_separately(self):
        output = summarize(checked_movement(), self.route, self.headings)
        forward, back = output["legs"]
        self.assertEqual(forward["timeWeightedHorizontalSpeed"], 70.)
        self.assertEqual(back["timeWeightedAlongSpeed"], -70.)
        self.assertEqual(forward["postReleaseSampledPathLength"], 6.)
        self.assertEqual(forward["lastHeldToFirstPostReleaseDisplacement"], 25.)
        self.assertEqual(forward["settledDrift"], 1.)
        self.assertEqual(output["heldPlusReleasedReturnOffsetXY"], [2., 0.])
        self.assertAlmostEqual(forward["axisOnlyAverageLimitsByRequestedSeconds"]["40"], (23263.99 - 22528.) / 40)
        self.assertFalse(output["longerRouteQualified"])

    def test_refuses_original_samples_outside_inset_and_unbound_heading(self):
        motion = checked_movement()
        motion["postReleaseSamples"][1][0]["position"][1] = -40440.
        with self.assertRaisesRegex(ValueError, "left the surveyed inset"):
            summarize(motion, self.route, self.headings)
        headings = deepcopy(self.headings)
        headings[1]["position"][0] += 4.
        with self.assertRaisesRegex(ValueError, "different positions"):
            summarize(checked_movement(), self.route, headings)

    def test_requires_opposing_measured_directions_and_rejects_a_changed_survey(self):
        motion = checked_movement()
        second = motion["artifacts"]["workouts"][1]
        for row in [*second["heldSamples"], *motion["postReleaseSamples"][1]]:
            row["position"][0] = 2 * 22661. - row["position"][0]
        with self.assertRaisesRegex(ValueError, "did not produce opposing"):
            summarize(motion, self.route, self.headings)
        bad_geometry = deepcopy(GEOMETRY)
        bad_geometry["terrainAndNavmeshCorridorCandidates"][0]["terrainRectangle"][0] -= 2000
        with self.assertRaisesRegex(ValueError, "centerline does not match"):
            corridor(bad_geometry, 0)

    def test_post_release_displacement_cannot_supply_the_held_direction(self):
        motion = checked_movement()
        for index, row in enumerate(motion["artifacts"]["workouts"][0]["heldSamples"]):
            row["position"][:2] = [22528., -40601. + index * 24.]
        with self.assertRaisesRegex(ValueError, "held native samples did not establish travel"):
            summarize(motion, self.route, self.headings)


if __name__ == "__main__":
    unittest.main()
