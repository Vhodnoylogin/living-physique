"""Bind reviewed SE motion archive verification and the sampled QASmoke path."""

from hashlib import sha256
from io import BytesIO
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
from zipfile import ZipFile

from collect_swim_movement import PROVIDER, decode, same
from compare_live_meal import number, require
from scenario_receipts import accepted_response


EXECUTOR_ARCHIVES = {
    "245ae08a894a87a997ca444bb2b243f91835f06a3ad20e2fd13e94b5fbd3f786": "dd1d482",
    "552c7201ddd126e0937158f11fc81310bbd0c502f51e05c4844d78998850bf3a": "d060501",
}
QASMOKE = {"editorId": "QASmoke", "formId": "0x00032AE7"}
# Interior of the surveyed QASmoke western NAVM corridor, in engine units.
CORRIDOR_X = (-2920, -1930)
CORRIDOR_Y = (1512, 1560)

VERIFY = """
import json
import sys
sys.path.insert(0, sys.argv[1])
from skyrim_autotest.motion_archive import verify
print(json.dumps(verify(sys.argv[2]), allow_nan=False))
"""


def _verify_corridor(hold, context, journal):
    motion = hold["nativeMovement"]
    baseline = motion["baselineLine"]
    settled = motion["settledLines"]
    returned = hold["journal"]["returnedLine"]
    require(type(settled) is list and len(settled) == 2 and
            all(type(line) is int for line in [baseline, *settled, returned]) and
            0 < baseline < settled[0] < settled[1] < returned <= len(journal),
            "Verified hold does not identify its baseline and settled journal samples")
    samples = []
    for line in range(baseline, settled[-1] + 1):
        row = journal[line - 1]
        request = row.get("args") or {}
        if (row.get("kind") != "tool" or row.get("tool") != "inspect" or request.get("kind") != PROVIDER
                or request.get("action") != "snapshot" or not same(row.get("scenarioStep"), context)):
            continue
        sample = row["result"]
        position = sample["player"]["position"]
        require(sample["cell"]["formId"] == QASMOKE["formId"] and sample["cell"]["worldspaceFormId"] == "0x00000000"
                and sample["locomotion"]["swimming"] is False and isinstance(position, list) and len(position) == 3
                and number(position[0], *CORRIDOR_X) and number(position[1], *CORRIDOR_Y),
                f"Dry hold {motion['actionId']} left the reviewed QASmoke corridor at original sample line {line}")
        samples.append(line)
    require(len(samples) >= 6 and samples[0] == baseline and samples[-2:] == settled,
            "Verified dry hold is missing original baseline, held or settled route samples")


def verify_motion_archive(run, state, archive, original, hold_ids):
    """Replay the pinned verifier and require all sampled holds inside the surveyed dry route."""
    run, archive, hold_ids = Path(run), Path(archive), list(hold_ids)
    package_bytes = original(archive, 16 * 1024 * 1024)
    require(sha256(package_bytes).hexdigest() in EXECUTOR_ARCHIVES, "Expected a reviewed dd1d482 or d060501 portable archive")
    with ZipFile(BytesIO(package_bytes)) as package:
        source = {Path(name).name: sha256(package.read(name)).hexdigest() for name in package.namelist()
                  if name.startswith("skyrim_autotest/") and name.count("/") == 1
                  and Path(name).suffix in {".py", ".h", ".json"}}
    require(same(state.get("executorHashes"), source) and
            all(sha256(original(run / "executor-source" / name)).hexdigest() == digest for name, digest in source.items()),
            "Original movement archive differs from the reviewed executor source")

    state_path, result_path = run / "state.json", run / "result.json"
    scenario_path, journal_path = run / "scenario.json", run / "steps.jsonl"
    state_bytes = original(state_path, 32 * 1024 * 1024)
    result_bytes = original(result_path, 32 * 1024 * 1024)
    require(same(decode(state_bytes), state), "Original motion run state changed")
    scenario = original(scenario_path)
    journal = original(journal_path, 64 * 1024 * 1024)
    scenario_sha, journal_sha = sha256(scenario).hexdigest(), sha256(journal).hexdigest()
    require(same(decode(scenario), state["scenario"]) and scenario_sha == state.get("scenarioHash"),
            "Original motion scenario differs from the run's declared steps")

    with TemporaryDirectory(prefix="lp-dry-motion-verifier-") as directory:
        portable = Path(directory) / "executor.zip"
        portable.write_bytes(package_bytes)
        child = subprocess.run([sys.executable, "-I", "-B", "-X", "utf8", "-c", VERIFY, str(portable), str(run.resolve())],
                               capture_output=True, timeout=30)
    require(child.returncode == 0, "Reviewed movement verifier could not read the original archive: " +
            child.stderr.decode("utf-8", errors="replace").strip())
    verified = decode(child.stdout)
    require(verified.get("status") == "verified", "Original motion archive is unverified: " +
            str(verified.get("reason", "no diagnostic")))
    require(verified.get("scope") == "declared-se-motion" and verified.get("runId") == state["id"] and
            verified.get("scenarioSha256") == scenario_sha and verified.get("journalSha256") == journal_sha and
            same(verified.get("game"), state["game"]) and type(verified.get("worldGeneration")) is int and
            verified["worldGeneration"] == 1 and all(verified["cell"].get(key) == value for key, value in QASMOKE.items()) and
            verified.get("continuousMovementProven") is False, "Motion proof refers to a different run, cell or world")

    holds = verified["holds"]
    require(hold_ids and len(set(hold_ids)) == len(hold_ids) and
            [hold["nativeMovement"]["actionId"] for hold in holds] == hold_ids,
            "Original motion proof differs from the ordered expected holds")
    rows = [decode(line) for line in journal.splitlines()]
    for hold in holds:
        motion = hold["nativeMovement"]
        index = hold["step"]["index"]
        response, context, receipt, payload = accepted_response(run, state, index, original)
        request = state["scenario"]["steps"][index]["args"]["request"]
        require(request.get("actionId") == response.get("actionId") == motion["actionId"] and
                request.get("locomotion") == response.get("locomotion") == motion["locomotion"] == "not-swimming"
                and hold["receiptId"] == context["receiptId"] and context["requestAttempt"] == 1 and
                hold["receipt"] == {"file": receipt.name, "sha256": sha256(original(receipt)).hexdigest()} and
                hold["response"] == {"file": payload.name, "sha256": sha256(original(payload)).hexdigest()},
                "Motion verifier hold differs from its original declared dry action and receipt")
        _verify_corridor(hold, context, rows)

    require(original(state_path, 32 * 1024 * 1024) == state_bytes and
            original(result_path, 32 * 1024 * 1024) == result_bytes and
            original(scenario_path) == scenario and original(journal_path, 64 * 1024 * 1024) == journal,
            "Original motion archive changed during verification")
    return verified
