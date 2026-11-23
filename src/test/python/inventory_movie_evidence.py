"""Bind LP Inventory actions to the original movie and native UI journal."""

from hashlib import sha256
from io import BytesIO
import json
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
from zipfile import ZipFile

from compare_live_meal import require
from scenario_receipts import canonical


ARCHIVE_SHA = "8451fb8922e8ba2d9e48bd6bf59842428d6c7c83a22ea35f0b6ef9c52e52d063"
EXECUTOR_REVISION = "b75234d840848d1b45586983ac8d4a667765ec1e"
ROUTE = ("inventory-open", "inventory-navigate-skyui", "inventory-consume-selected", "inventory-close")
NATIVE_TOOL = "inventory_menu"

# Run the reviewed portable's own verifier in a clean interpreter.
VERIFY = """
import json
import sys

sys.path.insert(0, sys.argv[1])
from skyrim_autotest.inventory_movie import input_action, policy, validate, verify_action

data = json.load(sys.stdin)
pin = policy(data["policy"])["sha256"]
admission = validate(data["admission"], pin)
sample = admission["sampleId"]
actions = []
for step, response in data["steps"]:
    action = input_action(step)
    if action is None:
        continue
    sample = verify_action(response, action, pin, sample)
    observations = [response["beforeObservation"]]
    if action == "inventory-navigate-skyui":
        for move in response["inputSteps"]:
            observations.extend((move["beforeDispatchObservation"], move["after"]))
    observations.append(response["afterObservation"])
    actions.append({"name": step["name"], "action": action,
                    "samples": [item["providerObservation"] for item in observations]})
json.dump({"admission": admission, "actions": actions}, sys.stdout, allow_nan=False)
"""


def reviewed_executor(archive, run, state, original):
    archive_bytes = original(archive)
    require(sha256(archive_bytes).hexdigest() == ARCHIVE_SHA, "Expected the reviewed b75234d portable archive")
    with ZipFile(BytesIO(archive_bytes)) as portable:
        sources = {}
        for member in portable.namelist():
            path = Path(member)
            if path.parent.as_posix() == "skyrim_autotest" and path.suffix in (".py", ".h", ".json"):
                sources[path.name] = sha256(portable.read(member)).hexdigest()
    require(sources == state.get("executorHashes"), "Original run executor differs from the reviewed portable")
    for name, expected in sources.items():
        require(sha256(original(run / "executor-source" / name)).hexdigest() == expected,
                "Retained executor member differs from the reviewed portable")
    return archive_bytes


def native_lines(rows, samples, lower, upper):
    """Find each exact native response in order before the enclosing tool return."""
    raw_rows = [(line, row["result"]) for line, row in rows if lower < line < upper
                and row.get("kind") == "tool" and row.get("tool") == NATIVE_TOOL
                and row.get("args", {}).get("assetIdentity") is True and "result" in row]
    result = []
    for sample in samples:
        matches = [line for line, raw in raw_rows if line > lower and canonical(raw) == canonical(sample)]
        require(len(matches) == 1, "Expected one original native Inventory movie result in its accepted action")
        lower = matches[0]
        result.append(lower)
    return result


def input_lines(rows, action, response, samples, run_id):
    if action == "inventory-navigate-skyui":
        edges = [(before, after, move["receipt"]) for before, after, move in
                 zip(samples[1:-1:2], samples[2:-1:2], response["inputSteps"], strict=True)]
    else:
        edges = [(samples[0], samples[-1], response["inputReceipt"])]
    taps = [(line, row) for line, row in rows if row.get("tool") == "input"
            and row.get("args", {}).get("action") == "tapUi"]
    require(len(edges) == len(taps), "Inventory movie observations lack their exact native UI input count")
    for (before, after, receipt), (line, row) in zip(edges, taps, strict=True):
        require(before < line < after and row.get("kind") == "tool"
                and row["args"].get("owner") == "autotest-" + run_id
                and canonical(row.get("result")) == canonical(receipt),
                "Original native Inventory input is not between its movie observations")
    return [line for line, _ in taps]


def pause_samples(rows, start, end, cell):
    result, last = [], 0
    for line, row in rows:
        if not start <= line <= end or row.get("tool") != NATIVE_TOOL:
            continue
        raw = row.get("result")
        sample = raw.get("sampleId") if type(raw) is dict else None
        inventory = raw.get("inventory") if type(raw) is dict else None
        require(row.get("kind") == "tool" and type(inventory) is dict and inventory.get("open") is True
                and raw.get("worldPaused") is True and raw.get("worldCellFormId") == cell
                and type(sample) is int and sample > last,
                "Original Inventory sample contradicts the paused action interval")
        result.append({"line": line, "sampleId": sample})
        last = sample
    return result


def collect_movie(archive, run, state, steps, observations, rows, journals, contexts, original):
    archive_bytes = reviewed_executor(archive, run, state, original)
    run_id = state["id"]
    admission = state.get("inventoryEquipmentCapability")
    result = json.loads(original(run / "result.json"))
    transition = state.get("initialWorldTransition", {})
    initial_world = transition.get("worldGeneration")
    require(type(admission) is dict and result.get("id") == run_id
            and canonical(result.get("inventoryEquipmentCapability")) == canonical(admission)
            and admission.get("stage") == "before-scenario" and admission.get("outcome") == "schema-compatible"
            and admission.get("runId") == run_id and admission.get("game") == state.get("game")
            and type(admission.get("port")) is int and admission["port"] == state.get("port")
            and transition.get("completed") is True and transition.get("afterGame") == state.get("game")
            and type(initial_world) is int and initial_world > 0
            and type(admission.get("worldGeneration")) is int and admission["worldGeneration"] == initial_world,
            "Missing the original same-world Inventory movie admission")
    before_first_step = observations[steps[0]["name"]]["line"]
    admissions = [(line, {key: value for key, value in row.items() if key not in ("kind", "at")})
                  for line, row in rows if row.get("kind") == "inventory-equipment-capability"]
    require(len(admissions) == 1 and admissions[0][0] < before_first_step
            and canonical(admissions[0][1]) == canonical(admission),
            "Original Inventory movie admission must precede the first scenario step")
    admission_line = admissions[0][0]
    raw_admission = admission["assetObservation"]
    initial_cell = transition.get("scene", {}).get("cell", {}).get("formId")
    require(type(initial_cell) is str and type(raw_admission) is dict and raw_admission.get("worldCellFormId") == initial_cell,
            "Inventory movie admission lacks the original gameplay cell")
    initial_line, = native_lines([(line, row) for line, row in rows if "scenarioStep" not in row],
                                 [raw_admission], 0, admission_line)
    data = {"policy": state["configuration"]["inventory_movie"], "admission": raw_admission,
            "steps": [(step, observations[step["name"]]["response"]) for step in steps]}
    with TemporaryDirectory(prefix="lp-inventory-verifier-") as temporary:
        reviewed_zip = Path(temporary) / "executor.zip"
        reviewed_zip.write_bytes(archive_bytes)
        checked = subprocess.run([sys.executable, "-I", "-B", "-X", "utf8", "-c", VERIFY, str(reviewed_zip)],
                                 input=json.dumps(data, allow_nan=False), capture_output=True,
                                 encoding="utf-8", timeout=20)
    require(checked.returncode == 0, "Reviewed executor refused the Inventory movie evidence: "
            + (checked.stderr.strip().splitlines() or ["no diagnostic"])[-1])
    verified = json.loads(checked.stdout)
    initial = verified["admission"]
    require(initial["open"] is False and raw_admission.get("worldPaused") is False
            and canonical(initial) == canonical(admission.get("inventoryMovie")),
            "Original movie admission must identify the closed and unpaused Inventory")
    repetitions = 2 if "consume-exact-selected-potion" in observations else 1
    require(tuple(action["action"] for action in verified["actions"]) == ROUTE * repetitions,
            "The LP Inventory attempt lacks its complete native movie route")

    actions, lower = [], admission_line
    for action in verified["actions"]:
        name = action["name"]
        require(all(raw.get("worldCellFormId") == initial_cell for raw in action["samples"]),
                "Original Inventory movie observation crossed the gameplay cell")
        bound = [(line, row) for line, row in journals[name]
                 if canonical(row.get("scenarioStep")) == canonical(contexts[name])]
        upper = observations[name]["line"]
        lines = native_lines(bound, action["samples"], lower, upper)
        taps = input_lines(bound, action["action"], observations[name]["response"], lines, run_id)
        actions.append({"step": name, "action": action["action"], "acceptedLine": upper, "nativeLines": lines,
                        "inputLines": taps, "sampleIds": [raw["sampleId"] for raw in action["samples"]]})
        lower = upper
    paused = [pause_samples(rows, opened["nativeLines"][-1], closed["nativeLines"][0], initial_cell)
              for opened, closed in zip(actions[::len(ROUTE)], actions[len(ROUTE) - 1::len(ROUTE)], strict=True)]
    return {"executorRevision": EXECUTOR_REVISION, "archiveSha256": ARCHIVE_SHA,
            "admission": initial, "admissionLine": admission_line,
            "initialNativeLine": initial_line, "actions": actions, "pausedNativeSamples": paused}
