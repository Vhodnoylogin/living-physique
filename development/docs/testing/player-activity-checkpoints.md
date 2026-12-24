# Player activity, reload and idle checkpoints

The case starts from an owned fresh HIMBO player with zero conditions, empty
daily quotas and zero standalone reserve. Pin the actual save pair, settings,
profiles, DLL, actor readback, RaceMenu provider, equipment and target base.
Use a quiet owned cell with an unenchanted melee weapon already equipped in the
right hand and sheathed. Keep the left hand empty. Select a stable target whose
health stays at 1000 before the single native input. The attempt needs a
stationary player and no other exercise or meals.

The generator accepts `--native`, `--resources`, `--fixture` and `--output`.
The fixture JSON has an exact observed `day` and `target`/ `weapon` objects
with `plugin`, hexadecimal `localId` and canonical observed `runtimeId`.
For source comparison, an older SE baseline used `Skyrim.esm:013475` (Alvor's
actor base, used only for a temporary reference) and `Skyrim.esm:01397E`
(IronDagger). That run is historical input evidence. Pin the effective records
in the current owned loadout. The comparator requires the raw target creation
and attack observations from the current attempt.

```text
python development/src/test/python/build_player_activity_steps.py --native <cli.exe> --resources <resources> --fixture <fixture.json> --output <directory>
```

- Use `melee.steps.json` with the ordinary gameplay, owned save/load and keyed
  storage mappings. Map `player.read` to the LP actor inspector with
  `kind=living_physique_actor` and actor `0x00000014`. The LP clock must remain
  at the observed baseline day through attack, save and reload. A short
  measured stationary interval at a stable day is valid. For a fixture that
  needs a frozen calendar, use the existing separately qualified mechanism.
  The plan publishes one real attack after the native weapon-drawn check. The
  provider proves one input and reduced health on the exact restrained target.
  The current receipt can explicitly report `matchedPlayerHitObserved: false`.
  Report that evidence limit. The LP assertion independently matches all six
  conditions and energy reserve to the stock normal-melee signature.
- Read `ArmsFore` under `LivingPhysique.Morphs` after a normal owned save and
  reload. Its predicted single-hit magnitude is below the ordinary 0.002
  write threshold, so the post-load forced application is the separate
  storage checkpoint. Preserve the normal save receipt, load transition and
  original pair. Use `compare_save_checkpoint.py` to independently compare
  the pre-save state, committed co-save and restored state.
- Follow the load with two qualified ordinary game waits of 24 hours each.
  Keep the same loaded actor and quiet cell with no active combat, locomotion
  or meals. Read the actual engine calendar before waiting and after each wait.
  Run `grace.steps.json` after the first wait and `idle.steps.json` after the
  second. After one day the five trained regions retain their conditions and
  reserve drops. After two days all six conditions are below zero and the
  owned `LegsThigh` contribution crosses the ordinary write threshold.
  The wait provider and its use in the same owned attempt need independent
  qualification. Direct writes to Skyrim's calendar are unsuitable evidence.

The idle comparison requires the engine's `daysPassed` to match each LP
checkpoint. On a fixture with a rebased LP session clock, capture an
independent offset-aware timeline before attempting this exact scenario.

Use `compare_player_activity_capture.py` with the same `--native`,
`--resources`, and `--fixture`, plus `--captures` and report file
`--output`. The capture file contains the raw payloads under `target`,
`attack`, `before`, `hit` and `restored`. For `restoredMorph`, retain the
complete successful platform tool row from the attempt's `steps.jsonl`:
`kind: "tool"`, `tool: "platform"`, its original `args` and its `result`.
The `args` must specify `operation: "world.read"`; its request contains quantity
`body-morph-storage`, the exact player actor reference/base, morph `ArmsFore`
and key `LivingPhysique.Morphs`. The provider result contains only the morph
value; its original request establishes which contribution was read. A
result-only payload cannot satisfy this checkpoint, even if its number matches.
Do not manufacture request metadata around a detached result.

Include `grace`, `idle`, `idleMorph` and `idleClock` together for the idle stage.
`idleMorph` retains the same complete tool-row format, with `LegsThigh` as
the requested morph and the same player/key. Both tool rows keep the actual
provider response unchanged; the comparator checks request identity before
comparing the returned value to the native prediction.
The clock object uses `beforeDaysPassed`, `afterFirstDaysPassed`,
`afterDaysPassed` and two actual native `waits` receipts. Retain the
remaining operator requests, attempt ID, game/provider pins and restoration
records outside the comparator input.

## Observe the running game calendar

Pass `--observed-clock` to the same generator to create the ordinary-clock
version. The fixture JSON needs only the exact `target` and `weapon` identities.
The nominal native outcomes from day 0 provide directional polling guards.
The comparator uses the actual captured days for both activity and restore.

Use `compare_observed_activity.py` with `--native`, `--inspector`, `--resources`,
`--fixture`, `--captures` and `--output`. Retain `target`, `attack`, `before`,
`hit`, `restored`, `afterRestoredMorph`, `restoredMorph` and `loadObservation`.
Use the whole tool row for `restoredMorph` and the lifecycle result for
`loadObservation`. Add a `scenes` object with `beforeAttack` and `afterAttack`
from the raw `scene` members of the two attack brackets. Add `save` with
`ess`, `skse` and the original `saveReceipt`. Resolve both save paths relative
to the capture file. Keep the actual process, composed profile, equipment,
quiet cell and ordinary action evidence from the same owned attempt.

The saved arms `lastActiveDay` identifies the LP admission day of the attack.
The untrained legs retain the fresh actor's start day. The comparator checks
these dates, all six conditions, daily loads and reserve against native replay
of one melee action. Its counterfactual measures the reserve cost beyond
passive loss. Retain the independent scene dates around the physical attack.
LP's sampled hit clock can precede the first raw scene date by a poll, so the
preceding committed LP checkpoint bounds the admission date on that side.
The replay requires the original unre-based LP calendar and the same process
through the owned save/load. Recorded pending work in the save must contain
only passive standalone advances. Live readbacks may already have queued work
and expose the committed snapshot at their recorded game day.

For the idle stage, retain `grace`, `idle`, `afterIdleMorph`, `idleMorph` and
`idleClock` together. The `idleClock` values `beforeDaysPassed`,
`afterFirstDaysPassed`, `beforeSecondDaysPassed`, `afterDaysPassed` and
`afterIdleMorphDaysPassed` come from the corresponding `state.read` steps
before and after each wait and after reading the applied morph. Include both
completed 24-hour wait receipts under `waits`. Perform these waits through an
independently qualified ordinary gameplay route. The actual game days can
cross the grace boundary between polling steps. The comparator checks the
complete native result at each recorded day and requires each region to be
below its starting condition after the second wait. The stored `LegsThigh`
value must be measurable at the configured write threshold.

## Run the hit and both waits in one owned attempt

For a composition qualified for an engine hit witness, an exact owned
save/load and the ordinary native wait, pass `--observed-clock` with
`--require-engine-hit --native-waits` to the generator. It emits
`melee-idle.steps.json` in addition to the observation fragments. The combined
subject performs one matched hit, saves and loads the owned checkpoint, and
performs two separate `wait_game_hours` actions of 24 hours. Each action has
its own frozen ID and a tolerance of 0.1 game hours. The executor samples the
game calendar around its ordinary engine wait. Leave the player quiet in the
same cell throughout the elapsed-idle part of the scenario.
The engine must allow ordinary waiting after the owned reload. If it refuses
because combat persists, retain the native refusal and qualify a quiet fixture
for the idle phase. A modified clock would exercise a different path.

After an actual attempt, retain the executed scenario, `state.json`,
`steps.jsonl`, the per-step outputs and the two files of `lp-after-melee`.
Collect the original tool rows into a comparison input with:

```powershell
python development/src/test/python/collect_melee_idle.py --run <run-directory> --ess <owned.ess> --skse <owned.skse> --output <capture.json>
```

Use that input for `compare_observed_activity.py` with
`--require-engine-hit --require-game-waits`. The comparison binds the native
pre/post-load events to both hashes of the saved checkpoint. It checks that
both full wait requests and receipts identify the newly loaded world, the
same process and endpoint, and distinct commands. The raw wait samples
must fit inside the independent scene observations. Their fractional game
day and wrapped game hour must agree. LP replays the recorded cached days
even when an accepted wait measures slightly less or more than 24 hours.
After the second wait the six regions must be below baseline and the stored
`LegsThigh` contribution must cross the ordinary write threshold.

The automated variant still requires separately observed native event and
clock provenance, effective profile, and restoration by the operator. Actual
TRI deformation and comparable in-game frames are separate acceptance checks.

A health-only attack receipt can correlate target damage and LP workload.
`--require-engine-hit` additionally requires the matched engine event with the
same player, weapon and fixture target. Preserve the original witness arm and
finish receipts with the attempt. This requires a separately qualified tool
composition that supports both the engine hit witness and LP readback. The
keyed checks measure SKEE storage. Visible deformations require in-game
captures of the applied body and outfit.

## Original 4b29 receipt chain

For the exact receipt-aware executor, retain the submitted 16-step melee or
26-step melee plus idle scenario with the initial saved fixture. Supply both
save pairs and the staged resources alongside the module pins.

```powershell
python development/src/test/python/collect_melee_idle.py --run <run-directory> `
  --scenario <submitted-scenario.json> --fixture <target-weapon-identities.json> `
  --initial-ess <initial.ess> --initial-skse <initial.skse> `
  --ess <owned.ess> --skse <owned.skse> --resources <staged-resources> `
  --devbench <DevBench.dll> --lp-dll <LivingPhysique.dll> `
  --lp-reader <LivingPhysiqueReadbackSE.dll> --executor-archive <checked-source.zip> `
  --output <new-capture.json>
```

The collector ties the original StepReceipts to both LP-reader admissions,
the matched engine hit's native arm, attack pulse and finish, and the saved
checkpoint's original file pair and same-process reload. It also verifies
the native 24-hour waits when present and matches each storage read to its
original RaceMenu Papyrus value and observer anchors.
Replay with `compare_observed_activity.py --require-engine-hit`. Add
`--require-game-waits` for the 26-step scenario. Keep the original attempt
directory with the generated capture. Visible body changes require their own
gameplay images.
