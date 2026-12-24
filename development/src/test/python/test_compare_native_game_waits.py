from copy import deepcopy
import unittest

from build_player_activity_steps import NATIVE_WAIT_HOURS, NATIVE_WAIT_IDS, NATIVE_WAIT_TOLERANCE_HOURS
from compare_observed_activity import IDLE_CLOCK_FIELDS, native_wait, native_wait_intervals


def wait_row(action_id, before, after, *, monotonic, game, generation):
    def frame(day, timestamp):
        return {"daysPassed": day, "gameHour": (day * 24) % 24, "cellFormId": "0x00032AE7",
                "requestedAtMonotonic": timestamp, "receivedAtMonotonic": timestamp + .01}

    elapsed = (after - before) * 24
    first, last = frame(before, monotonic), frame(after, monotonic + 3)
    disagreement = abs((elapsed - (last["gameHour"] - first["gameHour"]) + 12) % 24 - 12)
    return {"kind": "tool", "tool": "platform", "args": {"operation": "input.perform", "request": {
        "action": "wait_game_hours", "actionId": action_id, "hours": NATIVE_WAIT_HOURS,
        "toleranceGameHours": NATIVE_WAIT_TOLERANCE_HOURS}},
        "result": {"wait": {"completed": True, "nativeCompleted": True, "requestedGameHours": NATIVE_WAIT_HOURS,
                             "elapsedGameHours": elapsed, "toleranceGameHours": NATIVE_WAIT_TOLERANCE_HOURS,
                             "clockDisagreementGameHours": disagreement, "before": first, "after": last},
                   "evidence": {"runId": "synthetic-native-wait-attempt", "actionId": action_id,
                                "commandId": "command-for-" + action_id, "game": game, "port": 55572,
                                "worldGeneration": generation}}}


def clock_fixture(days, intervals, game, generation):
    clock = dict(zip(IDLE_CLOCK_FIELDS, days, strict=True))
    clock["scenes"] = {field: {"playerLoaded": True, "position": [2, 4, 6], "cell": {"formId": "0x00032AE7"},
                                "daysPassed": day} for field, day in clock.items()}
    clock["waits"] = [wait_row(name, *window, monotonic=5 + 5 * index, game=game, generation=generation)
                      for index, (name, window) in enumerate(zip(NATIVE_WAIT_IDS, intervals, strict=True))]
    return clock


class NativeWaitTests(unittest.TestCase):
    def setUp(self):
        self.game = {"pid": 1234, "created": 5555}
        self.transition = {"afterGame": self.game}
        self.clock = clock_fixture([10., 10.999, 11.01, 12.011, 12.012],
                                   [(10.0001, 10.9981), (11.0101, 12.0101)], self.game, 4)

    def test_returns_measured_non_nominal_wait(self):
        first, second = native_wait_intervals(self.clock, self.transition, 4)
        self.assertAlmostEqual(first, .998)
        self.assertAlmostEqual(second, 1.)

    def test_requires_original_request_and_independent_hours(self):
        row = deepcopy(self.clock["waits"][0])
        wait = row["result"]["wait"]
        wait["elapsedGameHours"] = 24.
        with self.assertRaisesRegex(ValueError, "disagrees with its original calendar"):
            native_wait(row, NATIVE_WAIT_IDS[0])
        with self.assertRaisesRegex(ValueError, "original native wait tool row"):
            native_wait(wait, NATIVE_WAIT_IDS[0])
        row = deepcopy(self.clock["waits"][0])
        after = row["result"]["wait"]["after"]
        after["gameHour"] = (after["gameHour"] + .2) % 24
        with self.assertRaisesRegex(ValueError, "hour clock disagrees"):
            native_wait(row, NATIVE_WAIT_IDS[0])

    def test_rejects_distinct_world_or_wait_outside_scene(self):
        clock = deepcopy(self.clock)
        clock["waits"][1]["result"]["evidence"]["worldGeneration"] = 5
        with self.assertRaisesRegex(ValueError, "same owned process and newly loaded world"):
            native_wait_intervals(clock, self.transition, 4)
        clock = deepcopy(self.clock)
        clock["afterFirstDaysPassed"] = clock["scenes"]["afterFirstDaysPassed"]["daysPassed"] = 10.997
        with self.assertRaisesRegex(ValueError, "outside its independent scene bracket"):
            native_wait_intervals(clock, self.transition, 4)

    def test_rejects_replayed_wait_and_moving_player(self):
        clock = deepcopy(self.clock)
        clock["waits"][1] = deepcopy(clock["waits"][0])
        with self.assertRaisesRegex(ValueError, "distinct planned action ID"):
            native_wait_intervals(clock, self.transition, 4)
        clock = deepcopy(self.clock)
        clock["scenes"]["beforeSecondDaysPassed"]["position"] = [100, 4, 6]
        with self.assertRaisesRegex(ValueError, "Player moved"):
            native_wait_intervals(clock, self.transition, 4)


if __name__ == "__main__":
    unittest.main()
