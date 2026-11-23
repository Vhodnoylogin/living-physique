"""Bind the reviewed generic load proof to LP save pairs and original steps."""

from hashlib import sha256
import json
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory

from compare_live_meal import require
from inventory_movie_evidence import FENCED_PROVIDER_ARCHIVE_SHA, GUARDED_LOAD_ARCHIVES, LOAD_PROVENANCE_ARCHIVES, reviewed_executor
from inventory_readback_admissions import MODULES, PROVIDER
from scenario_receipts import accepted_response, canonical


VERIFY = """
import json
from pathlib import Path
import sys
sys.path.insert(0, sys.argv[1])
from skyrim_autotest.save_archive import verify
directory = Path(sys.argv[2])
indices = json.loads(sys.argv[3])
print(json.dumps([verify(directory, 'steps', index) if readback is None
                  else verify(directory, 'steps', index, readback)
                  for index, readback in indices], allow_nan=False))
"""


def verify_loads(run, state, executor, original, pairs, *, readback_steps=None):
    """Require original generic custody for each LP-owned same-process reload."""
    archive, checksum = reviewed_executor(executor, run, state, original)
    require(checksum in LOAD_PROVENANCE_ARCHIVES, "Expected the reviewed owned load verifier")
    current = checksum == FENCED_PROVIDER_ARCHIVE_SHA
    require(not current or readback_steps is not None, "The reviewed executor requires a fenced LP read after each load")
    files = {name: original(run / name) for name in ("state.json", "result.json", "steps.jsonl", "scenario.json")}
    require(canonical(json.loads(files["state.json"])) == canonical(state), "Original load state changed")
    scenario_sha = sha256(files["scenario.json"]).hexdigest()
    journal_sha = sha256(files["steps.jsonl"]).hexdigest()
    require(scenario_sha == state["scenarioHash"] and
            canonical(json.loads(files["scenario.json"])) == canonical(state["scenario"]),
            "Owned load archive scenario does not match the LP scenario")
    slots = {}
    steps = state["scenario"]["steps"]
    for index, step in enumerate(steps):
        request = step["args"].get("request", {})
        tag = request.get("saveTag")
        if tag in pairs and request.get("action") == "load_game" and request.get("scope") == "owned-disposable-profile":
            require(tag not in slots, "Repeated LP owned load tag")
            slots[tag] = index
    require(slots and set(slots) == set(pairs), "Owned load cases do not match the original requested save pairs")
    readbacks = {}
    if readback_steps is not None:
        require(checksum in GUARDED_LOAD_ARCHIVES and set(readback_steps) == set(slots),
                "Expected the reviewed guarded readback verifier and one step for each load")
        readbacks = {tag: next(index for index, step in enumerate(steps) if step["name"] == name)
                     for tag, name in readback_steps.items()}
    with TemporaryDirectory(prefix="lp-owned-load-") as temporary:
        portable = Path(temporary) / "executor.zip"
        portable.write_bytes(archive)
        proc = subprocess.run([sys.executable, "-I", "-B", "-X", "utf8", "-c", VERIFY,
                               str(portable), str(run.resolve()),
                               json.dumps([(index, readbacks.get(tag)) for tag, index in slots.items()])],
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
        if checksum in GUARDED_LOAD_ARCHIVES:
            observed = load["afterWorld"]
            require(load["worldGeneration"] == observed.get("worldGeneration") and observed.get("port") == state["port"]
                    and canonical(observed.get("game")) == canonical(state["game"]) and
                    observed.get("transitionKey") == "ownedLoadTransition",
                    f"Original {tag} load changed the owned endpoint or process")
        if tag in readbacks:
            _, guard_context, guard_receipt, guard_payload = accepted_response(run, state, readbacks[tag], original)
            guarded = proof["readback"]
            require(guarded.get("loadOrdinal") == ordinal and guarded.get("worldGeneration") == load["worldGeneration"]
                    and guarded["receipt"]["receiptId"] == guard_context["receiptId"]
                    and guarded["receipt"]["receipt"]["sha256"] == sha256(original(guard_receipt)).hexdigest()
                    and guarded["receipt"]["response"]["sha256"] == sha256(original(guard_payload)).hexdigest(),
                    f"Original {tag} guarded readback differs from the accepted LP receipt")
            if current:
                modules = guarded.get("moduleContinuity", {})
                require(guarded.get("kind") == PROVIDER and
                        guarded.get("devbenchEndpoint") == {"status": "verified", "port": state["port"]} and
                        modules.get("status") == "verified" and modules.get("moduleNames") == sorted(MODULES),
                        f"Original {tag} LP readback lacks the current verified endpoint and module continuity")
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
