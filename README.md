# Living Physique — Activity-Driven Body Morphs

Living Physique is free of charge and open source. The original code and
documentation are available under the [MIT License](LICENSE). Third-party
components retain their own licenses.

An independent Skyrim SKSE plugin with separate player, companion and all-NPC
switches. Activities train six body regions;
inactivity gradually reduces condition and may take it below the starting form.
RaceMenu/SKEE supplies morph application and remains a separate dependency.
Optional nutrition tracks visual depletion and fat independently of muscle
condition. It can run alone or read Bethesda Survival Mode; it is off by default.

The optional [SkyUI MCM](development/docs/mcm.md) adds one three-choice menu: fitness
only, fitness with Living Physique nutrition, or fitness with official Bethesda
Survival hunger. Its regular ESP/PEX component is separate from the core DLL and
JSON configuration. Its scoped SE selection and saved-choice restoration case
passed; [release readiness](development/docs/release-readiness-20261111.md) records
the exact private candidate and the remaining runtime/visual limits.

One below-normal-priority numerical worker folds timestamped actions and projects
morphs outside the game thread. A separate bounded queue applies ready results
through SKEE on the game thread. Player-only remains the default; companions and
other NPCs are opt-ins. Unloaded actors keep their state and catch up lazily, with
no invented offscreen exercise or meals. See
[deferred-runtime.md](development/docs/deferred-runtime.md) for switches, limits,
save semantics and reproducible offline load tests.

This is unreleased development source. Native build coverage and actual game
qualification are separate. The four supported profiles have initial static
Morphbench calibration on source-accounted high-weight bodies; a successful
compilation does not qualify other presets, outfits or game compatibility.

Production code and resources live in `development/src/main/`.
Offline tests and inspection scenarios live in `development/src/test/`. Generated files are
kept in ignored `target/` or an explicit external build directory. No dependencies
or original third-party mod assets are redistributed with this source.

See `development/docs/architecture.md` and `development/docs/build.md` for the contract
and build instructions. The initial configuration is intentionally editable JSON.

The [Morphbench editor](development/src/main/morphbench-plugin/README.md) is part of Living Physique. It compiles this
repository's portable C++ into WebAssembly. Its dependency lock pins the actual
simulation, parser, activity classifiers, codec and body profiles. The JSONL
comparison executable and protocol are documented in `development/docs/workbench.md`.
The workbench edits both matrices and regional growth/decline rates, replays a
sequence of activity, combat and meals, and exports native settings and profiles.
Build it from this checkout with [the editor instructions](development/src/main/morphbench-plugin/src/main/docs/build.md).
Install the editor ZIP into Morphbench. The game archive stays independent.

The source-grounded [matrix and actor-scheduling design](development/docs/matrix-runtime-design.md)
compares CLAW and Living Physique and specifies numeric result storage. The
background actor runtime binds its named state and morph outputs to the same
pinned numerical matrix evaluator used by CLAW. Activity, nutrition and engine
interpretation remain outside that evaluator. Native and Morphbench builds
compile the shared header directly.

Both builds acquire that exact source through an immutable commit/hash manifest
and checked generated caches. A sibling CLAW checkout is unnecessary; offline
builds accept a verified cache or explicit source directory. See
[build instructions](development/docs/build.md) for the dependency boundary.

The [two-layer profile format](development/docs/matrix-layers.md) authors athletic
and nutrition coefficients separately over one shared output list. Current
defaults use signed endpoint S responses with provisional endpoint coefficients.
Native and private WASM builds have exact numerical parity checks. Controlled SE
cases exercised signed responses and the actual MCM; default pacing, outfits,
active Survival timing and AE/VR remain unqualified. Historical RC7
acceptance belongs to its retained linear profiles and exact DLL.

The [first-release readiness record](development/docs/release-readiness-20261111.md)
records the qualified SE scenarios, current private package scope and remaining
game coverage. The initial Nexus draft remains unpublished.

[Papyrus integrations](development/docs/integration-api.md) can report actual actions
for the player or a selected NPC and read cached condition/nutrition snapshots.
Bounded numerical backpressure retains event receipts; a blocked hit's two actor
commands are admitted atomically before its receipt is acknowledged. The
[observed-form event fence](development/docs/event-form-boundary.md) rejects stale or
unknown participant origins. LPIN schema 4 preserves sampled food rules across
save/load, with readers for schemas 1–3. Newly seen actors can lose an action
before their first safe sample.


## Architecture and source layout

The [graph snapshot](architecture/graph/graph-snapshot.json) retains historical paths from 9df8c13f4820943379b9c68558a67d14aa39cd22. Resolve old src/ under development/, main and test docs under development/docs/ and development/docs/testing/, and native build and package scripts under development/tools/. The editor lock uses paths relative to development/.

See [runtime boundaries](development/docs/runtime-constraints.md) and [editor constraints](development/docs/editor-constraints.md).
