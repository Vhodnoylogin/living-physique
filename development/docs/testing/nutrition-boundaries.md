# Nutrition boundary scenarios for Polygon

Status: authored subject specification, not an installed/released test order.
Use current schema-2 `polygon-actions/1` orders after actual installation and
fixture pins are verified. Polygon owns its platform/qualification; do not copy
the old schema-1 Papyrus provider selectors into new subject orders.

## Common preparation and evidence

Use test-role Skyrim SE, the verified active source profile, a safely observed
player and an independent untrained control actor with `HasStateFor == true`
under the declared actor-scope overlay. Pin the actual installed DLL,
compiled API, configuration, profiles, RaceMenu/gameplay dependencies and initial
save pair. Freeze the calendar in the owned fixture after retaining its original
value. The fixture controls this for measurement; LP never writes Survival globals.
Keep all six muscle conditions and reserve away from saturation; record them,
the absolute day, configured nutrition source/mode and all relevant item counts.

Read conditions and reserve through the LP cached actor readback described below,
and read applied morph values through the owned `LivingPhysique.Morphs` SKEE key.
These are distinct numerical/application checkpoints. A menu may prevent morph
application while its actual food receipt still reaches the worker. Wait at most
15 seconds for each asynchronous state checkpoint; retain intermediate reads.
Do not retry a successful action submission or repeat consumption after a timeout.

The semantic platform needs quantities for LP cached state (actor reference,
six indexed conditions, reserve, source, ready), item counts/classification,
calendar day, actual open/paused menu, and the four read-only official Survival
globals listed in `development/docs/nutrition.md`. It also needs actual Inventory
navigation/consumption and normal close/save/load. A missing or unqualified
quantity is unavailable, never a fabricated pass or an API/menu substitution.

### Candidate readback and replay

The LP test provider in `development/src/test/devbench` calls the versioned
`LP_CopyActorReadbackV1` symbol from the already-loaded subject DLL. It copies
one actor's committed scalar condition and reserve values in one read. The copy
does not query the engine or execute Papyrus. It is available to a DevBench UI
task even if Papyrus/game tasks stall during Inventory. The UI task independently
records actual world pause and whether Inventory is open. An unavailable/busy
copy must be polled within the case deadline and never interpreted as zeros.

For the player, `lastAdmittedMeal` contains the most recent successfully
enqueued food's base FormID, effective command day and frozen sample. The
`admittedMeals` counter is session-local. It resets on load and counts numerical
admission, including a hungry Survival meal that adds no reserve. Require the
same session/incarnation, an increment of one for food and zero for the nonfood
control, and zero raw receipts and pending numerical commands before comparing
state. Do not attribute reserve changes from the latest nutritional source,
current Bethesda globals, or a changed worker revision alone. Raw official
globals are sampled by the provider in the UI task for context, independently of
the sample frozen by the earlier food preparation.

`development/src/test/python/compare_live_meal.py` reproduces the effect with the verified
native Workbench CLI from exact before/after readbacks at the same frozen day.
Invoke it with the pinned `--native` and `--resources` directory, `--before`,
`--after`, `--profile`, `--item`, `--kind food|nonfood`, and `--output`. In the
Survival food case explicitly select `--survival-band hungry|well-fed`.
The comparator records the actual native request and expected outputs. It does
not assert the input action, exact inventory count or final SKEE readback. Those
have separate mechanical checks. Compilation and offline replay do not qualify
these operations in Polygon. See [DevBench reader](../../src/test/devbench/README.md).

## A. Actual player Inventory food, standalone

1. Select standalone nutrition; wait for applied mode and a fresh safe witness.
   Record a neutral baseline with the frozen day and a stationary player.
2. Add exactly one verified apple (`Skyrim.esm:0x064B2E`, food). Open the actual
   Inventory menu, select it and consume once through the menu input. Confirm
   the menu is still open and the world is paused; retain the before/after item
   counts and native receipt/state observations. An `Actor.EquipItem` call is a
   different scenario and cannot satisfy this checkpoint.
3. While still in the menu, require count minus one and reserve increase
   `foodPortion / basalPerDay / reserveDays` (defaults `1/42`, tolerance `1e-6`).
   All six conditions, simulation day and the control actor stay unchanged.
4. Close the menu normally and read the owned key independently. The normal
   apply threshold can retain a previous small contribution while the numerical
   state is current. Only require an exact match to the native prediction after
   a forced model refresh such as the owned reload below. No extra reserve credit
   may appear over another 15-second idle observation.
5. Repeat with one independently verified nonfood healing potion
   (`Skyrim.esm:0x03EADD` in earlier retained evidence); count decreases but reserve
   and conditions do not change. Verify its current classification in this run.
   A nonconsumed equipment/unequip control must also give no meal credit.
6. Save/load the resulting ordinary state and require identical cached nutrition
   and conditions after recovery. This is not a pending-inbox persistence test.

First factual subject checkpoint: the public LP ready/state response in step 1;
menu/fixture startup remains preparation. Required subject checks are food credit,
potion/equipment rejection, no muscle/movement credit, single consumption and
state persistence. Menu state/item identity are separately declared fixture checks.

The [paused apple step fragment](../../src/test/fixtures/live-acceptance/paused-standalone-apple.steps.json)
begins with a prepared, paused, stationary player who has one selected apple
and zero admitted meals in this session. The four checkpoints cover the active
menu phase. Use the first LP read as its factual subject checkpoint and pass the
two LP payloads to `compare_live_meal.py`. Attach verified preparation, applied
morph, delayed control and save/load phases before claiming the full scenario.
This fragment has no fixture pin, install identity, provider mapping or launch
authority and should never be submitted as a standalone order.

### Standalone A/B persistence case

`development/src/test/python/build_checkpoint_steps.py` joins the paused apple fragment to
the bounded normal Inventory open/close steps and two owned save/load branches.
Pass `--native`, `--resources` containing the pinned HIMBO standalone settings
and profiles, `--day` from the frozen fixture, and `--output` for the step list.
The test precondition is the neutral player (base `0x00000007`) with one apple
and an actual Inventory selection of that apple when the menu opens. Verify
the effective UI file and ordinary activation key in Polygon. The stock input
evidence does not qualify SkyUI 6.11 SE. If a navigation phase is needed, pin
and add qualified steps that observe the exact selected item before activation.
For an owned disposable fixture, `--prepare-apple` verifies the apple's form
and sets the player's count to one through the existing inventory quantity
operation. A separate closed-menu read checks player ownership and count before
saving A. The qualification must cover this preparation operation. The later
Inventory action still consumes the apple through ordinary input.

The inspected SkyUI 6.1.1 SE stock Inventory constants assign flag `32` to Food
and `16` to Scrolls. Use `--skyui-category-flag 32` with that surface when the
same category is observed in the effective game menu. The compiled fragment
does not establish which UI resource actually wins in the profile.

Save A with one apple and zero reserve. Consume the apple through Inventory
and save B with no apple and exactly the native standalone reserve increase.
Load A, then B in the same process. Independently verify the ESS/SKSE pair
receipts, the two ordered load events, the new LP actor cache and exact apple
counts. Read `TorsoBellyChub` under `LivingPhysique.Morphs` after each reload.
The forced reapply makes this observable even when one apple was below the
ordinary epsilon. Neutral A should have zero stored contribution while fed B
matches the nonzero native value. This is keyed storage, separate from rendered
geometry and the visual acceptance scenarios.

For each restore, pass the `--before` and `--after` LP payloads, actual `--ess`
and `--skse` files, `--save-receipt`, `--load-observation`, built `--inspector`
and `--output` to `development/src/test/python/compare_save_checkpoint.py`. The tool verifies
both file hashes and checks the saved LP data through the same C++ codecs used
by the DLL. The cached state before save, actor state decoded from the co-save
and fresh cache after load must agree. A/B should retain distinct reserves and
apple counts. This case has no outstanding work at the checkpoint. Do not claim
pending-receipt replay from it.

### Collect original Inventory and A/B evidence

For the 32-step standalone subject on a receipt-aware executor,
retain the original submitted scenario JSON, the completed attempt directory and
both original ESS/SKSE pairs. Run the LP collector offline:

```text
python development/src/test/python/collect_inventory_attempt.py --run <attempt-directory>
  --scenario <submitted-scenario.json> --baseline-ess <baseline.ess>
  --baseline-skse <baseline.skse> --fed-ess <fed.ess> --fed-skse <fed.skse>
  --output <new-report.json>
```

Each collected observation includes its original response path, receipt path
and one-based `steps.jsonl` line. The collector checks that the response is the
accepted reply for that request attempt, that the paused apple count changes
from one to zero after one acknowledged native UI tap, and that LP commits the
meal while Inventory is still paused. Both save pairs must match the original
owned receipts and their ordered same-process reloads. A failed, interrupted
or repeated step remains an incomplete attempt. Preserve its files for
diagnosis. For executors without scenario receipts, use the manual comparison
inputs above.

Add `--inspector <living-physique-cosave-inspect.exe>` together with
`--native <living-physique-workbench-cli.exe>` and `--resources <staged-lp-config>`
to collect the numerical A/B result in the same report. Use the staged
settings and profiles for that attempt. Their file hashes must match the
recorded staging entries. Both original co-saves must decode with the same
recorded SKSE and game versions. The native replay starts from the baseline
co-save, applies one apple at the committed meal day, and advances to the
fed checkpoint. Each restored cache and its keyed RaceMenu storage reading
are then checked against their respective co-save. The report keeps the
restored apple counts and the expected reserve without food at the same time.

For reviewed attempts with `inventory_movie`
configured, also pass `--executor-archive <reviewed-portable.zip>`. The collector checks the
retained executor files against the exact archive that produced the run.
It matches the initial closed Inventory admission across state, result and
journal, then binds each open, select, consume and close observation to its
original native UI read and the intervening input. The evidence identifies
the engine-resolved SWF and observed logical Scaleform URL. A native read
that shows a closed menu or unpaused game inside this interval invalidates
the report.

The journal-enabled paths recheck scenario assertions and all Inventory samples
in each action. Its reviewed verifier also requires the exact keyboard
request, the action checkpoint, and neutral input readbacks before and after
the tap. The collector rejects a reused native input identity or an extra
mutating input between actions. It checks the sampled interval against the
original menu transition stream when both world guards and a reconciled
cursor are available. An unavailable stream is recorded in the report with
its reason. Input completion, item count, and LP meal commit are separate
observations.

For an archived journal-enabled run, add
`--runtime-config <original-deployment.json>` and `--source-profile <MO2-profile>`
to check recorded runtime evidence. Use the original approved configuration
and the original profile name. Keep the raw `steps.jsonl`, final `state.json`
and `result.json`, and the complete `evidence` directory in the archive.
The collector checks the native New Game, MO2 profile and QASmoke arrival,
the three LP readback admissions, both save and load contexts, and the final
owned exit, evidence manifest and restoration. The final LP log supplies
ordered readiness markers. The original registrations supply world IDs.

For `dd1d482`, `c56b28a`, `b551465` and `07dc1c9`, retain the original `test-profile/saves` directory. The
Standalone collector checks both ordered loads with the portable's
`verify-load`. The Survival collector checks the `survival-after` load.
Each generic verdict must match the original scenario and journal, the LP
step receipt, and the exact ESS and SKSE bytes used for native replay.

For `c56b28a`, `b551465` and `07dc1c9`, the Standalone collector also requires `--runtime-config`
and `--source-profile`. Keep the original inspection journal records. The
collectors check the DevBench port, the admitting world, and the loaded
DevBench, Living Physique and LP readback DLLs before and after each direct
LP response. The selected post-load responses must also pass `verify-load`
with their declared readback step indices.

The collector without the replay and runtime arguments reports receipt
custody and sampled pause. The replay adds decoded state, cache comparison
and keyed SKEE values. Runtime evidence binds the profile and known loaded
DLL images in the archive. Effective asset and settings winners in the MO2
virtual filesystem, continuous pause and visible geometry still require
independent observations.

The optional `--potion-category-flag` on `build_checkpoint_steps.py` extends
the observed-clock SkyUI case after the fed reload. Use the flag verified for
the actual Inventory movie. In the audited SkyUI movie the potion category is
`8` and Food is `32`. The control adds one `Skyrim.esm:03EADD` potion, confirms
its nonfood classification, consumes it with one ordinary paused UI input,
and independently checks item count zero after closing Inventory. The collector
ties these samples to the fed world and player session. It checks unchanged
reserve and muscle in pause, zero meal admissions, and no reserve gain at the
settled closed-menu sample. The report covers only this observation interval.

### Standalone A/B with the observed calendar

Use `build_checkpoint_steps.py --observed-clock --prepare-apple` with the
same `--native`, `--resources`, `--output` and qualified menu selection.
The observed-clock case starts with a new male HIMBO player and an unre-based
calendar. Keep the player at rest with no other meals or training. The plan
records unpaused scenes before opening and after closing Inventory. The scene
provider uses the game-task queue, so the two in-menu physiology measurements
still use the paused LP readback and native Inventory UI witness.

Call `compare_live_meal.py --kind food --observed-clock` with the same two
paused player payloads, `--consume` for the ordinary input result and
`--scene-before` and `--scene-after` for the raw `scene` objects from their
unpaused steps. The native replay accounts for the interval from the first
committed LP day to the food receipt day. The meal day must land between the
independently observed game days. Endpoint position checks supplement the
record of continuous stationary behavior. The report gives elapsed reserve
consumption and the native result for the same interval without a meal.

Verify both owned restores with `compare_save_checkpoint.py`. Keep the usual
before/save pair/load/after inputs and also supply `--native`, `--resources`,
`--applied-morph` with the complete successful keyed `world.read` tool row,
and `--after-morph` with the following LP payload. The inspector reads the
exact portable state and can fold a saved queue of standalone advances. Other
pending work requires separate evidence. The comparator checks the restored
conditions and reserve after the actual elapsed time, and the keyed morph
against the interval allowed by those observations. Require the fed save to
retain a distinguishable positive contribution. Keep both `1 → 0` Inventory
counts, distinct owned file pairs and the actual load transitions with the
report. The observed-clock path changes neither game time nor Survival values.

## B. Bethesda Survival read-only sampling

Use two naturally prepared player fixtures with Survival enabled through its
actual game interface: one clearly above stage 1 and one below it. Pin each save
pair. Never manufacture positive timing evidence by setting the hunger globals.
Read and retain their raw finite values, normalized values and source availability.
The official activation condition is completed `MQ101`, or enabled combat
controls while the player is outdoors. A fresh indoor QASmoke start with the
quest incomplete cannot establish this fixture. Use a qualified disposable
post-`MQ101` save, or first activate Survival outdoors through its own UI and
return through an independently qualified route. Verify current values in game.
The `hungry` role below denotes LP's surplus gate at the first threshold.

To capture both branches from an enabled well-fed donor, generate the
acquisition scenario with
`python -B development/src/test/python/build_survival_fixture_acquisition.py --donor <descriptor> --output <scenario.json>`.
The descriptor contains the same exact `cell` and `fixture` pair, the
observed `survivalCalibration` with `maximum` and `stage1`, and the
ordinary native `waitHours`. Choose a comfortably fed source and a duration
that can cross the threshold without losing the neutral LP starting
condition. On stock Bethesda data the threshold is 80 out of 1000. An
ordinary wait of four game hours is a starting probe. Admit the two roles
using the original readings.

The acquisition saves the fed and hungry pairs in the first world and reloads
both in order in the same process. Retain the original archived
`test-profile/saves` directory and the declared starting donor pair. Run
`collect_survival_fixture_acquisition.py` with a reviewed portable such as
`995a080` or `07dc1c9`, original inputs and observed SkyUI category. It checks the startup,
original wait, both guarded reload readbacks and the native co-save records.
Successful collection emits two exact descriptors and their ready-to-check
meal scenarios. This route starts with a Survival-enabled source and requires
the normal Bethesda UI for the initial activation.

For each fixture, capture mode/source/conditions/reserve/day and all four globals,
consume one verified food through Inventory, and retain a bounded timeline of
Bethesda hunger relief and LP observations. Above-threshold ordinary relief must
not be claimed as an LP surplus meal; below-threshold surplus is tested only when
the first eligible LP preparation sample is known to be below the boundary.
Ambiguous crossings are timing observations, not surplus-gate acceptance.
LP reads those globals while Bethesda continues to own hunger processing.

Generate the bounded meal fragment with
`python development/src/test/python/build_survival_meal_steps.py --output <steps.json>`.
For the pinned PC SkyUI surface, pass `--skyui-category-flag <observed-flag>`
from the effective menu. Autotest reads the category, filtered row order and
actual selected FormID before using Enter once. The stock variant expects the
exact item to be selected when Inventory opens. The mapping for `player.read`
must enable `readSurvivalGlobals` on the LP DevBench inspector. Each fixture
starts with one apple and zero admitted meals in the current LP session.
`--prepare-apple` can supply the one item in the owned fixture. The initial
Survival band must still come from ordinary gameplay and be observed separately.

For original Autotest receipts, generate the fixture-specific scenario using
`build_survival_meal_steps.py --fixture <descriptor.json> --role <hungry|well-fed>`
with `--skyui-category-flag <observed-flag> --output <scenario.json>`. The
descriptor names the observed cell and exact `fixture` save stem and pair
hashes. This 27-step scenario checks the active Bethesda globals before adding
the apple, retains the original four Inventory actions and both save pairs,
and reads the player and inventory after reloading the after-meal pair.

Use `collect_survival_meal_attempt.py` with the six original save paths,
the exact scenario and attempt directory, the original deployment
configuration, the reviewed executor archive, and the staged LP resources
and tools. The collector binds the provider and command journal to both
worlds and rejects unlisted commands that could change hunger or physiology.
The report distinguishes the observed starting and admitted bands, reserve
credit from the apple, and whether the restored reserve excludes a fresh
state. Extra committed work can leave exact save replay unverified while
the bounded comparison remains available. Keep the original run for diagnosis.

Use `development/src/test/python/compare_survival_capture.py` with `--before`, `--after`,
`--consume`, `--after-close`, `--role` (`hungry` or `well-fed`), `--item`
(`0x00064B2E` for this fragment), `--profile`, `--native`, `--resources`
and `--output`. The report retains the raw official values before eating,
the normalized sample frozen at LP admission, and the official values after
eating with Inventory open and after closing it. A crossing before admission
reports `coversDeclaredBand: false` even when the native reserve replay matches.
The independently obtained gameplay receipt and save pair are required for
live acceptance. Synthetic observations exercise the comparator and the native
replay only.

### Inventory with the ordinary calendar

Generate the fragment with `--observed-clock`. Keep the unpaused `state.read`
results before opening and after closing Inventory. Extract each result's
`scene` for `--scene-before` and `--scene-after`. Pass `--observed-clock`
and the unpaused `--after-close` LP payload to the comparator. This route
assumes an unre-based LP calendar and the same actor, process, world and loaded
settings throughout. Use the ordinary input and count receipts and witness
continuous stationary behavior with Inventory open and paused across the meal.
Position at two endpoints alone cannot establish the intervening actions.

The bounded comparison uses native calculations for the largest and smallest
passive reserve loss possible up to the recorded meal day. It checks the ranges
with and without surplus credit. `gateDistinguished` requires that only one band
can explain the actual reserve within tolerance. At saturation or with enough
unobserved time, both can fit. `frozenVsLatestDistinguishable` requires the raw
post-meal globals to fall on the other side of the threshold and the reserve to
exclude that band's range. Ordinary passive work after closing Inventory does
not enter the meal comparison.

For byte-for-byte replay, generate the same fragment with `--exact-saves`.
Keep `survival-before` and `survival-after` from the same owned attempt. Supply
`--save-captures` and `--inspector`. The capture file has `before` and `after`
entries, each with `ess`, `skse` and the original `saveReceipt` object. Relative
paths start at the capture file. Use the exact installed package's native
Workbench and co-save inspector, settings and profiles.

The exact comparison replays any saved passive Survival prefix in the first
co-save to establish the paused starting state. It advances to the recorded meal
day using that state's held hunger, then applies `feed` on the same day using
the actual admitted sample. The second co-save must isolate the meal by its
committed sequence and match the full portable state. A single additional commit
strictly after the meal day is accepted only if the full state also matches the
quiet passive advance. Later commands still pending in the second co-save must
be an inspectable passive Survival prefix. An intervening or unidentified
commit leaves exact replay unverified. A bounded comparison can still be run
without the optional save inputs. Neither calculation establishes applied SKEE
morphs or substitutes for a separate reload check.

### Reload the after-meal Survival save

Add `--verify-reload` to the generator with `--observed-clock --exact-saves`.
The continuation loads `survival-after` once in the same owned process and
observes the loaded world, the committed player and the exact apple count.
Keep LP in Survival mode from the start. A configuration change invalidates
input origins until the next unpaused collection.

In addition to the earlier inputs, pass `--reload-capture` to
`compare_survival_capture.py`. The JSON contains:

- `transition` from the executor's `ownedLoadTransition` or the complete
  transition in its `owned-load-completed` log event. Keep the actual hashes
  under `loadIntent.files` and the original native lifecycle events.
- `lifecycle` with the full result of `survival-after-loaded-lifecycle`,
  including its `lifecycle` member.
- `scenes` with `preLoad`, `restoredBefore` and `restoredAfter` from the three
  independent `state.read` scene payloads around the reload.
- `player` and `inventory` from `survival-after-lp-restored` and
  `survival-after-apple-count-restored`, including the original `menu` member.

The comparison binds the reload to both hashes of the verified after-meal
save, checks the new player session and zero admitted meals, and replays any
saved passive prefix. The native kernel predicts the six muscle conditions
and bounds reserve loss over the ordinary post-load calendar. When both the
saved and fresh reserve ranges explain the observed reserve,
`reserveDiscriminatesFreshState` is false. Use a measurable well-fed fixture
to verify restoration of a nonzero surplus. Keep the independent run and
stationary-action evidence. SKEE and appearance are verified separately.

After closing menus, advance a bounded ordinary game-time interval and compare
reserve depletion with the held observed hunger sample through the actual native
calculation. A sleep/travel gap does not prove reconstructed hunger history.
Exercise expenditure and muscle conditions remain independently checked.

### Passive advance with paired co-saves

For this phase, let the calendar advance normally. Capture two owned save pairs
in the same game session, without loading between them. At each endpoint retain
the `readSurvivalGlobals` player payload and an independent scene observation with
`daysPassed`, `position`, `cell.formId` and `playerLoaded`. Keep Inventory closed
and record the actual pause status. Record the ordinary elapsed-time action and
continuous stationary behavior independently. Endpoint position alone cannot
rule out intervening movement. Keep the actor above the reserve floor so the
case can discriminate different hunger samples.
Keep the runner's attempt, process, world-generation and installed-loadout
evidence with the capture. LP's session and incarnation counters are local to
the running game process. A matching pair of counters and owned save hashes
does not establish common process identity or the installed configuration.

Pass these captures to `development/src/test/python/compare_passive_survival.py` with
`--captures`, `--inspector`, `--native`, `--resources`, `--profile` and `--output`.
The capture file has `before` and `after` entries, each with `ess`, `skse`,
`saveReceipt`, `player` and `scene`. Receipt hashes must match both files. Relative
save paths are resolved from the capture file. Pin the Workbench and resources
to the installed candidate. The co-save inspector's `--player-replay` option
returns the full encoded player state and the stored hunger sample.

- For `exact-saved-advance-prefix`, save A must contain pending Survival advance
  commands only. Compare its independent calendar to the last recorded command
  day, since the saved numerical state still lags that day. Save B must contain
  exactly that many additional committed commands and no pending player work.
  The inspector uses the native deferred worker to replay the saved commands
  and the comparator checks every byte of the resulting state. Replay duration
  measures the time covered by the commands. Retain a pre-queue observation or
  ordinary elapsed-time action receipt to witness the full interval in game.
- For `consistent-with-one-passive-advance`, both saves must be settled and
  exactly one command must have committed between them. Its kind is absent from
  the co-save, so the result shows numerical consistency with a passive advance.
  Compare against the earlier stored sample and retain the counterfactual using
  the outgoing sample. If both predictions give the same reserve within `1e-6`,
  this interval does not distinguish which sample was used. A larger unknown
  sequence needs stronger evidence.

Normal polling can enqueue multiple advances and may commit work while menus
are paused. Keep only captures whose queue and independent observations agree.
The report gives projection values computed from the outgoing sample. Actual
SKEE application and visual changes require separate game observations. Synthetic
co-saves exercise these tools and historical disabled Survival co-saves exercise
format compatibility.

## Food accumulation, depletion and persistence in one owned attempt

Generate the stock HIMBO food-reserve scenario separately for standalone
and Survival. Use the Inventory route once it is qualified on the effective
SkyUI profile. Supply the independently observed
Food category flag. The fixture descriptor contains `cell`, its exact
`fixture` object with `saveStem`, `essSha256`, and `skseSha256`, and
optionally the original observed `fixtureDay`. Choose a dry quiet saved
location where Skyrim permits waiting. For Survival, prepare the player
below the official first hunger threshold through ordinary play. Keep
the mode fixed through both reloads.

```powershell
python development/src/test/python/build_food_reserve_series.py --fixture <fixture.json> `
  --nutrition standalone --skyui-category-flag <observed-flag> `
  --output <scenario.json>
```

The scenario supplies eight apples in the disposable fixture and consumes
them individually through the open Inventory. Each input must change the
exact count by one and each paused LP checkpoint must report one additional
committed meal. After closing Inventory, the fed checkpoint requires an
ordinary `TorsoBellyChub` write. Seven independent 24-hour waits bracket
the later reserve and lean observations. The phase passes only on observed
depletion below baseline, removal of the fat contribution within the
normal deadband and an applied `Lean` contribution. Survival hunger governs
whether ordinary waiting reaches this endpoint. The scenario also saves
and reloads both milestones and checks their state bands and ordinary
owned storage reads in the restored world.

```powershell
python development/src/test/python/collect_food_reserve_attempt.py --run <run-directory> `
  --scenario <submitted-scenario.json> --resources <installed-mode-resources> `
  --initial-ess <fixture.ess> --initial-skse <fixture.skse> `
  --fed-ess <fed.ess> --fed-skse <fed.skse> --lean-ess <lean.ess> --lean-skse <lean.skse> `
  --devbench <DevBench.dll> --lp-dll <LivingPhysique.dll> `
  --lp-reader <LivingPhysiqueReadbackSE.dll> --executor-archive <checked-source.zip> `
  --output <capture.json>
python development/src/test/python/compare_food_reserve_series.py --capture <capture.json> `
  --resources <installed-mode-resources> --native <workbench.exe> `
  --inspector <living-physique-cosave-inspect.exe> --output <report.json>
```

The collector binds the original 4b29 step receipts, paused input,
native calendar, three reader admissions, owned file pairs and RaceMenu
calls. For each apple it retains the exact native UI reads surrounding the
tap and rejects an intervening Inventory sample that contradicts the
observed pause or the expected item count. The numerical comparison
verifies the observed clock for standalone.
In Survival it checks each frozen fed sample and retains reserve bounds
for the unobserved hunger history during waits. With the inspector, it decodes
both original co-saves and replays the saved player to the first restored
checkpoint, comparing reserve, muscle conditions and keyed RaceMenu storage.
The report records whether co-save replay passed. Use the inspector from the
same native build as the workbench. Capture in-game geometry and animation
separately.

## C. Admission pressure and form provenance

Offline production inbox/core tests cover first hungry/fed/unavailable/disabled/
unknown snapshots, refused admission, changed provider, LPIN-3 save/load, exactly
one meal and invalidated origins. A game pressure case needs a factual witness
that this exact raw receipt is prepared but still pending; a slow visible morph
or generic queue warning is insufficient. Do not force unsafe unbounded traffic.

Unknown first actor events remain rejected until safe collection. Race-change
notifications permanently invalidate pending origins; a frozen food sample never
restores eligibility. Test actual notified human/wolf/human boundaries separately
from hidden unnotified changes and ordinary post-admission save/load.

All orders retain finite actions/deadlines, exact origin, factual test start,
required subject/fixture/tooling checks and independent restoration/collection.
No game launch or live installation follows merely from authoring this document.
