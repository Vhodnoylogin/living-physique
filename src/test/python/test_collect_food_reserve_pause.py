"""Bind food credit to sampled native Inventory pause and item evidence."""

from copy import deepcopy
import unittest

from collect_food_reserve_attempt import APPLE, PLAYER, collect_meal, validate_phase


CELL = "0x00032AE7"


def raw_sample(sample, count):
    return {"contract": "devbench.inventory_menu", "schemaVersion": 1, "phase": "skse_ui_task",
            "sampleId": sample, "worldPaused": True, "worldCellFormId": CELL,
            "item": {"formId": APPLE, "formType": "ALCH", "ownerFormId": PLAYER["reference"],
                     "count": count, "food": True, "poison": False},
            "inventory": {"open": True, "pausesGame": True, "freezeFramePause": False, "inputBlocked": False,
                          "selection": {"status": "selected", "formId": APPLE}}}


def observation(raw):
    fields = ("sampleId", "worldPaused", "worldCellFormId", "item")
    return {"menu": {**raw["inventory"], **{key: deepcopy(raw[key]) for key in fields}}, "providerObservation": raw}


def fixture():
    context = {"name": "consume-apple-1", "requestAttempt": 1}
    request = {"domain": "se-gameplay", "action": "inventory-consume-selected", "itemFormId": APPLE,
               "actionId": "lp-food-consume-1", "skyUi": True}
    wire = {"device": "keyboard", "action": "tapUi", "key": 28, "owner": "autotest-synthetic", "durationMs": 50}
    ack = {"accepted": True, "released": True}
    before, other, after = raw_sample(101, 8), raw_sample(103, 8), raw_sample(108, 7)
    response = {"beforeObservation": observation(before), "afterObservation": observation(after), "inputReceipt": ack}
    action = {"status": "completed", "inputState": "acknowledged", "keyboardNeutral": True, "request": request,
              "result": response, "input": wire, "inputReceipt": ack, "beforeDispatchObservation": response["beforeObservation"]}

    def tool(name, args, result):
        return {"kind": "tool", "tool": name, "args": args, "result": result, "scenarioStep": context}

    phase = [(19, tool("inventory_menu", {"itemFormId": APPLE, "navigation": True}, before)),
             (20, tool("input", wire, ack)), (21, tool("inventory_menu", {"itemFormId": APPLE}, other)),
             (22, tool("inventory_menu", {"itemFormId": APPLE}, after))]
    return phase, {"args": {"request": request}}, context, 23, response, {"seInventoryActions": {request["actionId"]: action}}


class FoodReservePauseTests(unittest.TestCase):
    def test_ordered_native_probes_surround_exact_one_tap_and_count_decrement(self):
        case = fixture()
        validate_phase("consume-apple-1", case[0])
        self.assertEqual(collect_meal(*case, 1, CELL, 96), {"tapLine": 20, "samples": [
            {"line": 19, "sampleId": 101, "count": 8}, {"line": 21, "sampleId": 103, "count": 8},
            {"line": 22, "sampleId": 108, "count": 7}]})

    def test_rejects_a_double_tap_even_if_the_accepted_count_is_right(self):
        phase, step, context, accepted, response, state = fixture()
        duplicate = deepcopy(phase[1][1])
        duplicate["scenarioStep"]["requestAttempt"] += 1
        phase[2:] = [(21, duplicate), *((line + 1, row) for line, row in phase[2:])]
        with self.assertRaisesRegex(ValueError, "One original food tap"):
            collect_meal(phase, step, context, accepted + 1, response, state, 1, CELL)

    def test_rejects_missing_reordered_and_stale_samples(self):
        for change in (lambda rows: rows.pop(0), lambda rows: rows.pop(),
                       lambda rows: rows.__setitem__(0, (24, rows[0][1])),
                       lambda rows: rows[2][1]["result"].update(sampleId=101),
                       lambda rows: rows[2][1].update(kind="tool-error")):
            with self.subTest(change=change):
                case = fixture()
                change(case[0])
                with self.assertRaises(ValueError):
                    collect_meal(*case, 1, CELL)
        with self.assertRaisesRegex(ValueError, "reused a stale sample"):
            collect_meal(*fixture(), 1, CELL, 101)

    def test_rejects_any_contradictory_native_probe_inside_bracket(self):
        for path, value in (((), {"worldPaused": False}), ((), {"worldCellFormId": "0x00000028"}),
                            (("inventory",), {"open": False}), (("inventory",), {"inputBlocked": True}),
                            (("inventory",), {"pausesGame": False}), (("item",), {"count": 7}),
                            (("item",), {"count": 8.0}), (("item",), {"ownerFormId": "0x00000015"}),
                            (("item",), {"formId": "0x00064B2F"})):
            with self.subTest(path=path, value=value):
                case = fixture()
                probe = case[0][2][1]["result"]
                if path:
                    probe = probe[path[0]]
                probe.update(value)
                with self.assertRaisesRegex(ValueError, "Original Inventory sample"):
                    collect_meal(*case, 1, CELL)

    def test_rejects_aggregate_sample_disagreement_even_when_linked(self):
        case = fixture()
        case[4]["afterObservation"]["menu"]["item"]["count"] = 8
        with self.assertRaisesRegex(ValueError, "disagrees with its original native sample"):
            collect_meal(*case, 1, CELL)


if __name__ == "__main__":
    unittest.main()
