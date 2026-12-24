# Ordinary player swimming across all six regions

This is a proposed Skyrim SE subject for an exact Living Physique package.
Run it through Polygon after the fixture, independent readback and owned
save route are qualified. An offline replay checks the captured state.
Photos and the runtime qualification have separate evidence.

## Fixture and measurements

- Use a disposable save at a quiet swimming location with room to move and
  stay in one engine cell. Fix the player identity, selected body family,
  configuration, DLL, game/SKSE, RaceMenu and observing tools. Prepare the
  position before the measured interval. Observe a new LP player state with
  all six conditions and daily loads at zero. The complete co-save verifies
  those loads and the start of the regional grace periods. Avoid midnight
  during preparation, swimming, the settling period and both saves.
- Keep the mode and game clock ordinary. Use one controlled pass with the
  package's stock nutrition setting, `off`. Run a separate stationary-baseline
  and swim pass with a pinned `standalone` overlay to measure activity energy.
  Keep the reserve away from saturation. Equip no weapon during the swim
  and keep other exercise, food, combat and mounts out of the measured interval.
- Preserve before and after owned ESS/SKSE pairs. Retain the original save
  receipts and independent scene reads around them. Capture settled LP player
  readbacks with exact reference/base, same session/incarnation, raw clock,
  cached conditions and reserve, mode/source and raw and numerical queue
  counts. At each endpoint require a committed result with no pending actor
  receipts or exercise commands. Record any unresolved queued work before
  deciding whether the chosen pair establishes a pure interval.
- Record a continuous ordinary swim interval with independent evidence
  of both actual movement and the swimming state. Preserve the elapsed
  real-time bracket, unpaused state, matched player/cell identity and scene
  positions. Keep the full raw tool rows for any native samples. Preserve
  original video and its synchronized time bounds if the qualified route
  uses an operator-observed action. Document interruptions and how the
  independent observations bound the candidate time available for admission.

## What the existing tools can establish

The stock `inspect scene` result supplies player readiness, position, cell and
`daysPassed`. It needs an independent locomotion witness. A prospective typed
read is SKSE's `Actor.IsSwimming()` on player reference `0x00000014`.
`IsSprinting()`, `IsRunning()` and `IsOnMount()` are separate vanilla actor
reads. Verify actual callable metadata and preserve the raw responses in
the qualified route. Sparse `true` samples alone leave the intervening
movement and time uncertain.

The composed SE executor supports directional movement pulses bounded to
0.05–1 seconds and verifies horizontal displacement. A pulse receipt
establishes an input duration. LP units come from the runtime sampler.
For a sustained swim, qualify an operator action and independent readback
route together. After returning to a suitable quiet location, the executor's
`wait_game_hours` operation drives the ordinary wait transition and brackets
it with independent calendar reads. Movement to and from the water can
contribute activity. Retain that interval and account for its contribution.

At the shipped one-second player tick, each LP sample can credit up to
three real seconds, must have moved at least five game units, and rejects
movement faster than 1,200 units per second. Admission also requires the
same cell and epoch, valid locomotion and an unpaused, unmounted actor.
The game adapter excludes intervals with either endpoint airborne or in a kill
move; the next complete safe interval can train swimming. Water entry,
turns, menu transitions and capture lag can change credited seconds.
An observation at the beginning or end of a possible sample spans an
interval, so account for uncertainty in the bracket. Use zero as the lower
bound when the independent witness establishes no positive minimum.

## LP replay and next gates

Use `../../src/test/python/compare_swimming_capture.py` with the exact Workbench CLI and
co-save inspector from the pinned candidate, the configured resources and
the attempt's evidence. The current comparator takes the standalone pass.
Run it with `--captures`, `--native`, `--inspector`, `--resources`, `--profile`
and `--output`. Decode both saves with the production codec.

- `before` and `after` contain `ess`, `skse`, the original `saveReceipt`, and
  `player` with the raw LP inspect payload. The saved queue may contain a
  passive standalone prefix. Preserve the attempt's recorded ordering.
- `scenes` contains the raw `scene` payloads at `before`, `swimStart`,
  `swimEnd` and `after`. Keep the first and last co-saves within the overall
  comparison and the final simulated swim day within the swim bracket.
- `movement` contains `evidencePath`, `evidenceSha256`,
  `minimumEligibleSeconds` and `maximumEligibleSeconds`. The comparator pins
  the original evidence file. The qualified operator or independent witness
  establishes the actual interval. Paths are relative to the capture file.

Compare the start and end LP cache to the owned save states and the actual
scene clocks. Quantitative evidence starts with the unsaturated daily-load
deltas of all six regions. Their stock swim coefficients must imply one
consistent positive real duration within the independent upper and lower
bounds. Check the observed changes in conditions against the native replay.
In standalone mode, quantify the activity's energy separately from the
passive reserve loss over the observed change in game day. Retain all mode,
identity, lifecycle and independent action witnesses. This signature
supports attribution to swimming when the fixture excludes other activity
and the action itself is independently witnessed.

### Collecting the independent SE locomotion series

`../../src/test/python/collect_swim_movement.py` checks the recorded
`player-locomotion/1` artifacts from Autotest's `autotest.se-locomotion`
1.0.0 export. Its metadata basis is executor commit
`9e15b60e01e909488eff1122867eb7a7ca4910df`. Pin the exact producer archive,
observer DLL and manifest used by the attempt. The standalone observer's
read-only registration and dry walking, stationary floating and moving afloat
still require qualification. It does not install providers or issue input.

Place one standalone locomotion snapshot before the complete LP starting
cache/save sequence, the bounded workout series inside the action window,
and another standalone snapshot after the settled final cache/save sequence.
Use three separately named main-scenario steps; their literal names are free.
The series may contain stationary endpoints, but at least one adjacent pair
must independently report both swimming and moving, with at least five game
units of horizontal displacement and a spatial speed no greater than 1,200 units
per producer second. Every selected sample must show a loaded player, unpaused/nonblocking
UI and no freeze-time flag, with one process, owned world, native lifecycle
epoch, player handle, cell and worldspace throughout. Keep other actions and
configuration changes out of the comparison interval.

The collection manifest uses `schemaVersion:1`,
`producer:{revision:"<exact 40-character commit>"}`, and an explicit
`maximumProducerGapSeconds`. Each of these remaining fields is an original
file pin, `{path:"...",sha256:"<exact lowercase SHA-256>"}`:

- `runState`: the retained `state.json`, including the executed scenario,
  completed checks, extension plan and attempt records.
- `scenario` and `journal`: the original scenario file and `steps.jsonl`.
- `observerManifest`, `observerDll` and `producerArchive`: the exact selected
  locomotion manifest, DLL and executor archive.
- `settings`: the LP `settings.json` active throughout this interval.
- `outerBefore`, `workout` and `outerAfter`: the original successful
  `step-NNN.json` artifacts for the three observation steps.

Paths resolve from that manifest. The collector matches each step's original
arguments, completed check, intent and return; each native result must match
one original raw inspect request/reply with its unique request nonce. Workout
samples also need their original series acceptance markers. It retains the
selected original journal lines and step artifacts in the checked evidence,
and rechecks all file hashes before publication. Missing, partial, duplicated,
replayed, reordered or changed observations cannot produce a movement envelope.
The gap policy applies to actual producer times between workout samples and
must be 0.2–5 seconds, no greater than three configured LP ticks. Nominal
sampling cadence is not a duration measurement.

```text
python development/src/test/python/collect_swim_movement.py --manifest <collection.json> --evidence-output <checked-movement.json> --movement-output <movement.json>
```

Both output paths must be new. Assign the resulting four-field `movement.json`
object to the swimming capture's `movement` field. It pins the checked evidence
using an absolute path, so the existing `compare_swimming_capture.py` interface
is unchanged. Its lower bound is always zero. Its conservative upper bound is
the elapsed producer time between the two outer snapshots plus
`3 * settings.tickSeconds`, allowing for a first admitted sampler segment that
crossed the left edge. Host request clocks and producer clocks are kept
separate. No scheduled duration or continuous-swimming estimate is substituted.

The original run must independently establish that the chosen LP cache and
owned save endpoints lie inside those outer observations. This collector does
not select or validate the LP endpoint rows, saves, calendar or action delivery;
retain that linking evidence with the later swimming comparison. The provider
also has no mount, airborne or kill-move fields. Sparse positive observations
therefore establish no positive minimum eligible duration, uninterrupted swim,
visible result or game qualification. The actual admitted seconds still come
from the six uncapped saved LP loads and the native replay.

### Collecting the complete recorded swim attempt

`../../src/test/python/collect_swim_attempt.py` adds the LP endpoint and save/calendar
linking check to the movement collector. It accepts one pinned run's original
artifacts and produces a capture for the native swimming comparator.
It performs no input, fixture creation, deployment or game launch.

For the SE fenced executor at `17a30fbb8eec605722aefeb9c12588fc66ff89e7`,
set `workoutMode` to `fenced-hold` in the movement manifest. Add a `devbenchDll`
file pin and the `stepIndex` of the original platform `move-hold` to the
`workout` pin. Retain the direct step JSON and the two unchanged outer snapshots.
The workout must ask for `locomotion: "swimming"` in a fixture where the player
can first remain stationary and afloat, move during the hold and settle after
release. The dry QASmoke qualification route has a different locomotion mode.

The collector checks the original completed attempt, matching input edges for
one key and generation, the raw lease status before and after each native
swimming sample, the reported horizontal streak and the verified neutral
keyboard before the stationary samples. The earlier standalone sample-series
manifest remains supported. Both routes use the observed outer snapshots to
bound the opportunity. The requested hold duration gives no minimum admitted
LP time, and observed samples alone cannot establish uninterrupted swimming.

Its manifest has `schemaVersion:1` and a `movementManifest` file pin pointing
to the collection manifest above. The following eight fields each contain
`{path:"...",sha256:"...",stepIndex:<original main-scenario index>}`:
`sceneBefore`, `beforePlayer`, `beforeSave`, `sceneSwimStart`, `sceneSwimEnd`,
`afterSave`, `afterPlayer` and `sceneAfter`. Each pins the original successful
`step-NNN.json`. The four additional file pins `beforeEss`, `beforeSkse`,
`afterEss` and `afterSkse` identify the distinct owned save pairs. All paths
resolve from the attempt manifest. The run, scenario and complete journal are
the ones already pinned by `movementManifest`; no second run can supply an
endpoint.

All selected main-scenario steps need nonempty assertions and matching passed
checks. A save that was only `observe:true` cannot satisfy this stronger
collector. Declare assertions for `save.completed:true` and
`save.ownedByAttempt:true`. Both player steps use the same exact `inspect`
kind, either archived `living_physique_actor` or standalone
`living_physique_actor_v1`, with `actorFormId:"0x00000014"` and explicit
`readSurvivalGlobals:false`. The collector retains which reader was used.
Calendar steps use `platform state.read`; the original native
`inspect {kind:"scene"}` reply must match their returned scene. Saves use
`platform input.perform` with `action:"save_game"`, distinct `saveTag` values
and `scope:"owned-disposable-profile"`. Their original native save requests,
owned-save completion records, file headers, stems and hashes must agree.

The required order is outer-before, scene-before, before-player, before-save,
swim-start scene, workout series, swim-end scene, after-save, after-player,
scene-after and outer-after. Both scenario indices and the original phase/tool
journal must establish that order. The LP session/incarnation remains the same,
its cache advances, and the ordinary scene clocks stay on one calendar day in
the independently observed cell. Existing checkpoint, calendar and owned-pair
validators perform those checks. Numerical co-save decoding and replay remain
with `compare_swimming_capture.py`.

```text
python development/src/test/python/collect_swim_attempt.py --manifest <attempt.json> --evidence-output <checked-attempt.json> --capture-output <capture.json>
python development/src/test/python/compare_swimming_capture.py --captures <capture.json> --native <exact-cli.exe> --inspector <exact-inspector.exe> --resources <exact-resources> --profile himbo --output <numeric-report.json>
```

Both collector output paths must be new. Checked evidence embeds the original
step artifacts, selected raw tool rows, the entire journal interval inside the
outer phases, and the checked movement evidence. Binary ESS/SKSE files remain
separate pinned original inputs, referenced by absolute path in the capture.
The generated movement field pins that complete checked evidence. These are
recorded custody checks; an unqualified water fixture or action does not become
qualified, and a collected capture is not yet a passed numerical comparison.

### Four 30-second holds on the receipt-aware executor

For Autotest `4b29fadce26c6846a37d877cc6e32ebb9dd61567`, set `workoutMode` to
`fenced-series` and supply the ordered `workouts` array instead of `workout`.
Each entry pins the original platform result and `stepIndex`; keep `devbenchDll`,
the two outer observations and all prior run pins. Include every hold in the
attempt bracket. Release and obtain the two independent settled samples before
the next hold. Agent scheduling and stationarity gaps do not contribute to the
series opportunity. For each segment, the upper bound is its sampled native
baseline to last settled span plus three LP ticks. The lower observational
bound stays zero.

The attempt manifest also pins `lpDll` and `lpReaderDll`. Use the original
`state.json`, `steps.jsonl`, `step-NNN.json` files and
`scenario-step-steps-NNN-<id>.receipt.json` files in one run directory. The
collector checks step identity, accepted attempt number and response bytes, and
binds the movement replies, input edges and save calls to those receipts. It
checks the named LP reader and its admitted modules against the same original
world. The two saves must witness the unchanged cell and source process/world.
Only the listed original phases may intervene between outer observations.

Declare `minimumRequiredAdmittedSeconds` in the attempt manifest. The reviewed
stock HIMBO scenario uses 108 seconds for positive morphology coverage. The
comparator checks that floor against the six uncapped loads recovered from the
co-save. It is an acceptance requirement for the case. The telemetry still
reports an observational lower bound of zero.

`build_swim_series_steps.py --fixture <owned-fixture.json> --output <scenario.json>`
builds the four alternating 30-second holds with owned saves and LP readbacks.
The fixture descriptor supplies `cell` and a `fixture` object with `saveStem`,
`essSha256` and `skseSha256`. Use a checked stationary afloat save that gives the
player sufficient room in both directions. The final three RaceMenu storage
reads run after the attempt bracket and verify ordinary writes of `ArmsFore`,
`LegsThigh` and `TorsoBackSize`. The collector binds their original
`NiOverride.GetBodyMorph` calls and observer snapshots to the accepted request
attempts, and excludes other writes and reloads in this interval. The Workbench
compares each value to the native projection within the configured application
deadband.

### Short water-route probe

Use `swim_route_probe.py build --geometry <survey.json> --corridor-index 2
--fixture <owned-pair.json> --output <scenario.json>` with the retained
RiverwoodBridge geometry. The fixture input contains `saveStem`,
`essSha256` and `skseSha256`. Arrange an independent, authorized ordinary
approach to the center of the reviewed water strip with the intended view
and facing. Preserve the pre-hold ESS/SKSE. The probe starts only after an
owned fixture load and samples the player stationary and afloat.

The six steps sample the initial and final player, read actor yaw before
each leg and use two 2-second fenced holds, Forward and Back. The scenario
checks the settled endpoint before starting the other leg. Provide the
original movement manifest with its two accepted holds to
`swim_route_probe.py collect --movement <movement.json> --geometry <survey.json>
--fixture-ess <original.ess> --fixture-skse <original.skse> --output <report.json>`.
The collector binds the fixture, all six step receipts, the input mappings
and all original post-release samples.

Use the reported discrete held speeds, separate release drift, return
offset and axis-only clearance budgets to plan the next observation.
The survey of official records leaves actual collisions, water flow and
profile winners to the game run. Endpoint checks occur after a hold and
do not observe the boundary continuously. The probe measures geometry
and input. A later stock growth run needs its own zero-load starting
state and paired LP and RaceMenu observations.

### Eight 40-second holds for stronger growth

Pass `--extended` with a checked stationary afloat fixture. This builds
eight alternating 40-second holds and sets the scenario's admitted-time
floor to 300 seconds. Copy that exact floor to the attempt manifest. The
collector ties the value to the original executed scenario before the
native comparator checks the six saved loads. The three original RaceMenu
reads each require a value of at least 0.02 in the stock HIMBO profile.

Measure room for a complete 40-second hold in each direction, including
the stopping interval. Record the actual swim and frames before and after
with the same pose, camera and lighting. Keep the short series for the
four-day dry-idle case below. A dry-idle case after the extended series
needs a separately checked interval for a decline below baseline.

### Swimming with Bethesda Survival enabled

Pass `--nutrition survival` to the series builder and stage the same LP
resources with `nutrition.mode` set to `survival`. The runner reads the
original official hunger, threshold and maximum at both LP checkpoints. The
co-save inspector validates the held Survival samples and any passive
Survival commands saved before the workout. A real session needs an enabled
Bethesda provider and an authorized owned water fixture.

The native comparison replays the six-region workload, then bounds reserve
under zero and maximum deprivation. It reports whether the observed reserve
is lower than any passive-only result for the measured time. Official readings
at the endpoints leave potential gaps in provider availability. The report
therefore also records whether the result fits continuous active Survival.
At stock settings, 108 swim seconds cost about 0.00206 reserve. The possible
passive loss spans the same amount after 0.0288 game days, so a long capture
can be inconclusive even when exercise occurred. With `--positive-reserve`,
require both a positive unsaturated reserve throughout the comparison and
separation from the passive-only bounds. The extra morph projection holds
all six muscle conditions fixed while comparing the observed reserve to the
passive reserve range. This is a computed comparison of the fat contribution.

### Four quiet days from an owned dry trained save

Establish an ordinary exit to a dry same-character location where Skyrim
permits waiting. Keep witnesses of the exit and record a separate owned
post-exit ESS/SKSE pair. The active checkpoint is afloat. The idle subject
requires the dry pair and verifies that loading it reaches the declared cell
directly. Include the dry co-save's effective day from
`living-physique-cosave-inspect --player-replay` as `fixtureDay` alongside
`cell` and `fixture` in the idle descriptor. If the inspector reports queued
standalone advances, use the last such command's day.

`build_swim_idle_steps.py --fixture <dry-fixture.json> --output <scenario.json>`
builds four independent 24-hour native waits. The cache checks poll through
the day's minimum so a worker snapshot from before an elapsed wait cannot
satisfy the check. Exact calendars still come from the engine. Use
`collect_swim_idle.py --help` for the executor archive, original attempt,
dry pair, signed RaceMenu storage comparison and native replay inputs.
`--swim-skse` additionally compares the dry state to passive continuation
from the supplied earlier co-save. Keep the original swim attempt and the
ordinary exit witnesses with this comparison. Visual confirmation uses a
matched game image from each achieved state.

### Optional positive-reserve expenditure evidence

Add `--positive-reserve` to require positive reserve strictly below 1 in the
initial cache, committed before-save state, folded passive prefix, passive-only
counterfactual, after-save state and final cache. The measured reserve loss
beyond passive demand must agree with the reserve cost derived from the
native Workbench's reported expenditure.

Prepare that reserve through independently witnessed ordinary meals before the
measured swim, preserving their item/count and LP admission evidence. The current
fresh-session comparator requires zero admitted meals and no last meal at both
endpoints. Therefore preserve the preparation's owned save/load provenance when
using a new session after those meals; do not invent reserve with a setter or
interpret a reset session counter as proof of how the reserve was acquired.
The positive-reserve flag checks the loaded numerical state, not meal delivery.
No eating belongs inside the measured swimming interval.

`positiveReserveComparison` evaluates two portable states through the native
Workbench at the **same observed final six muscle conditions** and the same
day. Only reserve differs: measured after-save reserve versus the reserve after
passive loss alone. Its per-morph differences isolate the nutrition contribution
including any authored clamps. It lists differences at or above `morphEpsilon`,
without requiring one to cross that threshold. These are controlled numerical
projections, not actual RaceMenu reads or evidence of visible fat loss. Keep
independent keyed reads and comparable originals for those claims.

### Verify the keyed belly morph after exercise

Pass `--exercise-fat` to build the HIMBO variant with eight 40-second holds
and a minimum of 300 admitted seconds. Prepare an owned floating save with
positive, unsaturated reserve from witnessed ordinary food. Keep the food and
the travel-to-water evidence with the fixture. Check the actual route with a
short hold before selecting a corridor for the full 40-second holds.

The subject reads `TorsoBellyChub` through the LP-owned RaceMenu key between
the first cache and save, and between the final save and cache. The collector
binds both original reads to one native player incarnation and weight, then
binds the three ordinary muscle writes to the same player. Add
`swimResources` to the attempt manifest. Its keys are `settings.json` and
`profiles/3ba.json`, `profiles/bhunp.json`, `profiles/cbbe.json` and
`profiles/himbo.json`. Each value pins the staged file with `path` and
`sha256`. Pass that exact resource directory to the native comparator.

The report separately records exercise reserve cost and the observed keyed
change. The keyed claim needs the post-swim value, with the normal write
deadband added, to be below the lowest passive-only projection at the final
clock. In Survival, a broad hunger history can leave that claim inconclusive
even when the owned reserve and keyed value fell. Keep the outcome as reported.
The separate game image comparison covers the visible model.

Admitted duration must remain below every regional daily quota. With the stock
swim coefficients and fresh loads, the strict upper bound is approximately
357.143 seconds; an interrupted real swim may admit fewer seconds than its
input duration. The positive-reserve case must also end above zero after both
ordinary elapsed-game-time demand and exercise expenditure. A 120-second swim
is a planning reference, not a required duration or a promise that every morph
will exceed the write threshold. The observed interval, saved loads and native
projection determine whether that particular capture is usable.

On the exact native `37c1113` stock reference, 30 admitted seconds from
neutral give about `[0.010029, 0.008603, 0.007174, 0.005743, 0.010029,
0.008603]` in arms, shoulders, chest, core, back and legs. At that point the
projection is below the normal 0.002 application threshold. A reference
of 120 admitted seconds moves multiple morphs above the threshold in each
profile. These are replay inputs and provide planning magnitudes only.

An independently witnessed live swim can establish a small numerical increase
across all six regions. A separate qualified checkpoint checks each projected
morph above the apply threshold through the independent
`LivingPhysique.Morphs` key. The ordinary melee comparison in
[player-activity-checkpoints.md](player-activity-checkpoints.md) adds a
matched hit and quiet idle control without claiming leg growth from a hit.
For decline from a fresh baseline, compare recorded ordinary 24-hour waits
across the grace period. Use the actual elapsed calendar and the saved
`lastActiveDay` of each region to determine when each should fall below zero.
Qualify the ordinary wait route and retain its unique action receipts.

For a photo labelled as an ordinary gameplay outcome, retain the achieved
LP state, same applied key readback, exact body/outfit and matched pose,
camera and light. For a same-player neutral, trained and rested sequence,
use [the photo-series comparison](../../src/test/python/compare_player_photo_series.py)
with the original PNGs, portable metadata and separate LP and RaceMenu
brackets. Keep the gameplay evidence and verified deployment with the run.
The 21-day Morphbench pacing reference uses eleven
scheduled sessions of 300 swim seconds, 30 melee hits, 12 power hits and
120 run seconds. The stock gallery's idle branch advances 21 days from
neutral. To depict loss of earned form, start the 21-day idle interval
from the trained state and render its result with the same camera, pose
and lighting. Keep the short live swim caption tied to the observed
delivery and the captured outcome.
