# Living Physique — Activity-Driven Body Morphs

Living Physique is free of charge and open source. The original code and
documentation are available under the [MIT License](LICENSE). Third-party
components retain their own licenses.

Living Physique is a Skyrim SKSE plugin. Movement and combat change six body
regions independently. Rest can gradually lower condition below the starting
shape. Optional nutrition tracks a visual reserve separately. Only the
player is tracked by default, with nutrition off.

## First release · 0.2.0 for Skyrim SE

Choose **Core** for the ESP-free game plugin and Papyrus API, or **With MCM**
for the same files plus the [SkyUI menu](development/docs/mcm.md). Install
the matching RaceMenu, SKSE, Address Library and a BodySlide body with morphs.
See the [player guide](development/src/main/resources/USER.md) for body
selection, installation, settings, troubleshooting and save behavior.
[Руководство на русском языке](development/docs/guide.ru.md).

The [first release report](development/docs/release-0.2.0.md) records what
was tested on SE 1.7.104. The older [November report](development/docs/release-readiness-20261111.md)
describes different binaries. A build that targets multiple versions of Skyrim
does not establish that it runs on all of them.

## Runtime and development

One below-normal-priority numerical worker folds timestamped actions and projects
morphs outside the game thread. A separate bounded queue applies ready results
through SKEE on the game thread. Companions and other NPCs can be enabled
independently. Unloaded actors keep their state and catch up lazily, with
no invented offscreen exercise or meals. See
[deferred-runtime.md](development/docs/deferred-runtime.md) for switches, limits,
save semantics and reproducible offline load tests.

The release gallery shows covered HIMBO, CBBE, CBBE 3BA and BHUNP examples.
The independent [Morphbench editor](development/morphbench-plugin/README.md)
uses the same C++ model. Both weight endpoints are checked for the training
series. Clothing, custom presets, animation and physics can change the result.

Production code and resources live in `development/src/main/`.
Offline tests and inspection scenarios live in `development/src/test/`. Generated files are
kept in ignored `target/` or an explicit external build directory. The development checkout excludes game assets and external SDKs.
The separate source companion contains matching redistributable build inputs.

See the [architecture](development/docs/architecture.md), [build guide](development/docs/build.md)
and [gallery recipe](development/tools/gallery/README.md). The initial configuration is editable JSON.

The editor compiles this repository’s portable C++ into WebAssembly. Its dependency lock pins the actual
simulation, parser, activity classifiers, codec and body profiles. The JSONL
comparison executable and protocol are documented in `development/docs/workbench.md`.
The workbench edits both matrices and regional growth/decline rates, replays a
sequence of activity, combat and meals, and exports native settings and profiles.
Build it from this checkout with [the editor instructions](development/morphbench-plugin/src/main/docs/build.md).
Install the editor ZIP into Morphbench. The game archive stays independent.

The source-grounded [matrix and actor-scheduling design](development/docs/matrix-runtime-design.md)
compares CLAW and Living Physique and specifies numeric result storage. The
background actor runtime binds its named state and morph outputs to the same
pinned numerical matrix evaluator used by CLAW. Activity, nutrition and engine
interpretation remain outside that evaluator. Native and Morphbench builds
compile CLAW's projection v1 header and template implementation separately.
The [input manifest](development/src/main/dependencies/projection-source.json)
identifies this local snapshot by file hashes and records its base commit.
Use the matching snapshot in the source companion or provide a verified
projection directory. No CLAW installation is needed to play. See the
[build instructions](development/docs/build.md).

The [two-layer profile format](development/docs/matrix-layers.md) authors athletic
and nutrition coefficients separately over one shared output list. Current
defaults use signed endpoint S responses with provisional endpoint coefficients.
Native and WebAssembly results matched exactly in the release scenarios.
Default pacing remains a balance choice.

[Papyrus integrations](development/docs/integration-api.md) can report actual actions
for the player or a selected NPC and read cached condition/nutrition snapshots.
Bounded numerical backpressure retains event receipts; a blocked hit's two actor
commands are admitted atomically before its receipt is acknowledged. The
[observed-form event fence](development/docs/event-form-boundary.md) rejects stale or
unknown participant origins. LPIN schema 4 preserves sampled food rules across
save/load, with readers for schemas 1–3. Newly seen actors can lose an action
before their first safe sample.

## Architecture and source layout

The repository’s `architecture/graph/graph-snapshot.json` retains historical paths from 9df8c13f4820943379b9c68558a67d14aa39cd22. Resolve old src/ under development/, main and test docs under development/docs/ and development/docs/testing/, and native build and package scripts under development/tools/. The editor lock uses paths relative to development/.

See [runtime boundaries](development/docs/runtime-constraints.md) and [editor constraints](development/docs/editor-constraints.md).
