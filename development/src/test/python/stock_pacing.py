"""Replay stock workout and nutrition scenarios in the native CLI and packaged WASM."""

from __future__ import annotations

import argparse
from copy import deepcopy
from hashlib import sha256
import json
import math
from pathlib import Path
import subprocess


ROOT = Path(__file__).resolve().parents[3]
TOLERANCE = 2e-12
FAMILIES = ("himbo", "cbbe", "3ba", "bhunp")


def read(path):
    return json.loads(path.read_bytes())


def pin(path):
    return {"path": str(path.resolve()), "sha256": sha256(path.read_bytes()).hexdigest()}


def exchange(command, requests):
    payload = "".join(json.dumps(request, allow_nan=False) + "\n" for request in requests)
    process = subprocess.run(command, input=payload, encoding="utf-8", capture_output=True,
                             check=True, timeout=30)
    responses = [json.loads(line) for line in process.stdout.splitlines()]
    if len(responses) != len(requests) or any(response.get("ok") is not True for response in responses):
        raise ValueError(f"Workbench rejected {command[0]} requests: {responses[:2]}")
    return responses


def require(condition, description):
    if not condition:
        raise ValueError(description)


def maximum_difference(left, right, path="response"):
    if path == "response.state":
        # Native libc and Emscripten can round exp differently. Decode and
        # compare the full numerical result with tolerance instead of LPST bytes.
        return 0.0
    if type(left) in (float, int) and type(right) in (float, int):
        difference = abs(left - right)
        require(math.isfinite(difference) and difference <= TOLERANCE, f"Mismatch at {path}: {left} != {right}")
        return difference
    require(type(left) is type(right), f"Different value types at {path}")
    if isinstance(left, dict):
        require(left.keys() == right.keys(), f"Different fields at {path}")
        return max((maximum_difference(left[key], right[key], f"{path}.{key}") for key in left), default=0.0)
    require(left == right, f"Mismatch at {path}: {left} != {right}")
    return 0.0


def conditions(result):
    return {name: value["condition"] for name, value in result["regions"].items()}


def reserve(result):
    return result["nutrition"]["reserve"]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--native", type=Path, required=True)
    parser.add_argument("--wasm-plugin", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    resources = ROOT / "src/main/resources"
    settings_path = resources / "settings.json"
    profiles = sorted((resources / "profiles").glob("*.json"))
    scenario_path = ROOT / "src/test/resources/stock-pacing.json"
    scenario = read(scenario_path)["states"]
    configuration = {"settings": read(settings_path), "profiles": [read(path) for path in profiles]}
    require(configuration["settings"]["nutrition"]["mode"] == "off", "Expected optional nutrition off by default")
    native = [str(args.native.resolve())]
    requests, responses = [], []

    def call(config, profile, event, prior=None):
        request = {"schema": 1, "config": config, "profile": profile, **event}
        if prior is not None:
            request["state"] = prior["state"]
        result = exchange(native, [request])[0]
        requests.append(request)
        responses.append(result)
        return result

    def replay(steps, config=configuration):
        result = call(config, "himbo", {"op": "initial", "day": 0})
        for step in steps:
            result = call(config, "himbo", step, result)
        return result

    fitness = {name: replay(steps) for name, steps in scenario.items()}
    fitness["afterTrainingThenIdle"] = call(configuration, "himbo", {"op": "advance", "day": 61}, fitness["trained"])
    require(all(value == 0 for value in conditions(fitness["neutral"]).values()), "Neutral actor changed")
    require(all(0 < value < 1 for value in conditions(fitness["trained"]).values()), "Workout did not develop all six regions below saturation")
    for name in ("rested", "afterTrainingThenIdle"):
        require(all(-1 < value < 0 for value in conditions(fitness[name]).values()), f"{name} did not drop below baseline")
    require(all(reserve(result) == 0 for result in fitness.values()), "Fitness unexpectedly changed nutrition")
    projections = {profile: {name: call(configuration, profile, {"op": "evaluate"}, result)
                             for name, result in fitness.items()} for profile in FAMILIES}
    for profile, states in projections.items():
        require(not any(states["neutral"]["morphs"].values()), f"{profile} did not project neutral")
        require(states["trained"]["morphs"] != states["rested"]["morphs"], f"{profile} workout and idle project identically")

    standalone = deepcopy(configuration)
    standalone["settings"]["nutrition"]["mode"] = "standalone"
    feed = {"op": "feed", "day": 0, "portions": standalone["settings"]["nutrition"]["foodPortion"]}
    fed = replay([feed], standalone)
    exercise = call(standalone, "himbo", {"op": "activity", "day": 0, "activity": "swim", "units": 300}, fed)
    starved = call(standalone, "himbo", {"op": "advance", "day": 7}, fed)
    require(0 < reserve(exercise) < reserve(fed) and reserve(starved) < 0, "Unexpected standalone meal/exercise/fast response")
    require(conditions(fed) == conditions(fitness["neutral"]), "A meal changed muscle condition")
    meals = [{**feed, "day": day, "portions": 6} for day in range(1, 8)]
    overfed = replay(meals, standalone)
    training_meals = []
    for meal in meals:
        training_meals.extend((meal, {"op": "activity", "day": meal["day"], "activity": "swim", "units": 300}))
    overfed_with_exercise = replay(training_meals, standalone)
    require(overfed["day"] == overfed_with_exercise["day"] == 7 and
            0 < reserve(overfed_with_exercise) < reserve(overfed) < 1,
            "The same sustained surplus did not retain less reserve with exercise")
    maximum_difference(conditions(overfed), conditions(starved), "equal-time muscle condition")
    nutrition_projections = {profile: {name: call(standalone, profile, {"op": "evaluate"}, result)
                                      for name, result in (("overfed", overfed), ("starved", starved))}
                             for profile in FAMILIES}
    for profile, states in nutrition_projections.items():
        require(states["overfed"]["morphs"] != states["starved"]["morphs"],
                f"{profile} nutrition did not change its projection at equal muscle condition")

    survival = deepcopy(configuration)
    survival["settings"]["nutrition"]["mode"] = "survival"
    hungry = {"available": True, "enabled": True, "hunger": 0.55, "wellFedThreshold": 0.20}
    well_fed = {**hungry, "hunger": 0.10}
    normal_meal = replay([{**feed, "survival": hungry}], survival)
    surplus = replay([{**feed, "survival": well_fed}], survival)
    deprivation = call(survival, "himbo", {"op": "advance", "day": 7, "survival": hungry}, surplus)
    unavailable = call(survival, "himbo", {"op": "advance", "day": 7}, surplus)
    require(normal_meal["nutrition"]["source"] == "survival" and reserve(normal_meal) == 0 and reserve(surplus) > 0,
            "Survival meal gate did not distinguish hungry and well-fed")
    require(reserve(deprivation) < 0 and reserve(unavailable) == reserve(surplus) and
            unavailable["nutrition"]["source"] == "unavailable", "Survival source loss or deprivation diverged")

    plugin = args.wasm_plugin.resolve()
    transport = Path(__file__).with_name("live_modes") / "wasm_oracle.cjs"
    wasm = exchange(["node", str(transport), str(plugin)], requests)
    maximum = max(maximum_difference(left, right) for left, right in zip(responses, wasm, strict=True))
    report = {"passed": True, "requestsPerBackend": len(requests), "maximumNumericDifference": maximum,
              "inputs": [pin(path) for path in (args.native, plugin / "kernel.js", plugin / "workbench.js",
                                               settings_path, scenario_path, *profiles)],
              "fitness": fitness, "projections": projections, "nutritionProjections": nutrition_projections,
              "standalone": {"fed": fed, "exercise": exercise, "starved": starved,
                             "overfed": overfed, "overfedWithExercise": overfed_with_exercise},
              "survival": {"normalMeal": normal_meal, "surplus": surplus, "deprivation": deprivation,
                           "unavailable": unavailable, "hungrySample": hungry, "wellFedSample": well_fed},
              "scope": "Portable numerical acceptance with supplied actions and Survival samples. Engine delivery, appearance, and hunger timing require game evidence."}
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(report, indent=2, allow_nan=False) + "\n", encoding="utf-8")
    print(f"{len(requests)} workbench requests per backend, maximum numeric difference {maximum:g}")


if __name__ == "__main__":
    main()
