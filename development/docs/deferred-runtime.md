# Background actor runtime

Status: implemented development candidate, 2026-11-03. Native compilation and
offline correctness/load checks do not qualify Skyrim event delivery, reference
lifetime, SKEE latency, outfits or SE/AE/VR behavior in a running game.

```mermaid
flowchart LR
    engine["Game events / loaded actor observation"] --> inbox["Bounded scalar inbox"]
    inbox --> capture["Game task: resolve identity, select, timestamp, classify"]
    capture --> commands["Per-actor chronological resolved commands"]
    commands --> worker["One below-normal-priority worker: physiology + morph projection"]
    worker --> results["Newest immutable result per actor"]
    results --> apply["Fair, budgeted game-task SKEE application"]
    commands <--> save["SKSE checkpoint + every unapplied event + pending inbox"]
```

## Ownership and replaceable boundaries

* `Core.cpp` contains the unchanged physiological and morph formulas. The DLL
  and Morphbench WASM use the same portable core; the native thread/executor is
  a separate library and is not compiled into browser WASM.
* `Config.cpp` validates the complete editable configuration. Runtime shares an
  immutable configuration. Each admitted command copies the original resolved
  activity, growth/decay/nutrition rules and source observation; changing files
  cannot reinterpret accepted work, including after a save/load.
* `ObservationInbox` holds at most 1024 scalar event receipts. Event callbacks
  never create one SKSE task per hit. The timer queues at most one pending pump;
  each pump drains a bounded number of receipts. Overflow is counted/logged,
  never an eviction of an earlier accepted receipt.
  A receipt is acknowledged only after all its eligible numerical commands fit.
  A blocked hit can train two actors: `enqueueBatch` admits both or neither.
  Numerical backpressure retains the original FIFO head, day and participant
  barriers; it does not remove and reconstruct the event. Optional projection is
  requested after acknowledgment so an allocation failure cannot replay training.
* `Runtime.cpp` owns game observation, selection, transient geometry/weak-handle
  witnesses, configuration lifetime and the application queue. Engine references,
  3D objects, SKEE interfaces and callbacks never enter numerical jobs.
* `Deferred` owns committed per-actor state, pending chronological commands,
  one worker, deadlines, generations/incarnations and coalesced results. It
  copies up to the configured batch size (64 by default) into a reusable
  buffer and computes outside its mutex. It prepares result publication before
  advancing the committed sequence. If a job fails, its original commands stay
  in the checkpoint and the worker reuses the due entry for a retry after
  100 ms. An intervening load or actor-incarnation change invalidates the old
  attempt. Failed worker attempts are counted separately from admission refusals.
  The offline idle check also accounts for retained pending commands.
* `MorphQueue` owns the latest ready result or clear per actor. It coalesces
  superseded results, rotates deferred actors and resolves eligibility and
  identity immediately before a provider write.

An engine weak-handle change invalidates jobs/results and renews numerical
incarnation while retaining every physiological field and pending event. A
different remapped ActorBase identity retires/reseeds the logical record. Handles
and 3D tokens are never saved. Confirmed deleted references release tracking and
application capacity. Same-base dynamic reference recycling without a deletion
witness remains an engine qualification case; a transient handle is not proof of
a new logical actor.

Selection batches and restore prepare their required queues before publishing
the new selection or session. If the game task cannot allocate a result buffer,
the ready result stays available to the next drain.

## Scope and defaults

```json
"actors": {"player": true, "companions": false, "otherNPCs": false},
"scheduling": {
  "computeDelaySeconds": 2.0,
  "npcIntervalSeconds": 15.0,
  "applyBudgetMilliseconds": 1.0,
  "captureBudgetMilliseconds": 1.0,
  "maxApplyPerTick": 2,
  "captureActorsPerTick": 32
}
```

Selection is gated by `enabled`. The player uses `actors.player`. Player
teammates use `actors.companions`, and other NPCs use `actors.otherNPCs`.
Companion frameworks must expose teammate status. An older settings file with
`allNPCs: true` and no `otherNPCs` enables both NPC groups.
Living humanoid `ActorTypeNPC` references use the configured male/female profile.
Race/body availability and actual TRI compatibility still require qualification.

The player is observed each configured tick. Known companions have an independent
fair observation pass so a large incidental registry cannot put them at its tail.
Known actors and high-process discovery have their own cursors; each of these
three passes gets one third of the capture time budget and at most the configured
actor count. Ordinary NPC movement is admitted no more often than
`max(tickSeconds,npcIntervalSeconds)`. Oversized sampling gaps are rejected by the
same movement classifier rather than credited as continuous exercise. Discovery
latency under crowding is not a hard deadline. There is no full world-form scan.

Appearance work has three bounded fair lanes for `player`, `companions` and
`otherNPCs`. They share the same numerical worker and the existing per-pump
check, application and time limits. While a restored NPC is unresolved, any
fallback clear of owned morphs preserves its numerical checkpoint, and the
next actual engine observation confirms its current teammate role.

Selected unloaded actors retain checkpoints and receive no periodic projection
or mesh refresh. Elapsed game time is folded on their next actual observation;
unobserved exercise/meals are not inferred. Standalone NPC nutrition uses that
model's elapsed-time basal expenditure. Bethesda Survival globals belong only
to the player: NPC `survival` is unavailable; NPC `auto` falls back to standalone.
When a reference cannot be resolved, an active actor can retain that status if
the current scope selects it without a teammate observation. A paused actor
resumes only after a resolvable, eligible actor is observed. This applies both
to periodic reconciliation and to configuration reload.

## Time, configuration and selection barriers

All physiology uses absolute Skyrim game days, not worker execution time.
Locomotion units remain real sampled seconds. The worker's monotonic clock
only chooses when a job runs; it never changes the action timestamp.

Hit/equip events do not contain an engine timestamp. Their scalar receipts use
the last safely observed calendar sample (normally within the 200 ms pump
cadence, possibly older during a stalled task queue). This is an explicit adapter
resolution limit, not an exact timestamp assertion. Original stamped receipts
are saved, and routine advancement is withheld for an actor while older receipts
remain. Save also stamps any legacy unstamped receipts in the original inbox,
so continuing the save and loading it use the same clock assignments. Resolved
commands are ordered; an invalid/backwards command is refused and logged.
The last safely sampled pause flag filters new hit receipts. A hit already in
the inbox survives a subsequently paused pump, save and retry. Like the calendar
sample, this pause witness may be stale during a stalled game task; it is not an
engine-provided event timestamp. Explicit integration actions and consumed food
are admitted in paused menus, where a real craft/meal may occur.

For consumed food, the first eligible game-task preparation freezes a scalar
nutrition-provider observation in the raw receipt. Numerical admission refusal
retains it along with its original day and origin. A later provider change or
co-save reload cannot change that prepared meal's surplus decision. This is a
first-preparation witness, not a synchronized event-time hunger measurement.

Configuration reload first resolves earlier inbox receipts and queues old-rule
time barriers. Scope changes are preflighted/admitted as an atomic batch; a
refused batch leaves the old configuration and selection active. Other queued
old-rule barriers are harmless elapsed-time reconciliations. A dismissed
companion's OFF cutoff has a separate durable emergency slot if the ordinary
control queue is full. An observed eligibility loss invalidates the affected
origins and records the cutoff at that observation even if raw receipts are
still pending. Previously admitted numerical work precedes the cutoff, and raw
receipts preserve their original timestamps and order. An opposite resume
waits until that cutoff folds; all newly accepted work then uses the new rules.
If any earlier receipt still faces numerical backpressure, reload is refused
before adding time barriers or changing its rules. Call reload again after the
queue drains; it never silently reinterprets old receipts under a new catalogue.

OFF clears the current and legacy Living Physique morph contributions, stops action admission and preserves form.
After a quick OFF→ON, numerical history still folds in order. Appearance
updates resume once the worker processes the latest selection command. The game
task invalidates appearance results it already received before selection changed.
Resume excludes the disabled interval by rebasing state/nutrition time and each
region's grace timestamp. Daily load is preserved at resume; the next calendar
day replenishes quota normally. A disabled actor does not accumulate exercise,
food, hunger or decline for the excluded gap. Missing 3D alone is not OFF.

A tracked human temporarily changing to a nonhumanoid form suspends training and
retains its numeric human SKEE contributions. Consumers can still read those
source values while applying their own transformed-body targets. Suspension uses
the same durable pause/resume clock barriers and survives save/load. Returning to
a supported human form resumes the stored condition and excludes the suspended
interval. Opting out, death, an unsupported selected profile or a changed logical
actor identity still retires or clears the owned contributions. Actors first
encountered as nonhumanoids do not acquire a human source record.

## Scheduling and bounds

The worker blocks on a condition variable when idle. Windows below-normal
priority affects only that worker, not Skyrim's process priority. Earliest due
time is retained when later events arrive, preventing endless debounce. Ready
actors are processed fairly in bounded prefixes. Each actor has one authoritative
checkpoint and no competing state jobs. The runtime can retain 4096 nonplayer
records and one reserved record for the player, including corresponding view and
application slots. Enabling the player after loading a full NPC registry needs
no NPC eviction. Actions, including movement, share the 16384 global/1024
per-actor limits and the checkpoint byte budget. The game runtime reserves
part of those limits for classified movement. Pure clock advancement and raw
action receipts leave that space free. Admitted movement enters the same per-actor
sequence with its original day, seconds, rules and Survival sample. A snapshot
preserves it exactly as an ordinary activity command. The movement allowance
keeps the existing two selection-control positions and one emergency OFF cutoff
per actor. The reserved player record uses the existing envelope margin.

The physical anchor advances on every sampled frame, including excluded frames
and numerical refusals. An older raw receipt prevents simulation from advancing
and breaks the physical sample chain for that pass. When all movement capacity
is exhausted, a new interval may be refused, with a logged counter. Older
admitted intervals remain in the checkpoint and no later sample can bridge a
known excluded or skipped frame.

Results carry actor incarnation, numerical revision and a per-actor projection
request token. Config/profile/nutrition-source changes supersede that token;
old sessions and stale projection policy cannot apply. A changed 3D forces owned
key reconciliation using the newest valid numerical result.

The 200 ms game-task pump starts at most `maxApplyPerTick` refreshes and stops
before the next one once its time budget is spent. It also bounds the number of
deferred/invalid queue checks. Dispatch delay over 50 ms postpones optional
refreshes, with a 10-second progress escape. This is a load hint, not knowledge
of render-idle time. A single engine/SKEE refresh can exceed the budget and is not
interruptible. No FPS or hardware-independent NPC-capacity claim follows.

## Persistence and cancellation

One SKSE `LPAS` record contains `LPDF` schema 2 (reads schema 1), bounded to
32 MiB: IDs/base IDs, exact LPST state, held nutrition observation, selection,
committed sequence, every unapplied event and any emergency OFF cutoff. In-flight
prefixes stay in the pending list until a valid commit. Save copies state without
waiting for the numerical worker; it still pays bounded snapshot/encoding cost.
`LPIN` schema 4 (reads schemas 1–3, bounded to 1 MiB) preserves the pending scalar
inbox, its observed form origins, captured food rules and frozen food samples.
Both records have
length/schema/checksum validation; actor and event limits are enforced on load.
The optional LPNM version 1 record stores one byte of applied nutrition mode
authority. Values 0–2 store an explicit choice and 255 follows the configuration
file. An absent record retains legacy MCM migration. The selection is restored
before the first safe task can admit observations.
Schema 2 accepts a 4097th row only when a player record is present. A schema 2
co-save using this extra slot requires an updated DLL to load it. Existing saves
within the previous bounds remain readable, including full NPC-only checkpoints.
An orphan inbox or incomplete new-format pair is rejected.

Legacy player `LPST` SKSE versions 1/2 migrate from their exact 176/192-byte
formats; the 192-byte portable core codec remains unchanged. Actors and base IDs
are remapped with SKSE `ResolveFormID`; existence/type/3D are checked later on a
game task so unloaded dynamic references are not prematurely discarded.
Revert, pre-load and new game invalidate prior generations and per-save state.
An unsupported/corrupt load preserves bounded original records plus a durable
disabled marker; rollback preserves current state with a marker instead of
silently writing a fresh baseline. Failed record writes attempt the same marker.

## Reproducible verification

Run `python development/tools/build.py all --build-dir <external-build>`.
CTest covers the core/config/workbench, Deferred, ObservationInbox and the actual
MorphQueue/selection helpers. Run `living-physique-deferred-tests --benchmark
<report.json>` from the same Release build for four zero-delay stress bursts and
a nominal two-second-delay workload. It records exact sequential oracles, actual
four-body profiles, per-admission latency, worker time, whole-process CPU,
snapshot/codec costs, queue counts, process memory and idle job counts. Process
memory includes the harness/JSON/oracle; process CPU includes producer/oracle and
Windows CPU accounting is coarse. These are offline measurements on this PC.

Remaining validation: actual capture/teammate semantics, actor streaming/deletion,
save transitions, provider latency and visible/outfit behavior in Skyrim. Profile
compilation into indexed buffers and shared CLAW kernel extraction are still
separate optimizations; current bounded `MorphValues` maps are evaluated on the
worker. See [architecture-assessment.md](architecture-assessment.md).
