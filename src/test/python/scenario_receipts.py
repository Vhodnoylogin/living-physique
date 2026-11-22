"""Bind a receipt-aware executor's scenario response to a declared step."""

from hashlib import sha256
import json
import re

from compare_live_meal import require


def canonical(value):
    return json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=False, allow_nan=False).encode("utf-8")


def accepted_response(run, state, index, original):
    """Read pinned disk originals. The caller binds the relevant journal rows."""
    step = state["scenario"]["steps"][index]
    name = step["name"]
    prefix = f"scenario-step-steps-{index:03d}-"
    receipts = list(run.glob(prefix + "*.receipt.json"))
    require(len(receipts) == 1, f"Expected one execution receipt for {name}")
    receipt_path = receipts[0]
    receipt = json.loads(original(receipt_path))
    receipt_id = receipt["receiptId"]
    args = step["args"]
    identity = {"section": "steps", "index": index, "name": name, "argsSha256": sha256(canonical(args)).hexdigest()}
    status = "passed" if step.get("assert") else "observed"
    attempts = receipt.get("requestAttempts")
    require(type(receipt_id) is str and re.fullmatch(r"[0-9a-f]{32}", receipt_id) and
            receipt_path.name == prefix + receipt_id + ".receipt.json" and
            receipt.get("contract") == "scenario-step-receipt/1" and type(receipt.get("schemaVersion")) is int and
            receipt["schemaVersion"] == 1 and receipt.get("runId") == state["id"] and
            canonical(receipt.get("step")) == canonical(identity) and receipt.get("stepSha256") == sha256(canonical(step)).hexdigest() and
            receipt.get("tool") == step["tool"] and receipt.get("status") == status and
            type(attempts) is int and (attempts == 1 or step.get("poll") is True and attempts > 1),
            f"Incomplete or foreign execution receipt for {name}")

    response_path = run / f"step-{index:03d}.json"
    raw = original(response_path)
    response = json.loads(raw)
    require(receipt.get("response") == {"file": response_path.name, "sha256": sha256(raw).hexdigest()},
            f"Response digest does not match the receipt for {name}")
    checks = [row for row in state["checks"] if row.get("name") == name]
    require(len(checks) == 1 and checks[0].get("result") == status and
            canonical(checks[0].get("observation")) == canonical(response), f"Unexpected saved check for {name}")
    context = {"receiptId": receipt_id, "section": "steps", "index": index, "requestAttempt": attempts}
    return response, context, receipt_path, response_path
