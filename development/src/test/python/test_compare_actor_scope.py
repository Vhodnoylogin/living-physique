from copy import deepcopy
import unittest

from actor_scope_matrix import compare_case, configurations, validate_fixture


FIXTURE = {"cell": "0x00032AE7", "actors": {"player": {"reference": "0x00000014", "base": "0x00000007"},
    "companion": {"reference": "0x000A2C94", "base": "0x000A2C8E"},
    "npc": {"reference": "0x00013480", "base": "0x00013475"}}}
STOCK = {"enabled": True, "nutrition": {"mode": "off"}, "actors": {"player": True, "companions": False, "otherNPCs": False}}
CHECKSUM = "5" * 64


def capture(overlay, expected):
    frame = {"settingsSha256": CHECKSUM, "startupLine": "Deferred simulation ready: 0 saved actors; " +
             ", ".join(f"{key}={str(value).lower()}" for key, value in overlay["actors"].items()), "actors": {}}
    for role, identity in FIXTURE["actors"].items():
        engine = {"count": 1, "refs": [{"formId": identity["reference"], "formType": "ACHR",
            "base": {"formId": identity["base"]}, "cell": {"formId": FIXTURE["cell"]},
            "actor": {"loaded3D": True, "alive": True, "playerTeammate": role == "companion"}}]}
        value = {"contract": "living_physique.actor_readback", "schemaVersion": 1, "actorFormId": identity["reference"],
                 "available": True, "ready": True, "inventoryOpen": False, "worldPaused": False, "nutritionMode": 0,
                 "hasState": expected[role], "admissionActive": expected[role], "session": 7}
        if expected[role]:
            value["cached"] = {"baseFormId": identity["base"], "incarnation": 4, "conditions": [0] * 6}
        frame["actors"][role] = {"before": engine, "after": deepcopy(engine), "readback": value}
    return frame


class ActorScopeTests(unittest.TestCase):
    def test_cold_scope_matrix_covers_all_switches_without_modifying_shipped_settings(self):
        rows = list(configurations(STOCK))
        self.assertEqual(len(rows), 8)
        self.assertEqual(STOCK["actors"], {"player": True, "companions": False, "otherNPCs": False})
        self.assertEqual({name: tuple(expected.values()) for name, _, expected in rows}, {
            "scope-000": (False, False, False), "scope-001": (False, False, True),
            "scope-010": (False, True, False), "scope-011": (False, True, True),
            "scope-100": (True, False, False), "scope-101": (True, False, True),
            "scope-110": (True, True, False), "scope-111": (True, True, True)})
        for _, overlay, expected in rows:
            self.assertEqual(compare_case(capture(overlay, expected), FIXTURE, overlay, CHECKSUM, expected), expected)

    def test_other_npcs_does_not_admit_companions_or_accept_a_legacy_log(self):
        _, overlay, expected = list(configurations(STOCK))[1]
        inclusive = {**expected, "companion": True}
        with self.assertRaisesRegex(ValueError, "companion: actual cold-start admission"):
            compare_case(capture(overlay, inclusive), FIXTURE, overlay, CHECKSUM, expected)
        frame = capture(overlay, expected)
        frame["startupLine"] = frame["startupLine"].replace("otherNPCs=", "allNPCs=")
        with self.assertRaisesRegex(ValueError, "exact installed scope"):
            compare_case(frame, FIXTURE, overlay, CHECKSUM, expected)

    def test_legacy_settings_and_startup_retained_with_inclusive_scope(self):
        overlay = {**STOCK, "actors": {"player": False, "companions": False, "allNPCs": True}}
        expected = {"player": False, "companion": True, "npc": True}
        frame = capture(overlay, expected)
        self.assertEqual(compare_case(frame, FIXTURE, overlay, CHECKSUM, expected), expected)
        frame["startupLine"] = frame["startupLine"].replace("companions=false, allNPCs=", "companions=true, otherNPCs=")
        self.assertEqual(compare_case(frame, FIXTURE, overlay, CHECKSUM, expected), expected)

    def test_canonical_other_npcs_supersedes_the_legacy_switch(self):
        _, overlay, expected = list(configurations(STOCK))[2]
        frame = capture(overlay, expected)
        overlay["actors"]["allNPCs"] = True
        self.assertEqual(compare_case(frame, FIXTURE, overlay, CHECKSUM, expected), expected)

    def test_disabled_actor_still_requires_independent_living_loaded_identity(self):
        _, overlay, expected = list(configurations(STOCK))[2]
        for field, value in (("alive", False), ("loaded3D", False), ("playerTeammate", True)):
            frame = capture(overlay, expected)
            frame["actors"]["npc"]["after"]["refs"][0]["actor"][field] = value
            with self.subTest(field=field), self.assertRaises(ValueError):
                compare_case(frame, FIXTURE, overlay, CHECKSUM, expected)

    def test_rejects_duplicate_fixture_roles_wrong_loaded_settings_and_stale_session(self):
        fixture = deepcopy(FIXTURE)
        fixture["actors"]["npc"] = dict(FIXTURE["actors"]["companion"])
        with self.assertRaisesRegex(ValueError, "distinct"):
            validate_fixture(fixture)
        _, overlay, expected = list(configurations(STOCK))[-1]
        frame = capture(overlay, expected)
        with self.assertRaisesRegex(ValueError, "exact case settings"):
            compare_case(frame, FIXTURE, overlay, "0" * 64, expected)
        prior_save = deepcopy(frame)
        prior_save["startupLine"] = prior_save["startupLine"].replace("0 saved", "3 saved")
        with self.assertRaisesRegex(ValueError, "empty"):
            compare_case(prior_save, FIXTURE, overlay, CHECKSUM, expected)
        frame["actors"]["npc"]["readback"]["session"] = 8
        with self.assertRaisesRegex(ValueError, "same LP session"):
            compare_case(frame, FIXTURE, overlay, CHECKSUM, expected)


if __name__ == "__main__":
    unittest.main()
