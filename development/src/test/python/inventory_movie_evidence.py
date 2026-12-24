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
JOURNAL_ARCHIVE_SHA = "ca089d97bf36df1ae09e614f539452f3867390abb80ce4a647a2c3bfb684abf4"
JOURNAL_EXECUTOR_REVISION = "a308da2dca8b8b100b2c34bb769bb3a0bf44d698"
D17_ARCHIVE_SHA = "02c8ac0e767778eaa33e0af4316b83f06f55ed9d84dc9cc52e55f3202c915c5c"
D17_EXECUTOR_REVISION = "d17c3f09f75b3d58bc98d4ad6c77afa167197ca1"
EFFECT_ARCHIVE_SHA = "49c7383599ae37507c534f37fdc8653c1f33c4a830f55ca4f5c49fdc68b97ea5"
EFFECT_EXECUTOR_REVISION = "08003ea49bc720e991244bd36b088a3f48669060"
PROBE_JOURNAL_ARCHIVE_SHA = "0388e8cbed37f81e3e8adc6dcab87538c880805fcaa8e8980fdf7944864a1da3"
PROBE_JOURNAL_EXECUTOR_REVISION = "90ebf743cef8b2a2fa3d956fffcc5d60d8525510"
LOAD_PROVENANCE_ARCHIVE_SHA = "245ae08a894a87a997ca444bb2b243f91835f06a3ad20e2fd13e94b5fbd3f786"
LOAD_PROVENANCE_EXECUTOR_REVISION = "dd1d4821a4395f940fc9c5ab7a4641ea2796dae1"
RESTART_ARCHIVE_SHA = "0bd35d0553f175c8046ca70ba64f32b7a885d61d89130f3270bee0f5deb85bab"
RESTART_EXECUTOR_REVISION = "995a0805e92df034ddfd56d2e6d71ad366a60518"
REGIONAL_PHOTO_ARCHIVE_SHA = "08278832b4f7b77012cda5099fc9ce31043e91090812020154be16a11c758424"
REGIONAL_PHOTO_EXECUTOR_REVISION = "445e7b7669e9276a31750e9e226aa06156506b65"
PHOTO_ARCHIVE_SHA = "4e23f03fc26f181b40e0e33b399ede89f1213c95f94ffa37f6ba7f92e340fb28"
PHOTO_ARCHIVE_EXECUTOR_REVISION = "19392782e9ab6327bce813709f1b31299f8560f2"
PHOTO_PLAN_ARCHIVE_SHA = "4940e3f29f61ce4ebb3f7a7913830c334ed72341d7ef583fc2eaa7e987da4bff"
PHOTO_PLAN_EXECUTOR_REVISION = "19ceb411e86701f17cfd991e6201a6733e6e76b4"
FENCED_PROVIDER_ARCHIVE_SHA = "fb2add624ab930e9556bc2e2f10059728ef556738e926fe7275592b53d5b73c1"
FENCED_PROVIDER_EXECUTOR_REVISION = "c56b28aee624947beef852b14b332321f8291ce6"
OWNED_WORLD_ARCHIVE_SHA = "152f6adf0ec6d10daf5b85b8b2cfb45974fa32f454635dfc1c8ea5a4b47235e6"
OWNED_WORLD_EXECUTOR_REVISION = "b5514650c2373d6a2998030cacc43712b703d6c4"
ARCHIVE_READ_SHA = "2c0f1a5c60fdfbbe768b463a4ee9d4583be8f6ae89ae7a89713154313abe65a3"
ARCHIVE_READ_EXECUTOR_REVISION = "07dc1c9900ce73ebecceae89055779ba94c71d00"
FENCED_PROVIDER_ARCHIVES = {FENCED_PROVIDER_ARCHIVE_SHA: FENCED_PROVIDER_EXECUTOR_REVISION,
                            OWNED_WORLD_ARCHIVE_SHA: OWNED_WORLD_EXECUTOR_REVISION,
                            ARCHIVE_READ_SHA: ARCHIVE_READ_EXECUTOR_REVISION}
GUARDED_LOAD_ARCHIVES = {RESTART_ARCHIVE_SHA: RESTART_EXECUTOR_REVISION,
                         REGIONAL_PHOTO_ARCHIVE_SHA: REGIONAL_PHOTO_EXECUTOR_REVISION,
                         PHOTO_ARCHIVE_SHA: PHOTO_ARCHIVE_EXECUTOR_REVISION,
                         PHOTO_PLAN_ARCHIVE_SHA: PHOTO_PLAN_EXECUTOR_REVISION,
                         **FENCED_PROVIDER_ARCHIVES}
LOAD_PROVENANCE_ARCHIVES = {LOAD_PROVENANCE_ARCHIVE_SHA: LOAD_PROVENANCE_EXECUTOR_REVISION,
                            **GUARDED_LOAD_ARCHIVES}
JOURNAL_EXECUTORS = {JOURNAL_ARCHIVE_SHA: JOURNAL_EXECUTOR_REVISION, D17_ARCHIVE_SHA: D17_EXECUTOR_REVISION,
                     EFFECT_ARCHIVE_SHA: EFFECT_EXECUTOR_REVISION, PROBE_JOURNAL_ARCHIVE_SHA: PROBE_JOURNAL_EXECUTOR_REVISION,
                     **LOAD_PROVENANCE_ARCHIVES}
TAGGED_LIFECYCLE_ARCHIVES = frozenset({D17_ARCHIVE_SHA, EFFECT_ARCHIVE_SHA, PROBE_JOURNAL_ARCHIVE_SHA,
                                      *LOAD_PROVENANCE_ARCHIVES})
REVIEWED_EXECUTORS = {ARCHIVE_SHA: EXECUTOR_REVISION, **JOURNAL_EXECUTORS}
ROUTE = ("inventory-open", "inventory-navigate-skyui", "inventory-consume-selected", "inventory-close")
NATIVE_TOOL = "inventory_menu"
WORLD_EVENTS = ("owned-save-lifecycle-envelope", "platform-current-world-validated")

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

if data["verifyJournal"]:
    from types import SimpleNamespace
    from skyrim_autotest import inventory_events, scenarios
    from skyrim_autotest.inventory_movie import verify_journal_samples
    from skyrim_autotest.platform import read_inventory_menu
    from skyrim_autotest.qualification_inventory import verify_pulses

    def verify_projected_reads(observations, history, action, request):
        backend = SimpleNamespace(s=SimpleNamespace(state={"configuration": {"inventory_movie": data["policy"]}}))
        originals = {row["result"]["sampleId"]: row for _, row in history}
        for index, observation in enumerate(observations):
            original = originals[observation["providerObservation"]["sampleId"]]

            def recorded_call(tool, arguments):
                if tool != "inventory_menu" or arguments != original["args"]:
                    raise ValueError("Original Inventory request differs from the declared UI observation")
                return original["result"]

            backend.call = recorded_call
            navigation = action == "inventory-navigate-skyui" or action == "inventory-consume-selected" and (
                index == 0 and request.get("skyUi") is True)
            projected = read_inventory_menu(backend, request.get("itemFormId"), navigation=navigation)
            if not scenarios.json_equal(projected, observation):
                raise ValueError("Inventory projection differs from its original native UI item or menu")

for evidence in data["steps"]:
    step, response = evidence["step"], evidence["response"]
    if data["verifyJournal"] and not all(scenarios.check(response, rule) for rule in step.get("assert", [])):
        raise ValueError("Accepted response does not satisfy the original " + step["name"] + " assertions")
    action = input_action(step)
    if action is None:
        continue
    previous = sample
    sample = verify_action(response, action, pin, sample)
    observations = [response["beforeObservation"]]
    if action == "inventory-navigate-skyui":
        for move in response["inputSteps"]:
            observations.extend((move["beforeDispatchObservation"], move["after"]))
    observations.append(response["afterObservation"])
    record = {"name": step["name"], "action": action,
              "samples": [item["providerObservation"] for item in observations]}
    if data["verifyJournal"]:
        slot = {"declared": step, "raw": response, "inventoryAction": action,
                "proof": {"journal": {"returnedLine": evidence["acceptedLine"]}},
                "inventoryRows": evidence["inventoryRows"], "inventoryInputRows": evidence["inputRows"]}
        window = verify_journal_samples(evidence["inventoryRows"], response, action, evidence["acceptedLine"],
                                        expected_sha256=pin, expected_cell=data["cell"], previous_sample=previous)
        verify_projected_reads(observations, evidence["inventoryRows"], action, step["args"]["request"])
        record["sampleWindow"] = window
        record["pulses"] = verify_pulses(slot, data["runId"])
        record["world"] = evidence["world"]
        record["menuEvents"] = inventory_events.observe(evidence["eventRows"], window, evidence["acceptedLine"],
                                                          action, expected_world=evidence["world"])
    actions.append(record)

proof = {"admission": admission, "actions": actions}
if data["verifyJournal"]:
    event_windows = []
    count = data["actionsPerRoute"]
    for opened, closed in zip(actions[::count], actions[count - 1::count], strict=True):
        start = opened["menuEvents"].get("afterGuardLine")
        end = closed["menuEvents"].get("beforeGuardLine")
        if start is None or end is None or end <= start + 2:
            event_windows.append({"source": "devbench-game-events", "status": "unavailable",
                                  "reason": "missing-paused-route-guards", "continuousPauseProven": False})
            continue
        # These guard boundaries exclude the expected open and close events.
        event_windows.append(inventory_events.observe(data["eventRows"],
            {"firstLine": start + 1, "lastLine": end - 1}, end + 1,
            "paused-inventory-route", expected_world=opened["world"]))
    proof["pausedMenuEvents"] = event_windows
json.dump(proof, sys.stdout, allow_nan=False)
"""


def reviewed_executor(archive, run, state, original):
    archive_bytes = original(archive)
    archive_sha = sha256(archive_bytes).hexdigest()
    require(archive_sha in REVIEWED_EXECUTORS, "Expected an exact reviewed Inventory portable archive")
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
    return archive_bytes, archive_sha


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


def inventory_journal(evidence, rows, journal, context, previous_line, run_id):
    """Retain each native reply and checkpoint of the one accepted action."""
    accepted_line = evidence["acceptedLine"]

    def relevant(row):
        return (row.get("tool") in (NATIVE_TOOL, "input") or row.get("kind") in WORLD_EVENTS
                or row.get("kind") == "se-inventory-input")

    scoped = [(line, row) for line, row in journal if relevant(row)]
    window = [(line, row) for line, row in rows if previous_line < line < accepted_line and relevant(row)]
    require(context["requestAttempt"] == 1 and scoped == window
            and all(canonical(row.get("scenarioStep")) == canonical(context) for _, row in scoped),
            "Original Inventory journal evidence is outside its single accepted attempt")
    inventory_rows = [(line, row) for line, row in scoped if row.get("tool") == NATIVE_TOOL]
    event_rows = [(line, row) for line, row in scoped if row.get("kind") in WORLD_EVENTS]
    require(all(row.get("args", {}).get("assetIdentity") is True for _, row in inventory_rows),
            "Original Inventory journal did not request its movie identity")
    require(all(row.get("runId") == run_id for _, row in event_rows if row["kind"] == WORLD_EVENTS[0]),
            "Original Inventory events belong to a different run")
    evidence.update(inventoryRows=inventory_rows, eventRows=event_rows,
                    inputRows=[(line, row) for line, row in scoped
                               if row.get("tool") == "input" or row.get("kind") == "se-inventory-input"])


def route_pulses(rows, actions):
    """Reject a second input hidden between actions or across the two routes."""
    indexed = dict(rows)
    earlier_generation = 0
    request_ids = set()
    for index in range(0, len(actions), len(ROUTE)):
        route = actions[index:index + len(ROUTE)]
        start = route[0]["sampleWindow"]["firstLine"]
        end = route[-1]["acceptedLine"]
        pulses = [pulse for action in route for pulse in action["pulses"]]
        mutating = [line for line, row in rows if start < line < end and row.get("tool") == "input"
                    and row.get("args", {}).get("action") not in ("status", "capabilities")]
        require(mutating == [pulse["nativeReplyLine"] for pulse in pulses],
                "Undeclared native input inside the original Inventory route")
        for pulse in pulses:
            native = indexed[pulse["nativeReplyLine"]]
            identity = native["clientRequestId"]
            require(identity not in request_ids and pulse["generation"] > earlier_generation,
                    "Inventory routes repeat a native request identity or input generation")
            request_ids.add(identity)
            earlier_generation = pulse["generation"]


def collect_movie(archive, run, state, steps, observations, rows, journals, contexts, original):
    archive_bytes, archive_sha = reviewed_executor(archive, run, state, original)
    verify_journal = archive_sha in JOURNAL_EXECUTORS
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
            "verifyJournal": verify_journal, "steps": [], "runId": run_id, "cell": initial_cell,
            "actionsPerRoute": len(ROUTE)}
    world = [state["game"], initial_world]
    previous_line = admission_line
    for step in steps:
        name = step["name"]
        observed = observations[name]
        evidence = {"step": step, "response": observed["response"], "acceptedLine": observed["line"]}
        request = step.get("args", {}).get("request", {})
        if verify_journal and request.get("action") in ROUTE:
            evidence["world"] = world
            inventory_journal(evidence, rows, journals[name], contexts[name], previous_line, run_id)
        if verify_journal and name == "fed-load":
            fed = state["ownedLoadHistory"][-1]
            world = [fed["afterGame"], fed["worldGeneration"]]
        data["steps"].append(evidence)
        previous_line = observed["line"]
    if verify_journal:
        data["eventRows"] = [(line, row) for line, row in rows if row.get("kind") in WORLD_EVENTS]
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
        record = {"step": name, "action": action["action"], "acceptedLine": upper, "nativeLines": lines,
                  "inputLines": taps, "sampleIds": [raw["sampleId"] for raw in action["samples"]]}
        if verify_journal:
            require(taps == [pulse["nativeReplyLine"] for pulse in action["pulses"]],
                    "Original Inventory input does not match the verified native pulses")
            record.update(sampleWindow=action["sampleWindow"], pulses=action["pulses"], menuEvents=action["menuEvents"])
        actions.append(record)
        lower = upper
    paused = [pause_samples(rows, opened["nativeLines"][-1], closed["nativeLines"][0], initial_cell)
              for opened, closed in zip(actions[::len(ROUTE)], actions[len(ROUTE) - 1::len(ROUTE)], strict=True)]
    report = {"executorRevision": REVIEWED_EXECUTORS[archive_sha], "archiveSha256": archive_sha,
              "admission": initial, "admissionLine": admission_line,
              "initialNativeLine": initial_line, "actions": actions, "pausedNativeSamples": paused}
    if verify_journal:
        route_pulses(rows, actions)
        report.update(evidenceScope="accepted-responses-and-native-journal",
                      pausedMenuEvents=verified["pausedMenuEvents"], continuousPauseProven=False)
    return report
