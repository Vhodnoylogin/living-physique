"""Collect Living Physique's ordinary hit, owned reload and two game waits from one run."""

import argparse
import json
from pathlib import Path

from build_player_activity_steps import NATIVE_WAIT_IDS
from compare_live_meal import require
from compare_observed_activity import IDLE_CLOCK_FIELDS
from compare_save_checkpoint import digest, verify_pair
from stock_pacing import read


PLAYER_ROWS = {"before": "neutral-before-attack", "hit": "committed-one-melee-workload",
               "restored": "restored-one-melee-workload", "afterRestoredMorph": "restored-after-owned-arm-morph",
               "grace": "settled-after-first-ordinary-wait", "idle": "settled-two-game-days-idle",
               "afterIdleMorph": "idle-after-owned-thigh-morph"}
IDLE_SCENES = ("scene-before-first-ordinary-wait", "scene-after-first-ordinary-wait", "scene-before-second-ordinary-wait",
               "scene-after-second-ordinary-wait", "scene-after-idle-application")


def collect(run, ess, skse):
    state_path, log_path = (run / name for name in ("state.json", "steps.jsonl"))
    inputs = {path: digest(path) for path in (state_path, log_path, ess, skse)}
    state = read(state_path)
    steps = state["scenario"]["steps"]
    planned = {step["name"]: (index, step) for index, step in enumerate(steps)}
    require(len(planned) == len(steps), "Expected unique names in the executed LP scenario")
    phases = {}
    phase = None
    for line in log_path.read_text(encoding="utf-8").splitlines():
        row = json.loads(line)
        if row.get("kind") == "phase":
            name = row.get("name", "")
            phase = name.removeprefix("scenario: ") if name.startswith("scenario: ") else None
        if phase and row.get("kind") == "tool":
            phases.setdefault(phase, []).append(row)

    def original(name):
        require(name in planned, f"Missing planned LP step {name}")
        index, step = planned[name]
        snapshot = run / f"step-{index:03d}.json"
        inputs[snapshot] = digest(snapshot)
        result = read(snapshot)
        checks = [row for row in state["checks"] if row.get("name") == name]
        require(len(checks) == 1 and checks[0].get("result") == "passed" and checks[0].get("observation") == result,
                f"No matching completed checkpoint for {name}")
        candidates = [row for row in phases.get(name, ()) if row.get("tool") == step["tool"] and
                      row.get("args") == step["args"] and row.get("result") == result]
        require(len(candidates) == 1, f"Could not identify one original tool row for {name}")
        return candidates[0]

    captures = {field: original(name)["result"] for field, name in PLAYER_ROWS.items()}
    captures.update(target=original("prepare-one-damage-target")["result"],
                    attack=original("ordinary-attack-exact-target")["result"],
                    loadObservation=original("reload-kept-process-and-invalidated-old-fixtures")["result"],
                    loadTransition=state["ownedLoadTransition"],
                    restoredMorph=original("restored-owned-arm-morph"), idleMorph=original("owned-thigh-below-start"))
    captures["scenes"] = {label: original(name)["result"]["scene"] for label, name in (
        ("beforeAttack", "scene-before-attack"), ("afterAttack", "scene-after-attack"))}
    idle_scenes = {field: original(name)["result"]["scene"] for field, name in zip(IDLE_CLOCK_FIELDS, IDLE_SCENES, strict=True)}
    captures["idleClock"] = {field: scene["daysPassed"] for field, scene in idle_scenes.items()}
    captures["idleClock"].update(scenes=idle_scenes, waits=[original(name) for name in NATIVE_WAIT_IDS])
    receipt = original("lp-after-melee-owned-pair")["result"]
    verify_pair(receipt, ess, skse)
    captures["save"] = {"ess": str(ess), "skse": str(skse), "saveReceipt": receipt}
    require(all(digest(path) == expected for path, expected in inputs.items()), "An original evidence file changed during collection")
    captures["collection"] = {"runId": state["id"], "inputs": {str(path): value for path, value in inputs.items()}}
    return captures


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for field in ("run", "ess", "skse", "output"):
        parser.add_argument(f"--{field}", type=Path, required=True)
    args = parser.parse_args()
    result = collect(args.run.resolve(), args.ess.resolve(), args.skse.resolve())
    with args.output.open("x", encoding="utf-8") as output:
        output.write(json.dumps(result, indent=2, allow_nan=False) + "\n")


if __name__ == "__main__":
    main()
