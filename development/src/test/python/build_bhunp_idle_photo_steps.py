"""Build the same-player stock BHUNP idle photo subject for an owned SE fixture."""

import argparse
from copy import deepcopy
import json
from pathlib import Path
import re

from build_checkpoint_steps import PLAYER, equals
from build_swim_idle_steps import wait
from build_swim_series_steps import scene, step
from compare_live_meal import require
from compare_player_photo_series import IDLE_STAGES, KEY, WITNESSES
from swim_morph_storage import storage_request


CELL = "QASmoke"
CELL_FORM = "0x00032AE7"
FAMILY = "bhunp"
MORPHS = tuple(sorted(set(WITNESSES[FAMILY].values())))
IDLE_DAYS = 14
WAIT_IDS = tuple(f"lp-bhunp-idle-photo-day-{day}" for day in range(1, IDLE_DAYS + 1))
OUTFIT_EDITOR_ID = "00ArmorevgHinterlandPants1"
PHOTO_GROUP = "lp-bhunp-idle-side"
PHOTO_IDS = {stage: f"{PHOTO_GROUP}-{stage}" for stage in IDLE_STAGES}
RESTED_SOLEUS_MAXIMUM = -.10
CALF_BONES = {"NPC L Calf [LClf]", "NPC R Calf [RClf]"}
CALF_REGION = {
    "bones": ["NPC L Calf [LClf]", "NPC L Foot [Lft ]"], "paddingGameUnits": 7,
    "distanceGameUnits": 60, "imageWidthPixels": 1920, "imageHeightPixels": 1080,
    "minimumAnchorSpanPixels": 400, "maximumAnchorDriftPixels": .5,
}
OUTFIT_INSPECT_ARGS = {"kind": "inventory", "formId": PLAYER["reference"], "formType": "Armor", "limit": 100}


def perform(name, request, checks):
    return step(name, "platform", {"operation": "object.perform", "request": request}, equals(checks), timeout=25)


def lp(stage, bracket):
    name = f"{stage}-lp-{bracket}"
    checks = equals({"contract": "living_physique.actor_readback", "schemaVersion": 1,
                    "available": True, "ready": True, "hasState": True, "admissionActive": True,
                    "actorFormId": PLAYER["reference"], "cached.baseFormId": PLAYER["base"],
                    "inventoryOpen": False, "worldPaused": False, "nutritionMode": 0, "cached.nutritionSource": 0,
                    "cached.reserve": 0, "admittedMeals": 0, "pendingReceipts": 0, "cached.pendingCommands": 0})
    checks += [("session", "min", 1), ("cached.incarnation", "min", 1)]
    if stage == "neutral":
        checks.append(("cached.conditions", "equals", [0.] * 6))
    else:
        checks.extend((f"cached.conditions.{index}", "max", -.15) for index in range(6))
    return step(name, "inspect", {"kind": "living_physique_actor_v1", "actorFormId": PLAYER["reference"],
                                  "readSurvivalGlobals": False}, checks, timeout=25, poll=True)


def morph(stage, bracket, name):
    rule = ("equals", 0.0) if stage == "neutral" else ("max", RESTED_SOLEUS_MAXIMUM if name == "Soleus" else -.01)
    checks = equals({"actor.reference": PLAYER["reference"], "actor.base": PLAYER["base"], "actor.loaded3D": True,
                    "actor.sex": "female"})
    return step(f"{stage}-morph-{bracket}-{name.lower()}", "platform", storage_request(name),
                [*checks, ("morph.value", *rule)], timeout=25, poll=True)


def capture(stage, framing):
    region = {"region": deepcopy(CALF_REGION)} if framing == "calf" else {}
    return [
        scene(f"{stage}-scene-before"),
        step(f"{stage}-equipped", "inspect", dict(OUTFIT_INSPECT_ARGS),
             equals({"owner.formId": PLAYER["reference"], "truncated": False})),
        step(f"{stage}-actor", "platform", {"operation": "world.read", "request": {
            "quantity": "actor-base-weight", "actor": deepcopy(PLAYER)}},
            equals({"actor.reference": PLAYER["reference"], "actor.base": PLAYER["base"], "actor.loaded3D": True,
                    "actor.sex": "female", "actor.weight": 100})),
        perform(f"{stage}-frame", {"action": "frame_fixture_actor", "actor": deepcopy(PLAYER), "framing": {
            "targetRegion": "bone-segment" if region else "full-body", "azimuthDegrees": 90,
            "azimuthBasis": "actor-front-clockwise",
            "elevationDegrees": 0, "rollDegrees": 0, "comparisonGroup": PHOTO_GROUP,
            "framingPolicy": "fixed-camera-per-comparison-group", "includeWholeTarget": True,
            "marginFraction": .1, "background": "existing-cell", "hud": "hidden", **region}},
            {"camera.framing.completed": True}),
        lp(stage, "before"),
        *(morph(stage, "before", name) for name in MORPHS),
        perform(f"{stage}-original", {"action": "capture_fixture_photo", "actor": deepcopy(PLAYER),
            "photoId": PHOTO_IDS[stage], "format": "png", "minimumWidthPixels": 1920, "minimumHeightPixels": 1080,
            "configuration": {"morphKey": KEY, "morphs": list(MORPHS)}, "requireActualMetadata": True,
            "settleSeconds": 0, "qualityPolicy": "original-render-no-upscale"},
            {"photo.saved": True, "photo.configuration.observed": True, "photo.configuration.stableAcrossCapture": True}),
        *(morph(stage, "after", name) for name in MORPHS),
        lp(stage, "after"),
        perform(f"{stage}-restore", {"action": "restore_fixture_photography_state",
            "scope": "owned-disposable-profile", "restore": ["camera", "hud"], "leavePhysicsEnabled": True},
            {"camera.restored": True, "hud.restored": True}),
        step(f"{stage}-equipped-after", "inspect", dict(OUTFIT_INSPECT_ARGS),
             equals({"owner.formId": PLAYER["reference"], "truncated": False})),
        scene(f"{stage}-scene-after"),
    ]


def build(fixture, framing="full-body"):
    require(framing in ("full-body", "calf"), "Expected full-body or calibrated calf framing")
    require(type(fixture) is dict and set(fixture) == {"saveStem", "essSha256", "skseSha256"}
            and all(type(value) is str for value in fixture.values())
            and re.fullmatch(r"[A-Za-z0-9_-]{1,120}", fixture["saveStem"])
            and all(re.fullmatch(r"[0-9a-f]{64}", fixture[key]) for key in ("essSha256", "skseSha256")),
            "Pin the original BHUNP QASmoke ESS/SKSE fixture")
    return {"schemaVersion": 1, "name": "LP weight-100 BHUNP neutral and fourteen-day idle side photographs",
            "cell": CELL, "fixture": dict(fixture),
            "steps": [*capture("neutral", framing), *(wait(action_id) for action_id in WAIT_IDS),
                      *capture("rested", framing)]}


def verify_photo_budget(config):
    maximum = config.get("photography", {}).get("maximumPhotos")
    require(type(maximum) is int and 2 <= maximum <= 32, "Configure two available photograph slots")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--fixture", type=Path, required=True, help="JSON descriptor for the owned QASmoke ESS/SKSE")
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--framing", choices=("full-body", "calf"), default="full-body")
    parser.add_argument("--config", type=Path, help="Check the configuration can reserve both photographs")
    args = parser.parse_args()
    if args.config:
        verify_photo_budget(json.loads(args.config.read_bytes()))
    with args.output.open("x", encoding="utf-8") as output:
        json.dump(build(json.loads(args.fixture.read_bytes()), args.framing), output, indent=2, allow_nan=False)
        output.write("\n")


if __name__ == "__main__":
    main()
