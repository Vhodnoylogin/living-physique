# Verification inputs

## Release checks on SE

For a fresh native build run `python -B development/src/test/python/run_suite.py
--native target/native --component target/component/mcm` from the product root.
The command locates the native CLI and co-save inspector, configures the
component checks and reports skipped historical fixtures separately. The
[build guide](../../docs/build.md) describes the native and optional script tools.

The disposable tests use a private build of [LPReleaseRead.psc](papyrus/LPReleaseRead.psc)
to expose actor-based getters and a bounded menu wait to Skyrim Autotest.
Compile **only LPReleaseRead** against the product Papyrus sources, Bethesda
scripts and the [test-only declaration](papyrus/imports/NiOverride.psc).
RaceMenu supplies the actual runtime function. Never build or deploy that
declaration as NiOverride.pex. The game archives exclude these test probes.

For the separate 90-day photography scenario, [LPReleaseClock.psc](papyrus/LPReleaseClock.psc)
is a test-only global script. It accepts only the disposable QASmoke cell
and the default time scale of 20. It advances the clock by up to 2.1 game
days per call with a bounded temporary time scale, then restores and verifies
20. A target is an absolute game day including its fractional part. Check that
the world is unpaused, the first Journal tutorial is closed and the original
time scale has returned. End the disposable session on a timeout and avoid
saving it or repeating an uncertain call. This exercise probes the elapsed
calendar path. Ordinary waiting, sleeping and fast travel are separate cases.

Use a dedicated test profile and fresh disposable fixture. Keep user saves
and the original profiles untouched. Verify the delivered DLL, JSON, profiles
and scripts in the virtual filesystem. For live checks use the shared queue
through the managed runner. Check restoration and closure on every attempt.
The test progression and values are recorded in the
[release report](../../docs/release-0.2.0.md). For menu screenshots verify
the images themselves in addition to querying GFx values. Avoid engine
screenshot fallback with a reset profile counter. Its default filenames
can collide with existing images in the game directory.

## Earlier verification plans

Offline native tests run with the production core and configuration parser.
Build Release and run CTest through development/tools/build.py; assertions are not
used as the test oracle, so Release does not erase the checks.

CoreTests covers exponential growth/decay, grace overlap, partition invariance,
per-day regional caps and isolation, below-initial condition, invalid inputs,
signed bounded morph projection, zero-preserving limits and stable serialization.
The shared-evaluator binding regression checks named target order, positive and
negative endpoints, asymmetric signed bounds, tiny unpruned coefficients,
DBL_MAX cancellation with optional reserve, explicit neutral output/owned-key
cleanup and empty checked matrices through the production `lp::evaluate` API.
It also checks optional standalone/Survival reserve, food/exercise balance,
partitioned time, unavailable providers, independent muscle quotas and activity
expenditure after a quota is exhausted. Schema-1 records migrate to neutral
nutrition at their saved day; schema-2 nutrition corruption is rejected atomically.
It checks all truncated prefixes, single-bit changes at every byte, and
checksum-valid malformed payloads without partially overwriting decoded state.
ConfigTests parses the actual shipped JSON profiles, rejects invalid catalogue
changes, and exercises locomotion exclusions and weapon-hit classification.

## Frozen projection dependency

Run `python -m unittest discover -s development/src/test/python -p test_projection_dependency.py`.
These standard-library tests mock all network access and use temporary source
fixtures. They check complete verified acquisition, offline cache reuse, corrupt
or missing cache/override rejection without fallback, interrupted and oversized
downloads, manifest/pin disagreement and simultaneous publication. No sibling
CLAW checkout, compiler, game installation or external dependency prefix is used.

## Background runtime checks and load measurements

CTest additionally runs `DeferredTests`, `ObservationTests` and `SchedulingTests`.
Deferred compares chronological mixed activity/food/time against sequential core
results for all four actual body profiles, preserves in-flight save prefixes,
exercises A→B→A/new-game/retirement/weak-handle renewal, stale policy tokens,
pause/rebase, atomic selection batches and 4096 actors under normal/control/emergency
queue pressure. Observation checks bounded receipts, participant counts,
identical live/reloaded timestamp assignment across midnight, schema corruption,
malformed/deep JSON, invalid UTF-8 and 1000 arbitrary buffers. Scheduling tests the
complete scope truth table and the production MorphQueue's fairness, coalescing,
deletion and actor/time budgets with an explicit fake provider clock.
Ordinary-action batch admission tests atomic two-actor pressure/retry, duplicate
actor chronology, global/per-actor/byte/sequence bounds and unchanged checkpoints
after refusal. Inbox acknowledgment tests repeated refusal and a throwing
preparation callback. An integrated blocked-hit/API/food sequence crosses midnight
with a full defender queue and a paired save/load; both actors match the exact
sequential core result without missing or repeated training.

`WorkerFaultTests` injects allocation failures only in a separate test executable.
It checks retained commands during failed calculation and publication, recovery
with concurrent admission, stale work after restore or actor renewal, and result
drain under allocation failure. Recovered state is compared with the sequential
core result.

Run the actual Release executable:

```text
living-physique-deferred-tests --benchmark <report.json>
```

It emits four zero-delay stress workloads (1/16/256/4096 actors) and a nominal
2000 ms delay workload, comparing exact production results with the sequential
oracle. Metrics distinguish per-attempt admission latency, explicit retries,
worker wall time, whole-process CPU/working-set/private bytes and snapshot/codec
cost. Producer, oracle and JSON memory belong to the process measurements; coarse
Windows CPU accounting is not a per-thread meter. Idle numeric job count is more
precise than a claim of zero process CPU. Results do not measure SKEE, actual
engine capture, frame times or anatomy. See [deferred-runtime.md](../../docs/deferred-runtime.md).

## Deferred-state design examples

`python development/src/test/python/matrix-state-cases.py --native <workbench-CLI.exe> --output <report.json>`
drives the actual C++ JSONL CLI through four bounded cases: lifetime totals lose
daily quota resets; daily totals plus last-activity time lose earlier grace
refresh; meal/expenditure totals lose saturation order; lazy elapsed-time catch-up
matches partitioned idle advancement within tolerance. The explicit probe
activity and standalone nutrition override belong only to these examples.
No Python simulation formulas, NPC runtime, worker or performance claim is added.

## Stock pacing and nutrition reference

`python development/src/test/python/stock_pacing.py --native <workbench-CLI.exe> --wasm-plugin <plugin-directory> --output <report.json>`
checks the shipped rules and profiles with explicit workouts over 21 game days,
idle decline and a separate long break after training. It uses the same
`development/src/test/resources/stock-pacing.json` operation lists as the Morphbench
calibration capture, so actual geometry can be compared to identical numerical
conditions. The receipt records source/configuration and transport hashes,
all four profiles' morphs, and the native/WASM numerical comparison. The
nutrition cases change only the configured mode. They model meals, exercise,
deprivation and unavailable Survival using supplied samples. Real game event
delivery, timing, outfit fit and rendering still need independent evidence.

## Inspect owned SKSE co-saves

`living-physique-cosave-inspect <co-save.skse>` reads the SKSE format-1 envelope
and isolates the Living Physique block by serialization UID. The same production
C++ decoders validate LPDF, LPST and LPIN. The tool reports each actor's saved
conditions, reserve, clock and queue counts. Read-only input is bounded at
256 MiB. It refuses malformed, incomplete or invalid-marked LP data and omits
other plugins' payloads. It does not resolve saved FormIDs into a running game.

The [A/B persistence case](../../docs/testing/nutrition-boundaries.md) uses this inspection
to compare owned save bytes with committed player state before saving and after
loading. CTest covers envelope boundaries, exact plugin ownership, paired record
requirements, checksum errors and rejection of invalid-marked state.

## What the actor integration fixture measures

In QASmoke, `LPActorIntegrationQuest` freezes two independent humanoid NPCs,
waits for the API and their records, and submits `"smithing", 100.0` once
through `SubmitActivityFor` for the trained NPC. The control receives zero
submissions. The fixture checks cached regional condition for the trained NPC,
control and player. Independent SKEE readback compares seven HIMBO morphs on
the two actors with the numerical oracle and checks both actor weights.

The fixture directly supplies the Papyrus activity. Native movement sampling,
hit/block delivery, consumed-food events, Survival Mode and workbench craft
detection require their own evidence. Automatic smithing is outside the
implementation. This scenario also does not call the player-only
`SubmitActivity` wrapper or establish persistence through a save/load cycle.

## In-game scenario to qualify separately

The [SE ground movement and idle subject](../../docs/testing/player-dry-motion-checkpoints.md)
defines the short ordinary-input route, owned co-save, three waits and keyed
leg morph evidence for stock HIMBO.

The [BHUNP idle photo subject](../../docs/testing/player-bhunp-idle-photo-checkpoints.md)
binds two same-player originals to fourteen ordinary waits, a neutral co-save
and the native passive model.

The [four-body photo matrix](../../docs/testing/four-body-photo-checkpoints.md) binds front
and side captures for each of three shapes to the original calendar, player,
wardrobe and Living Physique observations.

No test order, profile installation or launch is performed by these sources.
For a new Skyrim Autotest scenario record exact DLL/PEX/config hashes,
runtime/SKSE/Address Library/RaceMenu/body/TRI and equipped-outfit identities.
Treat SE, AE and VR runtime acceptance independently.

1. Load a controlled humanoid player with a known preset and a separate test
   morph key. Record all six condition values and per-key morph values. Baseline
   Living Physique contributions must be zero; the separate key must survive.
2. Perform measured running, swimming, melee hits, bow hits, bow bashes and
   incoming blocks. Verify affected regions and daily caps. Repeat idle/menu,
   mounted, falling and cell-transition controls. Inspect native log/event
   delivery as well as numerical output; do not infer delivery from a unit test.
3. Sleep/wait across grace and multiple days. Confirm below-initial condition,
   bounded visual contributions and no locomotion credited for time skips.
4. Save/reload, return to menu/new-game, and load another save. Confirm state
   separation, quota persistence and rejection of old queued activity. Exercise
   a deliberately invalid record in a separate fixture and resave it; failure
   must remain durable rather than becoming a fresh character.
5. Switch valid profile/config, try an invalid profile, disable/re-enable. Confirm
   stale owned morph names clear, unrelated keys remain, and invalid settings
   retain the preceding catalogue. Equip several morph-enabled outfits and
   replace/reload 3D; observe at most the intended reconciliation cadence.
6. Manually inspect front/side/back and first-person views at negative/zero/
   positive condition for each selected body. Numerical correctness cannot
   establish anatomy, clipping, first-person visibility or satisfying pacing.
   Record skin/normal-map influence separately from geometric morphs.

No fake runtime pass should be substituted for the unexecuted steps above.
