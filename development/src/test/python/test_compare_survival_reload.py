from copy import deepcopy
import unittest

from compare_survival_meal_replay import owned_reload


def owned_evidence():
    save = {"stem": "OwnedSurvivalAfterMeal", "essSha256": "1" * 64, "skseSha256": "2" * 64}
    game = {"pid": 7001, "created": 123456}
    transition = {"completed": True, "saveTag": "survival-after", "beforeGame": deepcopy(game),
                  "afterGame": deepcopy(game), "worldGeneration": 3,
                  "events": [{"topic": "lifecycle", "data": {"event": phase}}
                             for phase in ("preLoadGame", "postLoadGame")],
                  "loadIntent": {"game": game, "saveTag": "survival-after", "stem": save["stem"],
                                 "files": {ext: {"sha256": save[f"{ext}Sha256"]} for ext in ("ess", "skse")},
                                 "requestAttempted": True, "acknowledged": True,
                                 "receipt": {"queued": True, "name": save["stem"]}}}
    lifecycle = {"lifecycle": {"worldReady": True, "pidChanged": False, "generationChanged": True,
                               "oldReferenceTagsInvalidated": True, "worldGeneration": 3}}
    return {"transition": transition, "lifecycle": lifecycle}, save


class SurvivalReloadTests(unittest.TestCase):
    def test_reload_is_bound_to_the_exact_pair_and_ordered_transition(self):
        capture, save = owned_evidence()
        self.assertEqual(owned_reload(capture, save), 3)
        for field in ("essSha256", "skseSha256", "stem"):
            with self.subTest(field=field), self.assertRaisesRegex(ValueError, "exact after-meal save"):
                owned_reload(capture, {**save, field: "different"})
        capture["transition"]["events"].reverse()
        with self.assertRaisesRegex(ValueError, "exact after-meal save"):
            owned_reload(capture, save)

    def test_load_restart_or_stale_world_cannot_satisfy_the_probe(self):
        capture, save = owned_evidence()
        capture["transition"]["afterGame"]["created"] += 1
        with self.assertRaisesRegex(ValueError, "exact after-meal save"):
            owned_reload(capture, save)
        capture, save = owned_evidence()
        capture["lifecycle"]["lifecycle"]["worldGeneration"] -= 1
        with self.assertRaisesRegex(ValueError, "ready-world"):
            owned_reload(capture, save)


if __name__ == "__main__":
    unittest.main()
