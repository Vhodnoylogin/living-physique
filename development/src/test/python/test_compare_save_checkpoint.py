from copy import deepcopy
import unittest

from compare_save_checkpoint import compare_checkpoint
from test_compare_live_meal import observations


def checkpoint():
    before, _ = observations()
    before.update(worldPaused=False, inventoryOpen=False, nutritionMode=1)
    before["cached"]["reserve"] = 1 / 42
    after = deepcopy(before)
    after.update(session=8, admittedMeals=0)
    after["cached"]["incarnation"] += 1
    actor = {"id": 20, "baseId": 7, "day": 10, "nutritionDay": 10, "active": True, "admissionActive": True,
             "committedSequence": 23, "pendingCommands": 0, "reserve": 1 / 42,
             "regions": [{"condition": value} for value in before["cached"]["conditions"]]}
    saved = {"contract": "living_physique.cosave_inspection", "schemaVersion": 1, "actorFormat": "LPDF",
             "actorCodecVersion": 2, "inboxVersion": 3, "pendingReceipts": 0, "actors": [actor]}
    load = {"lifecycle": {"worldReady": True, "pidChanged": False, "generationChanged": True, "worldGeneration": 2}}
    return before, after, saved, load


class SaveCheckpointTests(unittest.TestCase):
    def test_matches_saved_bytes_and_new_session(self):
        before, after, saved, load = checkpoint()
        for version in (3, 4):
            with self.subTest(version=version):
                result = compare_checkpoint(before, after, {**saved, "inboxVersion": version}, load)
                self.assertEqual(result["persisted"]["reserve"], 1 / 42)
                self.assertTrue(result["pass"])
        for changed in ({"inboxVersion": 2}, {"inboxVersion": 5}, {"inboxVersion": 4, "pendingReceipts": 1}):
            with self.subTest(changed=changed), self.assertRaisesRegex(ValueError, "paired LP co-save with no pending"):
                compare_checkpoint(before, after, {**saved, **changed}, load)

    def test_retained_memory_and_missing_native_load_do_not_pass(self):
        before, after, saved, load = checkpoint()
        with self.assertRaisesRegex(ValueError, "cache was not replaced"):
            compare_checkpoint(before, {**after, "session": before["session"]}, saved, load)
        load["lifecycle"]["generationChanged"] = False
        with self.assertRaisesRegex(ValueError, "owned load transition"):
            compare_checkpoint(before, after, saved, load)

    def test_wrong_persisted_value_cannot_match_identical_runtime_reads(self):
        before, after, saved, load = checkpoint()
        saved["actors"][0]["reserve"] = 0
        with self.assertRaisesRegex(ValueError, "saved bytes"):
            compare_checkpoint(before, after, saved, load)

    def test_unfinished_checkpoint_and_second_credit_do_not_pass(self):
        before, after, saved, load = checkpoint()
        with self.assertRaisesRegex(ValueError, "meal was admitted again"):
            compare_checkpoint(before, {**after, "admittedMeals": 1}, saved, load)
        saved["actors"][0]["pendingCommands"] = 1
        with self.assertRaisesRegex(ValueError, "unambiguous committed player state"):
            compare_checkpoint(before, after, saved, load)


if __name__ == "__main__":
    unittest.main()
