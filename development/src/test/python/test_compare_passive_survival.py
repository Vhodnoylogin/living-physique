from copy import deepcopy
import unittest
from unittest.mock import patch

from compare_passive_survival import compare
from live_modes.projection_oracle import f32
from test_compare_live_meal import observations


def sample(raw):
    return {"available": True, "enabled": True, "modeKnown": True,
            "hunger": f32(raw / 1000), "wellFedThreshold": f32(.08)}


def case(queue=False):
    before, _ = observations()
    before.update(inventoryOpen=False, worldPaused=True)
    before["cached"].update(nutritionSource=2, pendingCommands=2 if queue else 0, day=10, nutritionDay=10)
    before["officialSurvivalGlobals"] = {"providerLoaded": True, "enabled": 1, "hunger": 145,
                                        "maximum": 1000, "stage1": 80}
    after = deepcopy(before)
    after["cached"].update(day=11, nutritionDay=11, reserve=-.003, pendingCommands=0)
    after["officialSurvivalGlobals"]["hunger"] = 650
    old, new = sample(145), sample(650)

    def endpoint(payload, seq, held, encoded, commands):
        actor = {"id": 20, "baseId": 7, "day": payload["cached"]["day"], "nutritionDay": payload["cached"]["nutritionDay"],
                 "reserve": payload["cached"]["reserve"], "active": True, "admissionActive": True,
                 "committedSequence": seq, "pendingCommands": payload["cached"]["pendingCommands"],
                 "regions": [{"condition": value} for value in payload["cached"]["conditions"]],
                 "playerReplay": {"state": encoded.copy(), "heldSurvival": held, "pendingAdvances": commands}}
        return {"contract": "living_physique.cosave_inspection", "schemaVersion": 1, "actorFormat": "LPDF",
                "actorCodecVersion": 2, "inboxVersion": 3, "runtimeVersion": 1, "clockOffset": 0,
                "pendingReceipts": 0, "actors": [actor]}

    state = [1] * 192
    result = [2] * 192
    prefix = {"state": result, "heldSurvival": new, "commands": [
        {"day": 10.5, "survival": sample(200)}, {"day": 11, "survival": new}]} if queue else None
    saved_before = endpoint(before, 12, old, state, prefix)
    saved_after = endpoint(after, 14 if queue else 13, new, result, None)
    scene = {"position": [1, 2, 3], "playerLoaded": True, "cell": {"formId": "0x00000001"}}
    return (before, after, saved_before, saved_after, dict(scene, daysPassed=11 if queue else 10),
            dict(scene, daysPassed=11), ["native"], {"settings": {"nutrition": {"mode": "survival"}}}, "himbo")


def oracle(command, requests):
    assert command == ["native"]
    result = {"state": [2] * 192, "nutrition": {"reserve": -.003, "source": "survival"},
              "morphs": {"Lean": .01}}
    if requests[0]["op"] == "advance":
        assert [r["survival"] for r in requests] == [sample(145), sample(650)]
        return [result, {"nutrition": {"reserve": -.04}}]
    assert requests[0]["survival"] == sample(650)
    return [result]


class PassiveSurvivalTests(unittest.TestCase):
    def test_native_replay_uses_held_sample_and_final_projection_uses_new_sample(self):
        with patch("compare_passive_survival.exchange", side_effect=oracle):
            result = compare(*case())
        self.assertEqual(result["case"], "consistent-with-one-passive-advance")
        self.assertEqual(result["reserveIfLatestSampleWereUsed"], -.04)
        self.assertTrue(result["distinguishesHeldFromLatestSample"])
        self.assertEqual(result["nextProjection"], {"Lean": .01})

    def test_queued_prefix_compares_complete_state_and_replays_only_captured_commands(self):
        with patch("compare_passive_survival.exchange", side_effect=oracle) as exchanged:
            result = compare(*case(queue=True))
        self.assertEqual(result["case"], "exact-saved-advance-prefix")
        self.assertEqual(result["committedCommands"], 2)
        self.assertEqual((result["replayedGameDays"], result["sceneElapsedGameDays"]), (1, 0))
        self.assertEqual(len(result["recordedAdvances"]), 2)
        self.assertIsNone(result["distinguishesHeldFromLatestSample"])
        exchanged.assert_called_once()
        args = case(queue=True)
        args[3]["actors"][0]["playerReplay"]["state"][189] += 1
        with self.assertRaisesRegex(ValueError, "Complete co-save state"):
            compare(*args)

    def test_no_hidden_command_or_inactive_sample_can_pass(self):
        args = case()
        args[3]["actors"][0]["committedSequence"] += 1
        with self.assertRaisesRegex(ValueError, "exactly one"):
            compare(*args)
        args = case(queue=True)
        args[2]["actors"][0]["playerReplay"]["pendingAdvances"]["commands"][0]["survival"]["enabled"] = False
        with self.assertRaisesRegex(ValueError, "stored, active"):
            compare(*args)

    def test_rejects_new_meals_moved_player_or_new_session(self):
        args = case()
        args[1]["admittedMeals"] += 1
        with self.assertRaisesRegex(ValueError, "Additional meal"):
            compare(*args)
        args = case()
        args[1]["session"] += 1
        with self.assertRaisesRegex(ValueError, "session"):
            compare(*args)
        args = case()
        args[5]["position"] = [3, 2, 1]
        with patch("compare_passive_survival.exchange", side_effect=oracle), self.assertRaisesRegex(ValueError, "moved"):
            compare(*args)

    def test_rejects_changed_official_survival_calibration(self):
        args = case()
        args[1]["officialSurvivalGlobals"].update(maximum=5000, stage1=400)
        with self.assertRaisesRegex(ValueError, "calibration changed"):
            compare(*args)


if __name__ == "__main__":
    unittest.main()
