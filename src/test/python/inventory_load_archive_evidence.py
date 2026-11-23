"""Bind the reviewed generic load proof to LP save pairs and original steps."""

from hashlib import sha256
import json
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory

from compare_live_meal import require
from inventory_movie_evidence import LOAD_PROVENANCE_ARCHIVE_SHA, reviewed_executor
from scenario_receipts import accepted_response, canonical


VERIFY = """
import json
from pathlib import Path
import sys
sys.path.insert(0, sys.argv[1])
from skyrim_autotest.save_archive import verify
directory = Path(sys.argv[2])
print(json.dumps([verify(directory, 'steps', int(index)) for index in sys.argv[3:]], allow_nan=False))
"""


def verify_loads(run, state, executor, original, pairs):
    """Require original generic custody for each LP-owned same-process reload."""
    archive, checksum = reviewed_executor(executor, run, state, original)
    require(checksum == LOAD_PROVENANCE_ARCHIVE_SHA, "Expected the reviewed owned load verifier")
    files = {name: original(run / name) for name in ("state.json", "result.json", "steps.jsonl", "scenario.json")}
    require(canonical(json.loads(files["state.json"])) == canonical(state), "Original load state changed")
    scenario_sha = sha256(files["scenario.json"]).hexdigest()
    journal_sha = sha256(files["steps.jsonl"]).hexdigest()
    require(scenario_sha == state["scenarioHash"] and
            canonical(json.loads(files["scenario.json"])) == canonical(state["scenario"]),
            "Owned load archive scenario does not match the LP scenario")
    slots = {}
    for index, step in enumerate(state["scenario"]["steps"]):
        request = step["args"].get("request", {})
        tag = request.get("saveTag")
        if tag in pairs and request.get("action") == "load_game" and request.get("scope") == "owned-disposable-profile":
            require(tag not in slots, "Repeated LP owned load tag")
            slots[tag] = index
    require(slots and set(slots) == set(pairs), "Owned load cases do not match the original requested save pairs")
    with TemporaryDirectory(prefix="lp-owned-load-") as temporary:
        portable = Path(temporary) / "executor.zip"
        portable.write_bytes(archive)
        proc = subprocess.run([sys.executable, "-I", "-B", "-X", "utf8", "-c", VERIFY,
                               str(portable), str(run.resolve()), *(str(index) for index in slots.values())],
                              capture_output=True, timeout=35)
    require(proc.returncode == 0, "Reviewed owned load verifier could not read the archive: " +
            proc.stderr.decode("utf-8", errors="replace").strip())

    result = {}
    for ordinal, ((tag, index), proof) in enumerate(zip(slots.items(), json.loads(proc.stdout), strict=True), 1):
        require(proof.get("status") == "verified",
                f"Original {tag} load archive is unverified: {proof.get('reason', 'no diagnostic')}")
        response, context, receipt, payload = accepted_response(run, state, index, original)
        save, load = proof["save"], proof["load"]
        transition = state["ownedLoadHistory"][ordinal - 1]
        require(proof.get("schemaVersion") == 1 and proof.get("scope") == "declared-owned-save-load"
                and proof.get("runId") == state["id"] and proof.get("edition") == "se" and proof.get("saveTag") == tag
                and canonical(proof.get("game")) == canonical(state["game"])
                and proof.get("scenarioSha256") == scenario_sha and proof.get("journalSha256") == journal_sha
                and load.get("ordinal") == ordinal == transition["ordinal"]
                and load.get("worldGeneration") == transition["worldGeneration"] == response["lifecycle"]["worldGeneration"]
                and canonical(load.get("destinationCell")) == canonical(transition["destinationCell"])
                and load["receipt"]["receiptId"] == context["receiptId"]
                and load["receipt"]["receipt"] == {"file": receipt.name, "sha256": sha256(original(receipt)).hexdigest()}
                and load["receipt"]["response"] == {"file": payload.name, "sha256": sha256(original(payload)).hexdigest()},
                f"Original {tag} load proof does not bind the same LP receipt and world")
        archived = tuple(run / "test-profile" / "saves" / f"{save['stem']}.{extension}" for extension in ("ess", "skse"))
        for extension, supplied, source in zip(("ess", "skse"), pairs[tag], archived, strict=True):
            data = original(supplied)
            require(data == original(source) and save["files"][extension] ==
                    {"sha256": sha256(data).hexdigest(), "bytes": len(data)},
                    f"Original {tag} load used a different archived {extension.upper()} than LP replay")
        result[tag] = proof
    require(all(original(run / name) == data for name, data in files.items()),
            "Original owned load archive changed during verification")
    return result
