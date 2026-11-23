"""Validate LP and RaceMenu observations bracketing each four-body photograph."""

from pathlib import Path

from build_checkpoint_steps import PLAYER
from compare_live_meal import require
from compare_player_photo_series import STAGES, WITNESSES, checkpoint, configuration, integer, number, stock_config
from live_modes.projection_oracle import REGIONS, projection_state
from stock_pacing import ROOT, exchange
from swim_morph_storage import anchor_identity


ANGLES = ("front", "side")
MOMENTS = ("before", "after")
MORPH_ROUNDING = 1e-5
STORAGE_DRIFT = 1e-6
NORD = "0x00013746"


def original_response(observations, name):
    response = observations.get(name)
    require(type(response) is dict, f"Missing original photo response {name}")
    return response


def actor_incarnation(response, identity, sex, weight, label):
    actor = response.get("actor", {})
    require(all(actor.get(key) == value for key, value in identity.items()) and actor.get("loaded3D") is True and
            actor.get("sex") == sex and actor.get("race") == NORD and
            number(actor.get("weight"), weight, weight), f"{label}: original photo actor identity, sex, race or weight changed")
    incarnation = response.get("incarnation", {})
    raw = response.get("providerObservation", {})
    handle = incarnation.get("runtimeHandle")
    require(integer(handle) and anchor_identity(raw, handle, identity) == incarnation and
            raw["refs"][0].get("baseForm") == identity["base"],
            f"{label}: original RaceMenu anchor differs from the player incarnation")
    return incarnation


def verify_shot(name, stage, body, identity, weight, observations, native, config, morph_names):
    sex = "male" if body == "himbo" else "female"
    incarnation = actor_incarnation(original_response(observations, f"{name}-actor"), identity, sex, weight, name)
    checkpoints = {}
    for moment in MOMENTS:
        raw = original_response(observations, f"{name}-lp-{moment}")
        require(type(raw.get("cached")) is dict, f"{name}: missing original LP cache")
        state = checkpoint(raw, stage, identity)
        checkpoints[moment] = {**state, "session": raw["session"]}
    before, after = checkpoints.values()
    require(all(before[key] == after[key] for key in ("session", "incarnation", "baseFormId")) and
            before["day"] <= after["day"] and before["revision"] <= after["revision"] and
            (before["revision"] != after["revision"] or before == after) and
            all(end <= start for start, end in zip(before["conditions"], after["conditions"], strict=True)) and
            (before["day"] != after["day"] or before["conditions"] == after["conditions"]),
            f"{name}: original LP checkpoints disagree across the photograph")

    common = {"schema": 1, "config": config, "profile": body}
    states = (before, after)
    seeds = exchange(native, [{**common, "op": "initial", "day": state["day"]} for state in states])
    results = exchange(native, [{**common, "op": "evaluate",
                                 "state": projection_state(seed["state"], state["conditions"], state["reserve"])}
                                for seed, state in zip(seeds, states, strict=True)])
    for result, state in zip(results, states, strict=True):
        require(result["profile"] == body and result["day"] == state["day"] and
                [result["regions"][region]["condition"] for region in REGIONS] == state["conditions"] and
                result["nutrition"]["day"] == state["nutritionDay"] and
                result["nutrition"]["reserve"] == state["reserve"] and result["nutrition"]["source"] == "off",
                f"{name}: native physics inputs differ from the original LP checkpoint")

    epsilon = config["settings"]["morphEpsilon"]
    matched = {}
    for morph in morph_names:
        expected = [row["morphs"][morph] for row in results]
        observed = []
        for moment in MOMENTS:
            label = f"{name}-morph-{moment}-{morph.lower()}"
            raw = original_response(observations, label)
            value = raw.get("morph", {}).get("value")
            require(actor_incarnation(raw, identity, sex, weight, label) == incarnation and number(value, -1, 1),
                    f"{label}: original keyed RaceMenu result changed player incarnation or value is unavailable")
            observed.append(value)
        require(abs(expected[0] - expected[1]) <= epsilon and abs(observed[0] - observed[1]) <= STORAGE_DRIFT,
                f"{name}: {morph} changed across the photograph")
        if stage == "neutral":
            require(expected == observed == [0, 0], f"{name}: neutral RaceMenu witness {morph} must be exactly zero")
        else:
            require(expected[0] * expected[1] > 0 and min(abs(value) for value in expected + observed) > epsilon and
                    all(value * target > 0 and abs(value - target) <= epsilon + MORPH_ROUNDING
                        for value, target in zip(observed, expected, strict=True)),
                    f"{name}: RaceMenu witness {morph} differs from the native condition projection")
        matched[morph] = {"native": expected, "independent": observed}

    return {"raceMenuIncarnation": incarnation, "before": before, "after": after, "morphs": matched}


def verify_projection(phase, body, actor_form, weight, observations, native, resources):
    """Use raw responses already bound to original requests by the archive collector."""
    stage, separator, angle = phase.partition("-")
    require(stage in STAGES and (not separator or angle in ANGLES), "Unknown four-body photograph phase or angle")
    require(body in WITNESSES and type(weight) is int and weight in (0, 50, 100),
            "Expected a reviewed body family and fixture weight")
    identity = PLAYER if actor_form == PLAYER["reference"] else actor_form
    require(identity == PLAYER, "Expected the exact declared four-body player and base form")
    config = stock_config(Path(resources))
    stock = stock_config(ROOT / "src/main/resources")
    saved_profiles = {profile["id"] for profile in config["profiles"]}
    stock_profiles = {profile["id"] for profile in stock["profiles"]}
    require(saved_profiles in (WITNESSES.keys(), stock_profiles) and len(saved_profiles) == len(config["profiles"]),
            "Expected the stock four-body profiles with optional stock UNP")
    stock["profiles"] = [profile for profile in stock["profiles"] if profile["id"] in saved_profiles]
    if body == "himbo":
        # The fixture is male. Its unused female selector can differ between
        # the packaged HIMBO scenarios and the source defaults.
        family = config["settings"].get("femaleProfile")
        require(family in saved_profiles - {"himbo"}, "Unknown inactive female profile in the HIMBO fixture")
        stock["settings"]["femaleProfile"] = family
    morphs = configuration(config, body, stock)
    command = [str(native)] if isinstance(native, (str, Path)) else native
    names = (phase,) if separator else tuple(f"{stage}-{angle}" for angle in ANGLES)
    shots = {name: verify_shot(name, stage, body, identity, weight, observations, command, config, morphs)
             for name in names}
    first = shots[names[0]]
    require(all(shot["raceMenuIncarnation"] == first["raceMenuIncarnation"] and
                all(shot["before"][key] == first["before"][key] for key in ("session", "incarnation", "baseFormId"))
                for shot in shots.values()), "The original photo phase crossed an LP or RaceMenu incarnation")
    if len(names) == 2:
        second = shots[names[1]]
        require(all(first["after"][key] <= second["before"][key] for key in ("day", "revision")),
                "The original front and side LP checkpoints are out of order")
    return {"phase": stage, "body": body, "actor": dict(identity), "weight": weight,
            "witnessesByRegion": WITNESSES[body], "shots": shots}
