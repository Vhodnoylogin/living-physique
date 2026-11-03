# Living Physique architecture

## Scope and boundaries

Living Physique — Activity-Driven Body Morphs is an independent player-only
SKSE plugin. It combines activity-dependent growth and inactivity-dependent loss
through regional morphs. Initial form lies inside the possible range: losing
condition can take the character below the appearance they began with.

RaceMenu/SKEE remains an external provider. This product does not patch, rebuild
or bundle RaceMenu. NPC simulation, chronological age, diseases, imposed
stat penalties and ActorBase weight changes are outside this implementation.
The requested foreground/deferred NPC architecture is specified separately in
[matrix-runtime-design.md](matrix-runtime-design.md); the current binary and
save format remain player-only.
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
    skee --> body["Player body and equipped morph-enabled clothing"]
```

## Domain core

`Core.hpp/Core.cpp` has no Skyrim, filesystem, UI or timing dependency. Given the
same state, absolute game day, load and rules, it returns the same result. The
runtime owns state and commits the complete returned value under its mutex.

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

TESHitEvent supplies successful player melee/power/unarmed hits, ranged weapon
hits and blocked incoming hits. Bow bashes are melee. Spell sources do not train
weapon regions. Event callbacks capture scalar IDs and lifecycle generation;
tasks resolve and use engine objects. Player-only filters prevent NPC activity
from modifying the player.

`LivingPhysique.psc` defines a compiled optional integration API. SubmitActivity
queues a validated request; its return value means queued, not uncapped load
accepted. `smithing` is an API-defined activity without an automatic crafting
detector in this version. Integrations may add activity definitions in JSON. GetCondition
reads a synchronized snapshot; ReloadConfiguration validates a complete new
catalogue before replacement. No ESP or start-game-enabled quest is needed.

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
`LivingPhysique.esp` key. The suffix is a namespace, not a required plugin.
It never clears all morphs, another key, or ActorBase weight. It batches changed
values into one deferred UpdateModelWeight call. It rechecks owned values so
external resets can be corrected; the epsilon limits insignificant writes.
Successful config/profile changes and changed player 3D force reconciliation.
Old owned names are removed on reset so switching profiles cannot leave stale
sculpting. Disable clears the owned key. RaceMenu's configured aggregation mode
still controls composition with other keys; key isolation does not enforce an
additive visual result. No current-only ActorUpdateManager/cache ABI is used.

## Lifecycle, persistence and scheduling

The runtime encapsulates configuration, simulation state, provider binding and
transient movement/morph observations. Engine operations and provider writes
run in SKSE tasks. A process-lifetime worker only schedules tasks, never accesses
game objects, and allows at most one timer task in the queue. Work carries a
generation captured at admission and rechecked under the state lock; loading
another save invalidates old work. The worker polls at 200 ms; configured
simulation sampling defaults to 1 s and morph reconciliation to 5 s.

State is saved into a project-specific SKSE co-save record (no external per-player
JSON). Schema 2 stores a stable 192-byte little-endian representation with magic,
version, payload length and checksum. Decode requires exact length, finite and
consistent fields, and a valid checksum; output is replaced only on success.
The 176-byte schema-1 reader migrates muscle state without inventing a food
history: nutrition starts at zero on the saved game day. Schema 2 adds the
reserve and its clock as two binary64 fields.
Actor pointers, game handles, provider interfaces and cached mesh tokens are not
serialized. Loading a valid saved state preserves current condition and daily
quota. Missing state initializes at the current game day. Backwards game clocks
suspend the session instead of granting extra quota or reversing decay.

Unreadable, duplicate or unsupported state disables simulation. Bounded original
records are retained byte-for-byte for copy-through on subsequent saves, with
a durable invalid-state marker to prevent a later silent baseline reset.
Records above the 1 MiB retention limit are not allocated; their failure remains
durable. Revert/new-game clears per-save state and transient observations.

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
Those require the separate in-game scenarios in src/test/README.md through the
project's Skyrim-Polygon workflow. No runtime has been game-qualified yet.

The independent Morphbench plugin is an additional offline adapter. It compiles
the exact portable C++ sources into WebAssembly, with an explicit dependency lock,
and applies evaluated morphs through the host's public scoped-preview SDK. The
same configuration validators serve filesystem and in-memory JSON consumers.
`Workbench.cpp` and its native JSONL CLI expose simulation/classifier/codec
operations for native/WASM comparison; see [workbench.md](workbench.md).
The `describe` operation exposes both matrices and time rules from C++; activity
and time operations also return regional decay/training deltas and accepted
load. The game and workbench adapters share activity scaling rather than
maintaining separate formulas. Both products perform source-to-target projection.
A shared evaluator needs explicit numeric policies for their different rounding,
reduction and clamp contracts; these differences do not prevent sharing the
mechanism. Matrix-vector complexity, compiled-profile/result structures and
deferred actor work are described in [matrix-runtime-design.md](matrix-runtime-design.md).

The implementation has editable JSON, a Morphbench matrix/rate editor with
native-file exports, and an integration API. The concrete proposal for sharing
CLAW's matrix evaluator is [shared-matrix-proposal.md](shared-matrix-proposal.md);
it preserves both products' numeric contracts and has not changed CLAW.
A graphical
MCM, authored exercise animations, automatic craft detectors and a morph-equipped
plain-UNP asset set are subsequent work. The four supported profiles have static
Morphbench calibration; other presets, outfits, animation and game appearance
remain separate verification work.
