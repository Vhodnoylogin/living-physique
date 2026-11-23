"""Verify original LP readback admission before Inventory and after the two reloads."""

from hashlib import sha256
import json
import ntpath
from pathlib import Path
import re
import subprocess
import sys
from tempfile import TemporaryDirectory

from compare_live_meal import require
from inventory_movie_evidence import FENCED_PROVIDER_ARCHIVE_SHA
from scenario_receipts import canonical


PROVIDER = "living_physique_actor_v1"
INPUT_SCHEMA_SHA256 = "3883c678d97b721742f86ed7571199250da32513c7764f1f6e7c72501ee19821"
PROBE_ARGS = {"actorFormId": "0x00000014"}
PROBE_FIELDS = {
    "contract": "living_physique.actor_readback",
    "schemaVersion": 1,
    "actorFormId": "0x00000014",
}
MODULES = {"devbench.dll", "livingphysique.dll", "livingphysiquereadbackse.dll"}
INITIAL_PHASE = "qualify-inspect-dependencies"
DEFAULT_LOAD_TAGS = ("baseline", "fed")
ADMITTED = "inspect-dependencies-admitted"
GUARD = "platform-current-world-validated"
OBSERVED = "inspect-dependency-observed"
IDENTITY_FIELDS = {"device", "inode", "size", "mtimeNs"}
CURRENT_MARKERS = ("inspectDependencyEndpointEvidenceVersion", "inspectDependencyModuleEvidenceVersion")
POLL_CHECK = """
import json
import sys
sys.path.insert(0, sys.argv[1])
from skyrim_autotest.scenarios import first_unsatisfied
for name, rules, replies in json.load(sys.stdin):
    passed = [first_unsatisfied(reply, rules) is None for reply in replies]
    if passed != [False] * (len(replies) - 1) + [True]:
        raise SystemExit('Original LP replies do not corroborate the assertion outcome: ' + name)
"""


def module_pins(value):
    require(type(value) is dict and all(type(name) is str and type(pin) is str and
            re.fullmatch(r"[0-9a-f]{64}", pin) for name, pin in value.items()), "Invalid LP readback module pins")
    pins = {name.casefold(): pin for name, pin in value.items()}
    require(len(value) == len(pins) and pins.keys() == MODULES, "Expected exact LP readback, LP core and DevBench module pins")
    return pins


def verify_modules(images, expected):
    require(type(images) is dict and images.keys() == expected.keys(), "Missing original LP readback loaded module images")
    for name, digest in expected.items():
        image = images[name]
        require(type(image) is dict and set(image) == {"path", "basis", "sha256", "fileIdentity"} and
                image["basis"] == "unique loaded module path and stable disk image" and image["sha256"] == digest and
                type(image["path"]) is str and ntpath.isabs(image["path"]) and
                ntpath.basename(image["path"]).casefold() == name, "Wrong original LP readback module image " + name)
        identity = image["fileIdentity"]
        require(type(identity) is dict and identity.keys() == IDENTITY_FIELDS and
                all(type(n) is str and re.fullmatch(r"[0-9]{1,24}", n) for n in identity.values()) and
                0 < int(identity["size"]) <= 512 * 1024 * 1024, "Missing stable LP readback disk fingerprint for " + name)


def in_scope(row, expected):
    return "scenarioStep" not in row if expected is None else canonical(row.get("scenarioStep")) == canonical(expected)


def port_matches(row, port):
    return type(row.get("port")) is int and row["port"] == port


def verify_admissions(state, result, journal, checkpoints, expected_modules, *, load_tags=DEFAULT_LOAD_TAGS,
                      require_current_fences=False):
    """Bind each epoch to its original registry, probe, completed guards and admission.

    Checkpoint bounds and accepted lifecycle receipt contexts come from the
    caller's independently checked bootstrap and owned-load observations.
    """
    require(type(load_tags) in (tuple, list) and all(type(tag) is str and tag for tag in load_tags) and
            len(set(load_tags)) == len(load_tags),
            "LP readback owned load tags must be distinct and named")
    if require_current_fences:
        require(all(type(state.get(name)) is int and state[name] == 1 for name in CURRENT_MARKERS),
                "The reviewed executor must retain both inspect endpoint and module evidence versions")
    phases = (INITIAL_PHASE, *(f"scenario: {tag}-loaded-lifecycle" for tag in load_tags))
    pins = module_pins(expected_modules)
    policy = state.get("configuration", {}).get("inspect_dependencies")
    require(type(policy) is dict and set(policy) == {PROVIDER}, "Missing original standalone LP inspect dependency policy")
    declaration = policy[PROVIDER]
    require(type(declaration) is dict and set(declaration) == {"inputSchemaSha256", "modules", "probe"} and
            declaration["inputSchemaSha256"] == INPUT_SCHEMA_SHA256 and
            canonical(declaration["probe"]) == canonical({"args": PROBE_ARGS, "equals": PROBE_FIELDS}) and
            module_pins(declaration["modules"]) == pins, "LP inspect dependency policy differs from the pinned provider and probe")
    policy_hash = sha256(canonical(policy)).hexdigest()
    game, port = state.get("game"), state.get("port")
    generation = state.get("initialWorldTransition", {}).get("worldGeneration")
    require(type(game) is dict and all(type(game.get(key)) is int and game[key] > 0 for key in ("pid", "birth")) and
            type(port) is int and 0 < port <= 65535 and type(generation) is int and generation > 0 and
            type(state.get("ownedWorldGeneration")) is int and state["ownedWorldGeneration"] == generation + len(load_tags) and
            type(checkpoints) is dict and set(checkpoints) == set(range(generation, generation + len(phases))) and
            type(state.get("id")) is str and state["id"] and result.get("id") == state["id"],
            f"Expected {len(phases)} readback worlds from one original LP attempt")
    require(not state.get("inspectDependencyFailure") and not result.get("inspectDependencyFailure") and
            not any(row.get("kind") == "inspect-dependencies-refused" for _, row in journal),
            "Original LP readback admission recorded a refusal")
    admissions = [(line, row) for line, row in journal if row.get("kind") == ADMITTED]
    require(len(admissions) == len(phases), "Expected one original LP readback admission for each declared world")

    proofs, request_ids = [], set()
    latest = first_images = None
    previous_upper = 0
    for index, (phase_name, (admission_line, admission)) in enumerate(zip(phases, admissions, strict=True)):
        world = generation + index
        lower, upper, context = checkpoints[world]
        require(type(lower) is int and type(upper) is int and previous_upper <= lower < admission_line < upper and
                (context is None if not index else type(context) is dict and set(context) ==
                 {"receiptId", "section", "index", "requestAttempt"} and context["section"] == "steps" and
                 type(context["index"]) is int and context["index"] >= 0 and type(context["receiptId"]) is str and
                 re.fullmatch(r"[0-9a-f]{32}", context["receiptId"]) and
                 type(context["requestAttempt"]) is int and context["requestAttempt"] > 0),
                "LP readback admission is outside its owned world or lifecycle receipt")
        previous_upper = upper
        scope = None if context is None else {**context, "requestAttempt": 0}
        phase_rows = [(line, row) for line, row in journal if lower < line < upper and
                      row.get("kind") == "phase" and row.get("name") == phase_name]
        require(len(phase_rows) == 1 and phase_rows[0][0] < admission_line and in_scope(phase_rows[0][1], scope) and
                in_scope(admission, scope), "LP readback admission is outside the original pre-request phase scope")
        phase_line = phase_rows[0][0]
        window = [(line, row) for line, row in journal if phase_line < line < admission_line]
        require(not any(row.get("kind") == "phase" for _, row in window),
                "Original LP readback phase changed during admission")
        expected_context = {"game": game, "port": port, "worldGeneration": world, "policySha256": policy_hash}
        latest = {key: admission.get(key) for key in ("context", "providers", "modules")}
        require(canonical(latest["context"]) == canonical(expected_context),
                "Original LP readback admission does not match process, port, world or policy")
        verify_modules(latest["modules"], pins)
        if first_images is None:
            first_images = latest["modules"]
        require(canonical(latest["modules"]) == canonical(first_images),
                "LP readback loaded module fingerprints changed between original admissions")

        reads = [(line, row) for line, row in window if row.get("tool") == "inspect"]
        guards = [(line, row) for line, row in window if row.get("kind") == GUARD]
        require(len(reads) == len(guards) == 2 and guards[0][0] < reads[0][0] < reads[1][0] < guards[1][0],
                "Original LP readback registry and probe must be bracketed by both world guards")
        transition_key = "ownedLoadTransition" if index else "initialWorldTransition"
        cursor = 0
        for _, guard in guards:
            require(in_scope(guard, scope) and canonical(guard.get("game")) == canonical(game) and
                    type(guard.get("generation")) is int and guard["generation"] == world and
                    (not require_current_fences or port_matches(guard, port)) and
                    guard.get("basis") == transition_key + " and contiguous native lifecycle; old probe remains invalid" and
                    type(guard.get("cursor")) is int and guard["cursor"] >= cursor,
                    "Original LP readback guard changed process, world, scope or event cursor")
            cursor = guard["cursor"]

        for (_, row), args in zip(reads, ({"kind": "extensions"}, {"kind": PROVIDER, **PROBE_ARGS}), strict=True):
            request_id, response = row.get("clientRequestId"), row.get("result")
            require(row.get("kind") == "tool" and in_scope(row, scope) and canonical(row.get("args")) == canonical(args) and
                    (not require_current_fences or port_matches(row, port)) and
                    type(request_id) is str and re.fullmatch(r"[0-9a-f]{32}", request_id) and request_id not in request_ids and
                    type(response) is dict and not response.get("error") and not response.get("isError"),
                    "Missing original scoped LP readback registry or probe reply")
            request_ids.add(request_id)
        registry, probe = (row["result"] for _, row in reads)
        entries = registry.get("extensions")
        require(type(entries) is list and len(entries) <= 512, "Original LP readback registry is unavailable")
        found = [row for row in entries if type(row) is dict and type(row.get("kind")) is str and
                 row["kind"].casefold() == PROVIDER]
        require(len(found) == 1 and found[0]["kind"] == PROVIDER and type(found[0].get("descriptor")) is dict,
                "Original LP readback registration is missing or ambiguous")
        descriptor = found[0]["descriptor"]
        schema = descriptor.get("inputSchema")
        require(descriptor.get("readOnly") is True and type(schema) is dict and
                sha256(canonical(schema)).hexdigest() == INPUT_SCHEMA_SHA256 and canonical(latest["providers"]) == canonical(
                    {PROVIDER: {"inputSchema": schema, "inputSchemaSha256": INPUT_SCHEMA_SHA256,
                                "probeFields": sorted(PROBE_FIELDS)}}),
                "Original read-only LP descriptor differs from the pinned schema or admission")
        require(canonical({key: probe.get(key) for key in PROBE_FIELDS}) == canonical(PROBE_FIELDS),
                "Original LP probe did not return its pinned player and readback contract")
        proofs.append({"worldGeneration": world, "phaseLine": phase_line, "guardLines": [line for line, _ in guards],
                       "registryLine": reads[0][0], "probeLine": reads[1][0], "admissionLine": admission_line,
                       "scenarioStep": scope, "admissionSha256": sha256(canonical(latest)).hexdigest()})

    require(canonical(state.get("inspectDependencyAdmission")) == canonical(latest) ==
            canonical(result.get("inspectDependencyAdmission")),
            "Latest LP readback admission differs across original state, result and journal")
    return {"provider": PROVIDER, "policySha256": policy_hash, "inputSchemaSha256": INPUT_SCHEMA_SHA256,
            "modules": first_images, "worlds": proofs, "requestIds": sorted(request_ids),
            "currentFencesVerified": require_current_fences}


def world_guard(row, state, world, initial):
    transition = "initialWorldTransition" if world == initial else "ownedLoadTransition"
    cursor = row.get("cursor")
    require(row.get("kind") == GUARD and canonical(row.get("game")) == canonical(state["game"]) and
            type(row.get("generation")) is int and row["generation"] == world and port_matches(row, state["port"]) and
            type(cursor) is int and cursor >= 0 and
            row.get("basis") == transition + " and contiguous native lifecycle; old probe remains invalid",
            "Original LP readback guard lost its admitted process, generation, port or cursor")
    return {"transitionKey": transition, "game": state["game"], "port": state["port"],
            "worldGeneration": world, "cursor": cursor}


def verify_observations(state, steps, observations, scopes, contexts, admissions, *, executor_archive):
    """Bind every accepted LP poll to its raw port and its before/after module images."""
    require(admissions["currentFencesVerified"] is True, "Expected the current fenced LP readback admission")
    require(sha256(executor_archive).hexdigest() == FENCED_PROVIDER_ARCHIVE_SHA,
            "Expected the pinned fenced LP readback assertion evaluator")
    worlds = admissions["worlds"]
    initial = worlds[0]["worldGeneration"]
    request_ids = set(admissions["requestIds"])
    checked, cursors, poll_rules = {}, {}, []
    for step in steps:
        args = step["args"]
        if step["tool"] != "inspect" or args.get("kind") != PROVIDER:
            continue
        name = step["name"]
        accepted, context = observations[name], contexts[name]
        world = next((record for record in reversed(worlds) if record["admissionLine"] < accepted["line"]), None)
        require(world is not None, "Original LP read precedes its world admission: " + name)
        by_attempt = {}
        for line, row in scopes[name]:
            if (row.get("kind") not in {GUARD, OBSERVED} and
                    not (row.get("tool") == "inspect" and row.get("args", {}).get("kind") == PROVIDER)):
                continue
            scoped = row.get("scenarioStep", {})
            attempt = scoped.get("requestAttempt")
            require(type(attempt) is int and 1 <= attempt <= context["requestAttempt"] and
                    canonical(scoped) == canonical({**context, "requestAttempt": attempt}),
                    "LP readback has a foreign scoped request attempt: " + name)
            by_attempt.setdefault(attempt, []).append((line, row))
        require(by_attempt and list(by_attempt) == list(range(1, context["requestAttempt"] + 1)),
                "Missing an original LP readback poll: " + name)
        previous = world["admissionLine"]
        trials, replies = [], []
        for attempt, rows in by_attempt.items():
            require(len(rows) == 4, "LP poll needs its two original world guards, raw read and observation: " + name)
            (before_line, before), (raw_line, raw), (after_line, after), (observation_line, witness) = rows
            first = world_guard(before, state, world["worldGeneration"], initial)
            last = world_guard(after, state, world["worldGeneration"], initial)
            request_id, reply = raw.get("clientRequestId"), raw.get("result")
            generation = world["worldGeneration"]
            require(previous < before_line < raw_line < after_line < observation_line and
                    cursors.get(generation, 0) <= first["cursor"] <= last["cursor"]
                    and raw.get("kind") == "tool" and raw.get("tool") == "inspect" and
                    canonical(raw.get("args")) == canonical(args) and port_matches(raw, state["port"]) and
                    type(request_id) is str and re.fullmatch(r"[0-9a-f]{32}", request_id) and request_id not in request_ids and
                    type(reply) is dict and not reply.get("error") and not reply.get("isError"),
                    "Original LP readback endpoint, reply, ordering or request identity changed: " + name)
            require(witness.get("kind") == OBSERVED and witness.get("kindName") == PROVIDER and
                    witness.get("admissionSha256") == world["admissionSha256"] and
                    witness.get("requestSha256") == sha256(canonical(args)).hexdigest() and
                    witness.get("replySha256") == sha256(canonical(reply)).hexdigest() and
                    canonical(witness.get("before")) == canonical(first) and
                    canonical(witness.get("after")) == canonical(last) and
                    all(canonical(witness.get(key)) == canonical(admissions["modules"])
                        for key in ("modulesBefore", "modulesAfter")),
                    "Original LP readback does not preserve its admitted module images or guarded response: " + name)
            request_ids.add(request_id)
            previous = observation_line
            cursors[generation] = last["cursor"]
            replies.append(reply)
            trials.append({"attempt": attempt, "guardLines": [before_line, after_line], "rawLine": raw_line,
                           "observationLine": observation_line})
        require(raw_line == accepted["line"] and canonical(reply) == canonical(accepted["response"]),
                "Accepted LP read detached from its final fenced reply: " + name)
        checked[name] = {"worldGeneration": world["worldGeneration"], "port": state["port"], "attempts": trials}
        poll_rules.append((name, step.get("assert", []), replies))
    require(checked, "An LP attempt needs at least one original fenced readback")
    with TemporaryDirectory(prefix="lp-readback-assertions-") as temporary:
        path = Path(temporary) / "executor.zip"
        path.write_bytes(executor_archive)
        result = subprocess.run([sys.executable, "-I", "-B", "-X", "utf8", "-c", POLL_CHECK, str(path)],
                                input=canonical(poll_rules), capture_output=True, timeout=30)
    require(result.returncode == 0, result.stderr.decode("utf-8", errors="replace").strip()
            or "The reviewed LP readback assertion evaluator did not complete")
    return checked
