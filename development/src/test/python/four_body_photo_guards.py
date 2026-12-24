"""Bind four-body photo brackets to original player, cell and wardrobe observations."""

import re

from compare_live_meal import require
from scenario_receipts import canonical


PLAYER = {"reference": "0x00000014", "base": "0x00000007"}
RACE = "0x00013746"
CELL = {"formId": "0x00032AE7", "editorId": "QASmoke"}
LOOKUP = "outfit-record-identity"
OUTFIT = {"plugin": "evgHinterlandRanger.esp", "localId": "000D63", "type": "ARMO"}
FAMILIES = ("himbo", "cbbe", "3ba", "bhunp")
STAGES = ("neutral", "trained", "rested")
VIEWS = ("front", "side")
FORM = re.compile(r"0x[0-9A-F]{8}", re.ASCII)
INVENTORY = {"kind": "inventory", "formId": PLAYER["reference"], "formType": "Armor", "limit": 100}
ACTOR = {"operation": "world.read", "request": {"quantity": "actor-base-weight", "actor": PLAYER}}


def is_form_id(value):
    return isinstance(value, str) and FORM.fullmatch(value) is not None and value != "0x00000000"


def worn_armor(result, expected):
    items = result.get("items")
    require(result.get("owner", {}).get("formId") == PLAYER["reference"] and result.get("truncated") is False
            and isinstance(items, list) and type(result.get("count")) is int and type(result.get("returned")) is int
            and result["count"] == result["returned"] == len(items), "Incomplete original player armor inventory")
    seen, worn = set(), {}
    for item in items:
        require(isinstance(item, dict) and is_form_id(item.get("formId")) and item.get("formType") == "ARMO"
                and type(item.get("count")) is int and item["count"] > 0 and type(item.get("equipped")) is bool,
                "Armor row lacks its canonical form, quantity or worn state")
        form = item["formId"]
        require(form not in seen, "Duplicate armor form in the original inventory")
        seen.add(form)
        if item["equipped"]:
            worn[form] = item.get("editorId")
    require(worn == expected, f"Unexpected original worn armor: expected {expected}, observed {worn}")
    return sorted(worn)


def predicates(step, **fields):
    rules = {canonical(row) for row in step.get("assert", [])}
    require(all(canonical({"path": path, "equals": value}) in rules for path, value in fields.items()),
            f"Missing a required scenario predicate for {step['name']}")


def papyrus(script, function, args, form, actor=None):
    def matches(request, reply):
        return (request.get("action") == "call" and request.get("script") == script
                and request.get("function") == function and request.get("args") == args
                and request.get("self") == actor and reply.get("called") is True
                and isinstance(reply.get("returned"), dict) and reply["returned"].get("formId") == form)

    return matches


def source_line(rows, context, accepted, tool, matches, label):
    found = [line for line, row in rows if line < accepted and row.get("scenarioStep") == context
             and row.get("kind") == "tool" and row.get("tool") == tool
             and matches(row.get("args", {}), row.get("result", {}))]
    require(len(found) == 1, f"Expected one original {label} observation before its accepted response")
    return found[0]


def resolve_outfit(read, family):
    args = {"operation": "world.read", "request": {"observation": "form.identity", "form": OUTFIT}}
    step, response, accepted, original = read(LOOKUP)
    require(step["tool"] == "platform" and step["args"] == args, "Unexpected outfit FormKey declaration")
    runtime = response.get("form", {}).get("runtimeId")
    local = int(OUTFIT["localId"], 16)
    require(is_form_id(runtime) and int(runtime, 16) >> 24 == 0xFE and int(runtime, 16) & 0xFFF == local,
            "Resolved cuirass must match the light-plugin local ID")
    editor = ("" if family == "himbo" else "00") + "ArmorevgHinterlandCuirass1"
    resolve_line = original("papyrus", papyrus("Game", "GetFormFromFile", [local, OUTFIT["plugin"]], runtime),
                            "Game.GetFormFromFile")

    def armor(request, result):
        rows = result.get("refs")
        return (request == {"kind": "refs", "formId": runtime} and type(result.get("count")) is int
                and result["count"] == 1 and isinstance(rows, list) and len(rows) == 1
                and all(isinstance(row, dict) and row.get("formId") == runtime and row.get("formType") == "ARMO"
                        and row.get("editorId") == editor for row in rows))

    record_line = original("inspect", armor, "resolved cuirass ARMO editor ID")
    require(resolve_line < record_line, "Cuirass record read precedes the native resolution")
    return {runtime: editor}, {"acceptedLine": accepted, "formIdentityLine": resolve_line,
                               "recordEditorLine": record_line, "runtimeFormId": runtime, "editorId": editor}


def verify_guards(steps, observations, scopes, contexts, *, family, weight, mode):
    """Verify six accepted photo brackets from LP's collect_accepted_steps output.

    The caller pins the complete scenario, original run, fixture and executor. The
    returned line numbers identify original observations in steps.jsonl.
    """
    require(family in FAMILIES and type(weight) is int and weight in (0, 50, 100) and mode in ("body", "hinterland"),
            "Unsupported four-body photo subject")
    by_name = {step["name"]: step for step in steps}
    require(len(by_name) == len(steps), "Duplicate scenario step name")
    photos = {f"{stage}-{view}-original" for stage in STAGES for view in VIEWS}
    require({step["name"] for step in steps if step["args"].get("request", {}).get("action") == "capture_fixture_photo"}
            == photos, "Expected exactly the six declared original photos")

    def read(name):
        require(name in by_name and name in observations and name in scopes and name in contexts,
                f"Missing an accepted original photo guard for {name}")
        item = observations[name]
        line = item.get("line")
        require(type(line) is int and line > 0 and isinstance(item.get("response"), dict),
                f"Malformed accepted observation for {name}")

        def original(tool, matches, label):
            return source_line(scopes[name], contexts[name], line, tool, matches, label)

        return by_name[name], item["response"], line, original

    def scene(name):
        step, response, accepted, original = read(name)
        require(step["tool"] == "platform" and step["args"] == {"operation": "state.read"},
                "Unexpected photo scene declaration")
        predicates(step, **{"world.ready": True, "scene.cell.formId": CELL["formId"],
                            "scene.cell.editorId": CELL["editorId"]})
        actual = response.get("scene", {})
        require(response.get("world", {}).get("ready") is True and actual.get("playerLoaded") is True
                and all(actual.get("cell", {}).get(key) == value for key, value in CELL.items()),
                "Expected the loaded player in the original QASmoke scene")
        native = original("inspect", lambda args, result: args == {"kind": "scene"}
                          and canonical(result) == canonical(actual), "QASmoke scene")
        return {"acceptedLine": accepted, "nativeSceneLine": native}

    def actor(name):
        step, response, accepted, original = read(name)
        require(step["tool"] == "platform" and step["args"] == ACTOR, "Unexpected photo actor declaration")
        declared = {**PLAYER, "loaded3D": True, "race": RACE, "sex": "male" if family == "himbo" else "female",
                    "weight": weight}
        predicates(step, **{f"actor.{key}": value for key, value in declared.items()})
        actual = response.get("actor", {})
        require(type(actual.get("weight")) in (int, float) and actual.get("loaded3D") is True
                and all(actual.get(key) == value for key, value in declared.items()),
                "Original actor does not match the Nord player, sex and weight required for the photo")
        native = original("papyrus", papyrus("Actor", "GetRace", [], RACE, {"form": PLAYER["reference"]}),
                          "current player race")
        return {"acceptedLine": accepted, "nativeRaceLine": native}

    def inventory(name):
        step, response, accepted, _ = read(name)
        require(step["tool"] == "inspect" and step["args"] == INVENTORY, "Unexpected photo armor declaration")
        predicates(step, **{"owner.formId": PLAYER["reference"], "truncated": False})
        return {"acceptedLine": accepted, "wornRuntimeFormIds": worn_armor(response, expected)}

    expected, outfit = resolve_outfit(read, family) if mode == "hinterland" else ({}, None)
    require(mode == "hinterland" or LOOKUP not in by_name, "Body-only scenario unexpectedly resolves outfit armor")
    previous = outfit["acceptedLine"] if outfit else 0
    brackets = {}
    for stage in STAGES:
        for view in VIEWS:
            prefix = f"{stage}-{view}"
            step, response, photo_line, _ = read(f"{prefix}-original")
            request = step["args"].get("request", {})
            photo_id = f"lp-{family}-w{weight}-{mode}-{view}-{stage}"
            require(step["tool"] == "platform" and step["args"].get("operation") == "object.perform"
                    and request.get("actor") == PLAYER and request.get("photoId") == photo_id
                    and response.get("photo", {}).get("saved") is True, "Unexpected original photo identity")
            bracket = {"sceneBefore": scene(f"{prefix}-scene-before"), "wardrobeBefore": inventory(f"{prefix}-outfit-before"),
                       "actor": actor(f"{prefix}-actor"), "photo": {"acceptedLine": photo_line, "id": photo_id},
                       "wardrobeAfter": inventory(f"{prefix}-outfit-after"), "sceneAfter": scene(f"{prefix}-scene-after")}
            for witness in bracket.values():
                accepted = witness["acceptedLine"]
                original = witness.get("nativeSceneLine", witness.get("nativeRaceLine", accepted))
                require(previous < original <= accepted, f"Out-of-order original photo bracket for {prefix}")
                previous = accepted
            brackets[prefix] = bracket
    return {"family": family, "weight": weight, "mode": mode, "cell": CELL.copy(), "race": RACE,
            "outfit": outfit, "photoBrackets": brackets}
