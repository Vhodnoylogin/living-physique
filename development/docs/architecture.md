# Living Physique architecture

## Scope and boundaries

Living Physique — Activity-Driven Body Morphs is an independent multi-actor
SKSE plugin with separate switches for the player, companions and other NPCs.
It combines activity-dependent growth and inactivity-dependent loss through
regional morphs. Loss of condition can take a character below its starting form.

RaceMenu/SKEE remains an external provider. This product does not patch, rebuild
or bundle RaceMenu. The background runtime and multi-actor persistence are
implemented; [deferred-runtime.md](deferred-runtime.md) documents their actual
contracts. CLAW and Living Physique compile the same pinned portable projection
source through the `morph-matrix-projection` CMake INTERFACE target; this adds no
shared runtime DLL. Product-specific input parsing, simulation and engine
adapters retain separate owners. Chronological age,
diseases, stat penalties and ActorBase weight changes remain outside the model.
Optional nutrition is a separate bounded visual state. It is disabled by default;
standalone food events or read-only Bethesda Survival samples feed the same pure
core used by the native DLL and WASM. See [nutrition.md](nutrition.md).

```mermaid
flowchart LR
    events["Skyrim events and locomotion"] --> activity["Validated activity units"]
    api["Papyrus integrations"] --> activity
    activity --> loads["Activity-to-region matrix"]
    loads --> core["Pure regional simulation: time, grace and quotas"]
    config["Validated JSON rules"] --> loads
    config --> core
    core <--> save["Versioned SKSE co-save"]
    core --> profiles["Body-specific signed region-to-morph matrix"]
    food["Food consumption / optional Survival globals"] --> nutrition["Pure optional nutrition reserve"]
    config --> nutrition
    nutrition --> profiles
    nutrition <--> save
    config --> profiles
    profiles --> skee["Owned-key SKEE adapter"]
    skee --> body["Selected actor body and equipped morph-enabled clothing"]
```

## Domain core

`Core.hpp/Core.cpp` has no Skyrim, filesystem, UI or timing dependency. Given the
same state, absolute game day, load and rules, it returns the same result. The
Deferred owner folds complete state values outside the game thread and commits
matching versioned results under a short mutex.

Six independently tracked regions are arms, shoulders, chest, core, back and
legs. Each has condition `c` in [-1, 1], last activity day and consumed daily
load. Zero condition produces zero owned morph contribution. There is no random
growth, hidden change to the user's baseline, or dependency on skill levels.

An activity distributes `units * scale * regionWeight` to its configured regions.
These coefficients form the activity-to-region matrix; the body's `above` and
`below` coefficients form a second, signed matrix after the stateful simulation.
Missing matrix cells contribute zero. The matrices, admitted activities and
clock/quota examples are specified in [activity-matrix.md](activity-matrix.md).
Accepted load is bounded by the remaining regional quota for floor(gameDay).
Training moves condition toward +1 with diminishing returns:

`cNext = 1 - (1 - c) * exp(-gain * acceptedLoad)`.

After the region's grace period, untrained elapsed game days move condition
toward -1:

`cNext = -1 + (c + 1) * exp(-decay * untrainedDays)`.

Advancement computes the exact overlap after lastActiveDay + graceDays, so decay
does not depend on tick partitioning. Positive regional activity refreshes grace
even after the daily gain cap. Midnight replenishes load quota. Negative,
non-finite or backwards-time input is rejected atomically. The initial rates
are editable provisional balancing values, not physiological measurements.

## Activity adapters

The native adapter samples displacement and actual locomotion state in real
seconds. It classifies walking, running, sprinting, swimming and sneaking.
Mounted/falling motion, loading stalls, cell transitions, menus and large jumps
are rejected. Small same-cell scripted movement during genuine locomotion is
not distinguishable by this heuristic. Room-scale movement without the engine's
locomotion state is not automatically credited as running in VR.

TESHitEvent supplies successful selected-actor melee/power/unarmed hits, ranged
weapon hits and blocked incoming hits. Bow bashes are melee. Spell sources do not train
weapon regions. Event callbacks capture scalar IDs and lifecycle generation;
a bounded scalar inbox replaces per-hit tasks. The game-task pump resolves and
uses engine objects. Each actor has independent state; NPC activity never trains
the player. The latest safe calendar sample timestamps raw receipts; physiological
commands retain their assigned times through delayed work and save/load.

`LivingPhysique.psc` defines a compiled optional integration API. SubmitActivity
queues a validated request; its return value means queued, not uncapped load
accepted. `smithing` is an API-defined activity without an automatic crafting
detector in this version. Integrations may add activity definitions in JSON. GetCondition
reads a synchronized snapshot; ReloadConfiguration validates a complete new
catalogue before replacement. No ESP or start-game-enabled quest is needed.
Actor-targeted `SubmitActivityFor` and snapshot queries use the same bounded
scalar inbox and per-actor owner; the original calls still target the player.
See [integration-api.md](integration-api.md) for eligibility, delayed results,
paused crafting menus and avoiding duplicate automatic activity submissions.

## Morph projection and ownership

Each profile maps positive and negative regional condition to exact body morph
identifiers with separately authored below/above coefficients and finite clamps.
Limits must contain zero. Projection sums contributions from regions sharing a
morph and bounds the result before converting to float. Profile names and morph
identifiers cannot contain embedded NULs or duplicate names.

Confirmed candidate families are HIMBO, basic CBBE, 3BA and BHUNP. Plain UNP
Renewal has no inspected morph TRI; its explicit unsupported descriptor cannot
be selected as working support. A morph-equipped UNP conversion would need a
separate verified profile. CBBE's basic TRI has no verified dedicated back-muscle
morph; its profile uses bounded torso/back volume proxies, without claiming an
isolated back muscle. The other families have their own verified targets.
See morph-profiles.md for exact sources and mesh-specific limitations.

The SKEE adapter uses the shared BodyMorph v4/v5 prefix and a private
`LivingPhysique.Morphs` key. RaceMenu restores this namespace from its co-save.
On the first projection in a session it removes any surviving legacy
`LivingPhysique.esp` contributions before rebuilding from the saved condition.
Both owned keys are cleared when a loaded actor is reconciled as excluded.
The adapter preserves base weight and foreign keys. It batches changed
values into one deferred UpdateModelWeight call. It rechecks owned values so
external resets can be corrected. Exact zero removes the owned morph entry
before the epsilon comparison; the threshold suppresses redundant nonzero
writes, not final cleanup.
Successful config/profile changes and changed player 3D force reconciliation.
Old owned names are removed on reset so switching profiles cannot leave stale
sculpting. Disable clears the owned key. RaceMenu's configured aggregation mode
still controls composition with other keys; key isolation does not enforce an
additive visual result. No current-only ActorUpdateManager/cache ABI is used.

## Lifecycle, persistence and scheduling

`Runtime` owns engine capture, immutable configuration and transient geometry;
`Deferred` owns the per-save registry and pure numerical worker; `MorphQueue`
owns budgeted application. One process-lifetime timer queues a pump every 200 ms,
with at most one pending timer task. The independent numerical worker blocks on a
condition variable and has below-normal priority on Windows. It never accesses
engine objects. No game tick or save waits for numerical completion.

Default capture is 1 s for the player/known companions and 15 s for incidental NPCs;
calculation delay 2 s batches chronological inputs. Application has a 5 s per-actor
cadence, a fair coalescing queue and global count/time budgets. Unloaded actors
catch up elapsed game time lazily. Disabling selection pauses its clock and grace;
re-enabling excludes the disabled gap. See [deferred-runtime.md](deferred-runtime.md)
for eligibility, overload, source timestamp resolution and delayed policy tokens.

A tracked human temporarily taking a nonhumanoid form uses the same durable
pause/resume boundaries, while retaining human SKEE contributions for consumers
such as CLAW. Training is denied during suspension; returning to a supported
human form resumes the saved condition and excludes the suspended interval.
Opting out, death and an unsupported selected profile remain exclusions that
clear this mod's contributions. Worker results cannot bypass the current
game-thread eligibility and incarnation checks.

The new per-save LPAS/LPDF schema 2 checkpoint stores independent actor/base IDs,
committed states, all pending commands (including in-flight prefixes), selection,
held nutrition observations and durable cutoff commands. A separate LPIN schema 4
record stores unresolved scalar receipts with observed ActorBase/race provenance
and optional captured food rules and samples. Schema 1 origins remain unknown and cannot receive
credit. See [event-form-boundary.md](event-form-boundary.md) for permanent
per-participant invalidation, remapping and the unknown first-action limit. Snapshotting both under the runtime mutex
prevents gaps and duplicate replay. Legacy player LPST schemas 1/2 still migrate;
the portable 192-byte core codec used by Morphbench is unchanged. Actor/base IDs
are remapped on load, then resolved/checked on game tasks. No actor pointer,
engine weak handle, thread, callback, provider interface or mesh token is saved.

Session generation and actor incarnation reject stale work across A→B→A, new
game and weak-handle rebinding. Staged load data is also preserved if saved before
restoration completes. Missing state starts at the current game day. Invalid or
unsupported records disable simulation with bounded copy-through and a durable
marker. At session start the adapter waits for a loaded player and the actual
GameDaysPassed global. A backwards adjustment within the same world contributes
zero simulation time. The next forward tick advances from the new calendar
origin. An optional LPCK co-save record preserves the resulting offset. On load
the adapter still rejects an actor history newer than the translated game clock.

## Shared source and independent provider use

The common evaluator is a source dependency hosted in CLAW, compiled separately
into each DLL and private WASM consumer. A hash-pinned dependency update requires
numerical compatibility checks; no shared runtime DLL or direct product calls
are introduced. Input collection, physiology/time, configuration and save records
remain owned by each product.

There is no product-specific gameplay integration between Living Physique and
CLAW. Living Physique writes ordinary human morph contributions to SKEE. CLAW
reads human morph values from that provider regardless of which mod supplied
them. This is ordinary third-party compatibility, not an LP-to-CLAW interface.
RaceMenu's aggregation policy remains authoritative. CLAW rejects feedback from
its own output names into human sources; LP neither reads CLAW outputs nor
changes ActorBase weight. Joint scenarios are compatibility regression tests,
not coupled release requirements or a new shared gameplay subsystem.

Tracked nonhumanoid suspension retains the human contributions and excludes the
paused interval from physiology. Resume, source removal/zero, foreign-key
preservation, case-insensitive identity and independent save/load are joint
regression boundaries. Delayed raw event receipts now use the separately tested
observed/notified-form fence, including the post-load starting window. Its native
adapter and actual notification delivery still need game qualification; retained
older game checks do not establish that new edge. Once these boundaries and the first RC are checked,
the products can be maintained in separate chats; shared-source changes still
require updating and testing the consumer pins.

## Build and verification boundary

One x64 DLL compiles CommonLib's SE/AE/VR paths together, with runtime-selected
relocations/layout accessors and an explicit candidate version/SKSE boundary.
Dependencies are pinned external inputs; builds do not install or launch games.
The code requires modern CommonLib including VR support, runtime-matched SKSE,
Address Library and RaceMenu. Skyrim Legendary Edition is outside the x64 target.

Offline checks exercise formulas, caps, time and regional independence, signed
projection, validation, corrupt/truncated serialization, actual distributed JSON
and movement/combat admission. They do not establish event delivery, SKEE task
ordering, equipped-mesh deformation or visual quality in any Skyrim runtime.
The [0.2.0 report](release-0.2.0.md) separates the current game runs from
older evidence. The November RC6 DLL had focused SE acceptance for exact-zero key removal with a foreign provider preserved;
human/wolf source retention and save/load with CLAW; real unarmed combat;
scope/scripted-movement exclusion; and standalone NPC nutrition, post-cap
expenditure and food/potion classification. The reports bind the exact DLL and
retain restoration results. See [release-readiness-20261111.md](release-readiness-20261111.md)
for raw run identities and the independent inherited/offline evidence.

These tests do not qualify AE/VR execution, Bethesda Survival timing, paused
inventory consumption, all weapon/block event types, every body/outfit, or
large-NPC streaming and companion-framework behavior. The first release remains
private and unpublished. Preparation and startup failures are retained separately
from passing subject evidence.

The bundled editor source is an additional offline adapter. It compiles
the exact portable C++ sources into WebAssembly, with an explicit dependency lock,
and applies evaluated morphs through the host's public scoped-preview SDK. The
same configuration validators serve filesystem and in-memory JSON consumers.
`Workbench.cpp` and its native JSONL CLI expose simulation/classifier/codec
operations for native/WASM comparison; see [workbench.md](workbench.md).
The `describe` operation exposes both matrices and time rules from C++; activity
and time operations also return regional decay/training deltas and accepted
load. The game and workbench adapters share activity scaling rather than
maintaining separate formulas. Both products perform source-to-target projection.
CLAW's `Projection.h` and `Projection.inl` provide the shared numerical evaluator for transforms,
products, reduction, target bounds, scaling and final precision conversion.
`Core.cpp` binds six region values and optional reserve to seven opaque numeric
indices, and maps target indices back to profile names after successful numeric
evaluation. Its endpoint edges retain their seven-term order; a disabled reserve
has an explicit positive-zero term. The caller selects binary64 coefficients,
scaled compensated reduction, signed bounds, scale one and float32 results.
These are numerical settings; the shared code knows no activity, nutrition,
body, actor, engine, provider or application meaning. Workspace and output
buffers belong to the caller; all numeric checks finish before output publication.
Native CMake and the WASM builder share a source resolver. The 0.2.0 release
requires an explicit local snapshot. SHA-256 checks cover the public header,
template implementation and CMake target. A sibling checkout is never selected
automatically. See [build.md](build.md) for the corresponding source package.
Matrix-vector complexity, compiled-profile/result structures and
deferred actor work are described in [matrix-runtime-design.md](matrix-runtime-design.md).

The implementation has editable JSON, a Morphbench matrix/rate editor with
native-file exports, an integration API and an optional SkyUI MCM with three
nutrition choices (fitness only, standalone nutrition, read-only Bethesda
Survival). The current [SE release report](release-0.2.0.md) covers the
menu, readbacks, captures and scope of in-game testing. The earlier
[shared-matrix-proposal.md](shared-matrix-proposal.md) records design considerations
for the implemented shared evaluator and the remaining repository/ABI proposal.
Authored exercise animations, automatic craft detectors and a morph-equipped
plain-UNP asset set are subsequent work. The four supported profiles have static
Morphbench calibration. The SE photos show one HIMBO setup. Other presets,
outfits and animation require individual checks.
