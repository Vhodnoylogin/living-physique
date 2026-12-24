"""Reproduce temporal-aggregation counterexamples with the actual native core.

This is an offline design check, not an NPC implementation or a performance test.
The JSONL CLI owns all state updates and formulas; Python only submits events.
"""
from __future__ import annotations

import argparse
import copy
import hashlib
import json
import math
from pathlib import Path
import queue
import subprocess
import threading


def digest(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--native", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    root = Path(__file__).resolve().parents[3]
    resources = root / "src/main/resources"
    config = {"settings": json.loads((resources / "settings.json").read_text(encoding="utf-8")),
              "profiles": [json.loads(p.read_text(encoding="utf-8"))
                           for p in sorted((resources / "profiles").glob("*.json"))]}
    # Explicit test-only integration activity makes the accepted units readable.
    # Do not add this activity to the shipped settings.
    config["settings"]["activities"]["probe"] = {
        "scale": 1.0, "regions": {"arms": 1.0}, "energyPerUnit": 1.0}
    process = subprocess.Popen([str(args.native.resolve())], stdin=subprocess.PIPE,
                               stdout=subprocess.PIPE, text=True, encoding="utf-8")
    requests: queue.Queue = queue.Queue()
    responses: queue.Queue = queue.Queue()

    def exchange() -> None:
        try:
            while True:
                request = requests.get()
                if request is None:
                    break
                process.stdin.write(request + "\n")
                process.stdin.flush()
                line = process.stdout.readline()
                if not line:
                    raise RuntimeError("native CLI ended before returning its response")
                responses.put(json.loads(line))
        except Exception as error:
            responses.put(error)
        finally:
            process.stdin.close()

    worker = threading.Thread(target=exchange, daemon=True)
    worker.start()
    calls = 0

    def call(configuration: dict, op: str, state: dict | None = None, **fields) -> dict:
        nonlocal calls
        request = {"schema": 1, "config": configuration, "profile": "himbo", "op": op, **fields}
        if state is not None:
            request["state"] = state["state"]
        requests.put(json.dumps(request, separators=(",", ":")))
        try:
            response = responses.get(timeout=10)
        except queue.Empty as error:
            raise TimeoutError("native CLI response exceeded 10 seconds") from error
        if isinstance(response, Exception):
            raise response
        if not response.get("ok"):
            raise RuntimeError(response)
        calls += 1
        return response

    def replay(configuration: dict, events: list[dict]) -> dict:
        state = call(configuration, "initial", day=0)
        for event in events:
            state = call(configuration, state=state, **event)
        return state

    def train(day: float, units: float) -> dict:
        return {"op": "activity", "day": day, "activity": "probe", "units": units}

    def arms(state: dict) -> float:
        return state["regions"]["arms"]["condition"]

    results: list[dict] = []
    try:
        spread = replay(config, [train(0, 1), train(1, 1), {"op": "advance", "day": 2}])
        lumped = replay(config, [train(1, 2), {"op": "advance", "day": 2}])
        assert arms(spread) > arms(lumped)
        results.append({"name": "lifetime sum loses daily quota resets", "totalUnits": 2,
                        "spread": spread, "lumped": lumped, "passed": True})

        early = replay(config, [train(2.1, .5), train(2.9, .5)])
        late = replay(config, [train(2.9, 1)])
        assert early["regions"]["arms"]["dailyLoad"] == late["regions"]["arms"]["dailyLoad"] == 1
        assert early["regions"]["arms"]["lastActiveDay"] == late["regions"]["arms"]["lastActiveDay"] == 2.9
        assert arms(early) > arms(late)
        results.append({"name": "daily sum plus last activity loses early grace refresh",
                        "early": early, "late": late, "passed": True})

        nutrition = copy.deepcopy(config)
        nutrition["settings"]["nutrition"]["mode"] = "standalone"
        seed = [{"op": "feed", "day": 0, "portions": 8} for _ in range(6)]
        food_first = replay(nutrition, seed + [{"op": "feed", "day": 0, "portions": 8}, train(0, 8)])
        exercise_first = replay(nutrition, seed + [train(0, 8), {"op": "feed", "day": 0, "portions": 8}])
        assert food_first["nutrition"]["reserve"] < exercise_first["nutrition"]["reserve"]
        results.append({"name": "food and expenditure totals lose saturation order",
                        "foodFirst": food_first, "exerciseFirst": exercise_first, "passed": True})

        endpoint = replay(config, [{"op": "advance", "day": 30}])
        partitioned = replay(config, [{"op": "advance", "day": i / 4} for i in range(1, 121)])
        differences = [abs(endpoint["regions"][name]["condition"] - region["condition"])
                       for name, region in partitioned["regions"].items()]
        assert all(math.isfinite(value) and value <= 2e-12 for value in differences)
        assert endpoint["day"] == partitioned["day"] == 30
        assert endpoint["nutrition"] == partitioned["nutrition"]
        results.append({"name": "idle catch-up requires one elapsed-time update, not missed ticks",
                        "endpoint": endpoint, "partitioned": partitioned,
                        "maximumConditionDifference": max(differences), "passed": True})
    finally:
        requests.put(None)
        worker.join(timeout=2)
        if worker.is_alive():
            process.terminate()
        try:
            process.wait(timeout=5)
        except subprocess.TimeoutExpired:
            process.kill()
            process.wait(timeout=5)
        worker.join(timeout=2)
        process.stdout.close()
    assert process.returncode == 0
    report = {"passed": True, "native": str(args.native.resolve()),
              "nativeSha256": digest(args.native.read_bytes()), "requests": calls,
              "configuration": config, "nutritionConfiguration": nutrition,
              "configurationOverrides": "test-only arms probe; standalone only in food-order case",
              "cases": results,
              "scope": "Actual native core design examples. No NPC capture, scheduler, engine or performance qualification."}
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    print(json.dumps({"passed": True, "cases": len(results), "requests": calls,
                      "output": str(args.output.resolve())}))


if __name__ == "__main__":
    main()
