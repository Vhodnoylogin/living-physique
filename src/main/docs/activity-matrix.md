# Activity, regional condition and body-morph matrices

Living Physique has two data-driven matrices separated by a stateful simulation:

`observed activity -> regional load matrix -> condition over game time -> body-specific morph matrix`.

The matrices describe authored relationships, not physiological measurements.
The current balance is provisional. A coefficient is neither a percentage of
muscle volume nor a promise of the same visible effect on every body preset.

## Activity-to-region matrix

`src/main/resources/settings.json` is the authoritative default. Each activity
has a positive `scale` and sparse `regions` weights. The effective cell is
`scale * regionWeight`; omitted regions receive zero. The region order is arms,
shoulders, chest, core, back and legs.

The table below shows **requested load per 100 activity units**, before each
region's remaining daily quota is applied. For the first five rows, 100 units
means 100 real seconds of admitted movement. For combat rows, it means 100
admitted hit/block events; for smithing, 100 integration submissions of one unit.

| Activity ID | Arms | Shoulders | Chest | Core | Back | Legs |
|---|---:|---:|---:|---:|---:|---:|
| `walk` | 0 | 0 | 0 | 0.01 | 0 | 0.05 |
| `run` | 0 | 0 | 0 | 0.09 | 0.03 | 0.30 |
| `sprint` | 0 | 0 | 0 | 0.30 | 0.12 | 0.60 |
| `swim` | 0.28 | 0.24 | 0.20 | 0.16 | 0.28 | 0.24 |
| `sneak` | 0 | 0 | 0 | 0.10 | 0 | 0.14 |
| `melee` | 0.80 | 0.50 | 0.30 | 0.30 | 0.30 | 0 |
| `powerAttack` | 2.00 | 1.40 | 1.00 | 1.00 | 1.00 | 0 |
| `archery` | 0.70 | 0.80 | 0 | 0.20 | 1.00 | 0 |
| `block` | 0.48 | 0.48 | 0.16 | 0.32 | 0 | 0 |
| `smithing` | 0.80 | 0.50 | 0 | 0.20 | 0.40 | 0 |

For example, 100 seconds of running requests 0.30 load for legs, 0.09 for core
and 0.03 for back. With empty daily quotas all of it is accepted. Another 100
seconds requests the same vector, but each region is independently limited by
its remaining quota. One hundred power-attack events request 2.00 arms load;
only 1.00 can be accepted if the default daily arms quota was initially empty.

Activity assignment is explicit and editable. New integration activity IDs may
be added to JSON; doing so does not create an engine detector for them.

## Which actions are admitted

- Walking, running, sprinting, swimming and sneaking use sampled displacement,
  actual engine locomotion state and elapsed **real seconds**. When multiple
  flags apply, the classifier selects swimming, sprinting, sneaking, running,
  then walking in that order. Standing still in sneak mode grants no load.
- Movement rejects paused/menu observations, mounts, falling/kill-move motion,
  different cells, loading stalls and excessive displacement. Either endpoint
  being mounted, airborne or in a kill move rejects the interval; movement
  resumes after a complete safe interval. Standing still does not invalidate
  the next walking interval. The sampler is a
  heuristic: small scripted movement in the same cell during genuine locomotion
  cannot always be distinguished from travel. VR room-scale motion without the
  engine locomotion state is not automatically credited as running.
- The combat adapter handles selected-actor melee/unarmed hit events, power
  attacks and ranged-weapon hit events. Attacks that produce no admitted hit
  event grant no load. Weapon bashes count as `melee`, including bow bashes.
  Blocked incoming hits on a selected actor count as `block`. Spell sources and
  unrelated damage events do not train weapon regions.
- `smithing` has **no automatic detector**. A cooperating integration can submit
  an actual craft through `LivingPhysique.SubmitActivity("smithing", 1.0)`.
  `SubmitActivityFor(worker, "smithing", 1.0)` targets an actual NPC worker.
  The integration API also accepts configured activity IDs; it must supply
  truthful units. A successful API return means queued, not that uncapped load
  was accepted.
  Real integration actions are processed in paused crafting menus too; waiting
  in the menu is never submitted as exercise. See [the API](integration-api.md).

Eligible selected living humanoids are observed while loaded. The player,
companions and all NPCs have separate switches; all NPCs includes companions.
Each actor has independent state, so NPC activity does not train the player.
Unloaded actors catch up time lazily without invented actions; see
[deferred-runtime.md](deferred-runtime.md). Skill levels, carried inventory weight,
armour weight, disease, chronological age and gameplay-stat penalties are
not muscle-training factors in this version. Food and activity expenditure can
optionally change a separate body reserve; they do not alter regional muscle
conditions. See [nutrition.md](nutrition.md). Sex selects the configured body profile; it does
not change the default growth or decay rate.

Each activity also has editable `energyPerUnit`, in abstract food portions per
original admitted input unit. This is independent of `scale`, regional weights
and the muscle-growth quota. Continued activity can expend fat after growth has
reached its daily cap. Nutrition must be active for this cost to affect reserve.

## Regional condition, quotas and time

Each region stores condition `c` in `[-1,1]`, its last active game day and its
accepted load for the current day. Zero means the player's initial form and
produces zero morph contribution owned by this mod. The six regions develop and
lose form independently. For example, archery does not maintain chest or legs.

The default `dailyLimit` is 1.00 **per region**, shared by all activities on that
day. The quota resets when `floor(gameDay)` changes. It is a calendar-day quota,
not a rolling 24-hour window. Positive regional activity refreshes that region's
grace period even when its daily growth quota is already exhausted. A zero
matrix cell does not refresh the corresponding region.

After advancing to the event's game day, accepted load `L` develops the region:

`cNext = 1 - (1 - c) * exp(-gain * L)`.

All default regional gains are 0.12. One full daily load from `c=0` yields about
`+0.11308`; 30 full daily loads without intervening decay yield about `+0.97268`.
Extra actions within the same exhausted daily quota do not accelerate growth.
More days near `+1` have little remaining effect.

The default `graceDays` is 1.00. Only elapsed time after
`lastActiveDay + graceDays` causes loss of condition:

`cNext = -1 + (c + 1) * exp(-decay * untrainedDays)`.

All default regional decay rates are 0.035 per game day. Once decay begins, the
distance from the lower bound halves in about 19.80 game days. This is **not**
the half-life of muscle mass. Starting at `+1`, an entirely inactive region
crosses `0` after about 20.80 days including the one-day grace period. The lower
bound `-1` is approached gradually; it represents loss of form below the
starting appearance, not chronological aging.

Decay uses the exact overlap after the grace deadline. Splitting an inactive
interval into many ticks does not create extra loss. The core rejects negative,
non-finite and backwards-time input without partially replacing the state.

### Native game clock

The game adapter passes Skyrim's absolute calendar day from
`Calendar::GetCurrentGameTime()` into the simulation. Fractions of a day are
supported. Movement quantity is measured separately in real seconds: changing
the game's timescale changes calendar progression, not the measured seconds of
locomotion per observation.

Sleep, waiting and fast travel can advance the calendar without submitting
exercise. Their elapsed time is considered on the next eligible simulation
tick; they grant no invented movement load. Paused menus do not submit training.
Closing the application does not independently advance the saved game calendar.
The default sampling interval is one real second and morph reconciliation is
every five real seconds. These are polling/write intervals, not the duration of
a simulated day. The saved state preserves condition, the last activity dates
and the daily quota. An unexpected backwards game clock suspends the session.

### Morphbench virtual clock

Morphbench uses an explicit virtual clock starting at day 0. It does not run a
second formula or infer elapsed simulation time from how long a browser page
has been open.

- Submitting an activity uses the current virtual day. Its quantity specifies
  workload; 600 real seconds of swimming do **not** automatically advance the
  virtual clock by ten minutes or by a timescale-adjusted interval.
- The next-day action adds one virtual game day. Advancing through inactivity
  adds the specified number of days and applies the same grace/decay rules.
- Repeating daily activity advances by one day and submits one selected packet
  on each repetition. The elapsed day between packets is handled by the core.
- Import restores the report's validated clock and state. Reset creates the
  initial state at day 0.

This deliberate event-and-day workbench is for reproducible comparisons. It
does not emulate a live Skyrim clock, automatically distribute a long activity
across midnight, or simulate exercise animations.

## Regional-condition-to-morph matrix

Each body profile in `src/main/resources/profiles/` supplies sparse `above` and
`below` coefficient vectors for exact morph names, plus a minimum and maximum.
This is a matrix with twelve conceptual input columns: `max(c,0)` and
`max(-c,0)` for each of the six regions. Missing cells contribute zero.

For a morph, the evaluator sums its six regional contributions using the
applicable positive or negative coefficient, clamps the completed sum to that
morph's signed range and converts the result once to float32. Limits must
contain zero. The bounds and the sign are part of the authored profile. A
negative coefficient can add apparent volume when the underlying body's morph
has inverse polarity; CBBE `Arms` is an example.

The profiles favour regional muscle size and definition while keeping the bone
frame and unrelated shape controls out of the default mapping. The actual
available targets differ by body. Basic CBBE has no verified dedicated back
target, so back condition remains simulated but has no default visible CBBE
projection. HIMBO, 3BA and BHUNP also have mesh-specific limits; see
[body profiles](morph-profiles.md). Plain UNP Renewal remains explicitly
unsupported without a verified morph-equipped body/TRI.

Morphbench's `describe` operation returns the authoritative activity matrix
(`perUnit`, `weights`, `scale`), selected profile's `above`/`below` morph matrix,
region order, time rules and explicit clock mode from C++. Simulation responses
for activity/time changes include the elapsed interval and each region's decay
delta, training delta, accepted load and remaining daily quota. These diagnostics
explain the same calculation used by the native adapter; JavaScript only
presents the result. See [the workbench boundary](workbench.md).

## Shared implementation and CLAW

The game DLL and Morphbench plugin already reuse the same portable C++
simulation, activity coefficients, configuration validation and morph evaluator.
The plugin compiles those pinned sources to WebAssembly. There is no independent
JavaScript simulation or alternate browser balance.

CLAW's sparse matrix contract is a useful representation pattern, but its
existing `MatrixKernel` is not numerically interchangeable with Living Physique.
CLAW normalizes coefficients to float32, omits sufficiently small gains and
clamps a target's sum to `[0,1]` before multiplying by a positive cap no greater
than one. Living Physique uses double coefficients, an overflow-safe compensated
sum and an individual **signed** output interval. Replacing its evaluator with
CLAW's existing entry point would remove negative morph contributions and alter
established arithmetic.

This implementation therefore retains the Living Physique evaluator and makes
its matrices explicit through the common native/WASM boundary. It does not copy
or modify CLAW. A future genuinely shared library would need an additive signed-
range API, explicit source pinning and regression checks preserving both
products' existing semantics. The stateful time/grace/quota simulation would
still remain a separate layer from either static matrix.
