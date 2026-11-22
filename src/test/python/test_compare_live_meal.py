from copy import deepcopy
import unittest

from compare_live_meal import validate_pair


APPLE = "0x00064B2E"


def observations():
    before = {"contract": "living_physique.actor_readback", "schemaVersion": 1, "actorFormId": "0x00000014",
              "session": 7, "admittedMeals": 12, "nutritionMode": 2, "ready": True, "available": True,
              "hasState": True, "admissionActive": True, "worldPaused": True, "inventoryOpen": True,
              "pendingReceipts": 0, "cached": {"incarnation": 9, "baseFormId": "0x00000007", "day": 10,
                                               "nutritionDay": 10, "pendingCommands": 0, "reserve": 0,
                                               "conditions": [0.2, 0, 0, 0, 0, -0.1]}}
    after = deepcopy(before)
    after["admittedMeals"] += 1
    after["lastAdmittedMeal"] = {"foodFormId": APPLE, "day": 10,
                                "survival": {"available": True, "enabled": True, "modeKnown": True,
                                             "hunger": 0.2, "wellFedThreshold": 0.2}}
    return before, after


class ReadbackTests(unittest.TestCase):
    def test_boundary_equality_counts_as_hunger_relief(self):
        before, after = observations()
        self.assertEqual(validate_pair(before, after, APPLE, True, "hungry"), after["lastAdmittedMeal"]["survival"])
        with self.assertRaisesRegex(ValueError, "Survival band"):
            validate_pair(before, after, APPLE, True, "well-fed")

    def test_missing_or_stale_effect_cannot_be_covered_by_a_count(self):
        before, after = observations()
        for field, value in (("worldPaused", False), ("pendingReceipts", 1), ("session", 8), ("admittedMeals", 14)):
            with self.subTest(field=field), self.assertRaises(ValueError):
                validate_pair(before, {**after, field: value}, APPLE, True, "hungry")
        with self.assertRaisesRegex(ValueError, "pending work"):
            validate_pair(before, {**after, "cached": {**after["cached"], "pendingCommands": 1}}, APPLE, True, "hungry")

    def test_changed_actor_and_calendar_do_not_compare(self):
        before, after = observations()
        for fields in ({"incarnation": 10}, {"baseFormId": "0x00000034"}, {"day": 11, "nutritionDay": 11},
                       {"conditions": [0.1] * 6}):
            with self.subTest(fields=fields), self.assertRaisesRegex(ValueError, "identity, mode, calendar or muscle"):
                validate_pair(before, {**after, "cached": {**after["cached"], **fields}}, APPLE, True, "hungry")

    def test_current_bethesda_globals_cannot_substitute_for_the_prepared_sample(self):
        before, after = observations()
        after["officialSurvivalGlobals"] = {"providerLoaded": True, "hunger": 0, "maximum": 100, "stage1": 20}
        with self.assertRaisesRegex(ValueError, "Survival band"):
            validate_pair(before, after, APPLE, True, "well-fed")
        after["lastAdmittedMeal"]["survival"]["available"] = False
        with self.assertRaisesRegex(ValueError, "not verified at preparation"):
            validate_pair(before, after, APPLE, True, "hungry")

    def test_unmatched_item_and_nonfood_credit_are_refused(self):
        before, after = observations()
        potion = "0x0003EADD"
        with self.assertRaisesRegex(ValueError, "does not match"):
            validate_pair(before, after, potion, True, "hungry")
        with self.assertRaisesRegex(ValueError, "exactly one"):
            validate_pair(before, after, potion, False)
        self.assertIsNone(validate_pair(before, before, potion, False))

    def test_observed_clock_accounts_for_lag_only_on_the_standalone_food_path(self):
        before, after = observations()
        for payload in (before, after):
            payload["nutritionMode"] = 1
        after["cached"].update(day=10.001, nutritionDay=10.001)
        after["lastAdmittedMeal"]["day"] = 10.001
        self.assertEqual(validate_pair(before, after, APPLE, True, observed_clock=True),
                         after["lastAdmittedMeal"]["survival"])
        with self.assertRaisesRegex(ValueError, "calendar"):
            validate_pair(before, after, APPLE, True)
        after["lastAdmittedMeal"]["day"] = 10.
        with self.assertRaisesRegex(ValueError, "committed day"):
            validate_pair(before, after, APPLE, True, observed_clock=True)
        with self.assertRaisesRegex(ValueError, "requires standalone food"):
            validate_pair(before, before, APPLE, False, observed_clock=True)


if __name__ == "__main__":
    unittest.main()
