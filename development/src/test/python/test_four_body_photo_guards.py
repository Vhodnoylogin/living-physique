"""Focused controls for the four-body photo archive brackets."""

from copy import deepcopy
import unittest

from four_body_photo_guards import CELL, INVENTORY, LOOKUP, OUTFIT, PLAYER, RACE, verify_guards


RUNTIME = "0xFE058D63"
UNWORN = "0x0007BC19"
EDITOR_ID = "00ArmorevgHinterlandCuirass1"


def fixture(mode="hinterland"):
    steps, observations, scopes, contexts = [], {}, {}, {}
    current = 0

    def append(name, tool, args, result, assertions=None, sources=()):
        nonlocal current
        steps.append({"name": name, "tool": tool, "args": args, "assert": [
            {"path": path, "equals": value} for path, value in (assertions or {}).items()]})
        context = {"section": "steps", "index": len(steps) - 1, "requestAttempt": 1, "receiptId": name}
        contexts[name] = context
        scope = []
        for source, request, response in (*sources, (tool, args, result)):
            current += 1
            scope.append((current, {"kind": "tool", "tool": source, "args": request,
                                    "result": response, "scenarioStep": context}))
        scopes[name] = scope
        observations[name] = {"response": result, "line": current}

    def papyrus(script, function, args, result, target=None):
        arguments = {"action": "call", "script": script, "function": function, "args": args, "timeoutMs": 6000}
        if target:
            arguments["self"] = {"form": target}
        return "papyrus", arguments, {"called": True, "returned": {"formId": result}}

    def armor(form, editor, equipped):
        return {"formId": form, "formType": "ARMO", "count": 1, "editorId": editor, "equipped": equipped}

    def inventory(name, reverse=False):
        items = [armor(UNWORN, "ClothesRedguardClothes", False)]
        if mode == "hinterland":
            items.append(armor(RUNTIME, EDITOR_ID, True))
        append(name, "inspect", INVENTORY, {"owner": {"formId": PLAYER["reference"]}, "items": items[::-1] if reverse else items,
                                         "count": len(items), "returned": len(items), "truncated": False},
               {"owner.formId": PLAYER["reference"], "truncated": False})

    def scene(name):
        response = {"playerLoaded": True, "cell": CELL.copy()}
        append(name, "platform", {"operation": "state.read"}, {"world": {"ready": True}, "scene": response},
               {"world.ready": True, "scene.cell.formId": CELL["formId"], "scene.cell.editorId": CELL["editorId"]},
               [("inspect", {"kind": "scene"}, deepcopy(response))])

    if mode == "hinterland":
        append(LOOKUP, "platform", {"operation": "world.read", "request": {"observation": "form.identity", "form": OUTFIT}},
               {"form": {"runtimeId": RUNTIME}}, sources=[
                   papyrus("Game", "GetFormFromFile", [0xD63, OUTFIT["plugin"]], RUNTIME),
                   ("inspect", {"kind": "refs", "formId": RUNTIME}, {"count": 1, "refs": [armor(RUNTIME, EDITOR_ID, True)]}),
               ])
    for stage in ("neutral", "trained", "rested"):
        for view in ("front", "side"):
            prefix = f"{stage}-{view}"
            scene(f"{prefix}-scene-before")
            inventory(f"{prefix}-outfit-before")
            values = {**PLAYER, "race": RACE, "sex": "female", "loaded3D": True, "weight": 50}
            append(f"{prefix}-actor", "platform", {"operation": "world.read", "request": {
                "quantity": "actor-base-weight", "actor": PLAYER}}, {"actor": {**values, "weight": 50.0}},
                {f"actor.{key}": value for key, value in values.items()},
                [papyrus("Actor", "GetRace", [], RACE, PLAYER["reference"])])
            append(f"{prefix}-original", "platform", {"operation": "object.perform", "request": {"actor": PLAYER,
                "action": "capture_fixture_photo", "photoId": f"lp-bhunp-w50-{mode}-{view}-{stage}"}},
                {"photo": {"saved": True}})
            inventory(f"{prefix}-outfit-after", reverse=True)
            scene(f"{prefix}-scene-after")
    return steps, observations, scopes, contexts


class PhotoGuardsTests(unittest.TestCase):
    def verify(self, evidence, mode="hinterland"):
        return verify_guards(*evidence, family="bhunp", weight=50, mode=mode)

    def test_orders_worn_set_by_identity_and_permits_carried_armor(self):
        proof = self.verify(fixture())
        self.assertEqual(len(proof["photoBrackets"]), 6)
        self.assertEqual(proof["outfit"]["runtimeFormId"], RUNTIME)
        for bracket in proof["photoBrackets"].values():
            self.assertEqual(bracket["wardrobeBefore"]["wornRuntimeFormIds"], [RUNTIME])
            self.assertEqual(bracket["wardrobeAfter"]["wornRuntimeFormIds"], [RUNTIME])
        self.assertIsNone(self.verify(fixture("body"), "body")["outfit"])

    def test_rejects_extra_worn_incomplete_unknown_duplicate_and_non_ascii_armor(self):
        for fault in ("extra", "incomplete", "unknown", "duplicate", "non-ascii"):
            with self.subTest(fault=fault), self.assertRaises(ValueError):
                evidence = fixture()
                inventory = evidence[1]["neutral-front-outfit-after"]["response"]
                row = inventory["items"][1]
                if fault == "extra":
                    row["equipped"] = True
                elif fault == "incomplete":
                    inventory["returned"] -= 1
                elif fault == "unknown":
                    del row["equipped"]
                elif fault == "duplicate":
                    row["formId"] = RUNTIME
                else:
                    row["formId"] = "0x０００７BC19"
                self.verify(evidence)

    def test_rejects_missing_race_and_foreign_original_sources(self):
        evidence = fixture()
        step = next(row for row in evidence[0] if row["name"] == "trained-side-actor")
        step["assert"] = [row for row in step["assert"] if row["path"] != "actor.race"]
        with self.assertRaisesRegex(ValueError, "required scenario predicate"):
            self.verify(evidence)
        for name in (LOOKUP, "trained-side-actor", "neutral-front-scene-after"):
            with self.subTest(name=name), self.assertRaisesRegex(ValueError, "one original"):
                evidence = fixture()
                evidence[2][name][0][1]["scenarioStep"] = {"receiptId": "foreign"}
                self.verify(evidence)

    def test_rejects_wrong_cell_and_photo_after_its_wardrobe_guard(self):
        evidence = fixture()
        evidence[1]["trained-front-scene-before"]["response"]["scene"]["cell"]["formId"] = "0x00032AE8"
        with self.assertRaisesRegex(ValueError, "original QASmoke"):
            self.verify(evidence)
        evidence = fixture()
        after = evidence[1]["rested-side-outfit-after"]["line"]
        evidence[1]["rested-side-original"]["line"] = after + 1
        with self.assertRaisesRegex(ValueError, "Out-of-order"):
            self.verify(evidence)


if __name__ == "__main__":
    unittest.main()
