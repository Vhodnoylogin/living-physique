# Matrix evaluation, result storage and deferred actor simulation

Status: source-grounded design reviewed 2026-11-03; the bounded background
multi-actor runtime is now implemented. See [deferred-runtime.md](deferred-runtime.md)
for exact switches, capture limits, persistence, actual numeric-map implementation
and verified offline workloads. Indexed immutable profile compilation remains a
proposal. CLAW and Living Physique now invoke one shared numerical matrix
evaluator, described in [shared-matrix-proposal.md](shared-matrix-proposal.md).

## Matrix-vector work, not matrix-matrix work

For input vector `x` of length `S` and `T` outputs, a linear projection is

`raw[j] = sum_i(weight[j,i] * x[i])`.

Then bound each target independently:

`bounded[j] = min(upper[j], max(lower[j], raw[j]))`.

Lower and upper limits are two vectors. Multiplying by a diagonal matrix scales
values; it does not saturate them. A nonlinear clamp cannot generally be replaced
by matrix multiplication. Functions have an explicit place in the pipeline:
CLAW transforms each source contribution before reducing it, then clamps each
completed target sum, multiplies its cap, and rounds once to float32. Moving that
function after the sum generally changes the result.

A dense matrix-vector operation costs `O(S*T)` with `O(T)` result storage. With
`E` declared nonzero connections, an indexed sparse evaluation costs `O(E+T)`.
An incremental evaluation also needs the cost of finding changed outgoing edges.
For example, the official BLAS [DGEMV contract](https://netlib.org/lapack/explore-html/d7/dda/group__gemv_ga4ac1b675072d18f902db8a310784d802.html)
is `y := alpha*A*x + beta*y`, whereas
[DGEMM](https://netlib.org/lapack/explore-html/dd/d09/group__gemm_ga1e899f8453bcbfde78e91a86a2dab984.html)
multiplies two matrices. The familiar cubic cost describes the ordinary dense
matrix-matrix algorithm. It is not an average-case cost for these projections;
neither product requires multiplying two square morph matrices per update.
Even a hypothetical dense all-to-all mapping is matrix-vector work for one actor.

## What the two products actually calculate

| Property | Living Physique | CLAW |
|---|---|---|
| Inputs to morph projection | Six regional conditions and optional nutrition reserve | Declared human morphs and explicit weight/face/height scalars |
| Outputs | Morph values on the human body | Declared target wolf morph values |
| Connections | Per-target above/below region coefficients and nutrition coefficients | Ordered authored source-to-target rules |
| Nonlinearity before projection | Time, grace, daily quota, exponential growth/decline, food and expenditure | Per-edge linear/positive/negative/smoothstep/integer-power/constant transforms |
| Projection arithmetic | Sign-selected products, scaled compensated sum, signed clamp, float32 output | Float32 parameters, ordered binary64 sum, clamp 0..1, cap, float32 output |
| Update trigger | Physiology changes with activity and elapsed game time | Actor/source/assignment/lifecycle reconciliation |

CLAW does not evaluate every conceivable source-target pair. It traverses the
configured rules. Several sources can contribute to one target, and one source
can feed several targets; this is an ordinary directed bipartite mapping, not
recursive morph-to-morph iteration. Outputs are computed from one input snapshot
and applied as one owned contribution batch. They are not fed back as inputs in
the same evaluation. Existing source-ownership safeguards remain product logic.

Living Physique can be written as a linear projection of a transformed vector:

`phi = [positive(c0), negative(c0), ..., positive(c5), negative(c5), positive(n), negative(n)]`,

where `positive(v)=max(v,0)` and `negative(v)=max(-v,0)`. Its body matrix has 14
columns. The existing evaluator is cheaper than literally multiplying all 14
columns: it selects one regional branch per region and optionally one nutrition
branch. Nutrition is omitted when its effective source is off or unavailable.

The activity matrix is a separate mapping from activity units into six regional
loads. An individual activity is a single active input: select that activity's
six coefficients, rather than traverse every activity row. Preserve the current
operation order `units * activity.scale`, then regional weight. The displayed
`scale * weight` coefficient is explanatory; folding those operations in the
simulation can change floating-point rounding.

The two LP matrices cannot generally be pre-multiplied into one activity-to-morph
matrix. Stateful caps, exponential response, elapsed time and nutrition sit
between them. This distinction is the reason to share the projection mechanism
without moving physiology into that mechanism.

## Actual profile sizes and current overhead

Counts below were obtained from LP `d571d7a` and CLAW `d335926`, not inferred
from slider names. CLAW's checkout had unrelated development changes; inspected
numeric source and XML were unchanged. Its development UNP profile is not a new
Living Physique plain-UNP support claim.

| LP profile | Targets | Nonzero regional above/below cells | Nonzero nutrition cells |
|---|---:|---:|---:|
| HIMBO | 20 | 31 | 7 |
| CBBE | 19 | 32 | 15 |
| 3BA | 20 | 34 | 15 |
| BHUNP | 24 | 41 | 15 |

The ten LP activities have 38 nonzero regional weights. The projection binds
seven ordered edge slots per target, 133..168 across the supported profiles.
Six slots bind regional values; the seventh binds reserve or an explicit zero.
The shared compensated policy traverses contributions once to find each scale
and once to reduce them before clamping. These are structural counts, not a
measured latency or a guarantee about game performance.

| CLAW profile | Active rule edges | Distinct nonconstant inputs | Numeric targets |
|---|---:|---:|---:|
| HIMBO | 137 | 68 | 24 |
| CBBE / 3BA | 116 each | 59 each | 26 each |
| BHUNP | 169 | 54 | 26 |
| Vanilla male / female; development UNP | 41 each | 7 each | 19 each |

Current overhead matters more than choosing an asymptotically faster square
matrix algorithm:

- LP `evaluate()` calls `valid(profile)` each time; duplicate-name validation
  scans previous names and is `O(T^2)`. The result is a newly allocated
  `std::map<string,float>`, with name copies and `O(T log T)` insertion.
- CLAW's numeric kernel already uses caller-owned buffers and costs `O(E+T)`.
  Its product adapter still constructs and validates string maps, sets, target
  indices, rule vectors and output maps during composition.

The next implementation optimization should validate and compile immutable
profiles when configurations change, resolve names to indices once, and reuse
numeric buffers. Keep the public checked evaluator for untrusted callers;
provide a separate evaluator that can only receive a validated compiled plan.
Do not simply remove validation from a public mutable `Profile` API.

For six LP regions, fixed-size dense arrays are reasonable; a sparse structure
is not automatically faster. For the shared source/target graph, target-major
rows with contiguous edges give a small predictable representation. Preserve
original edge order within a target. The caller-selected numerical settings still
govern coefficient normalization, zero-edge treatment and reduction order.

## Objects and ownership

| Object | Lifetime and contents |
|---|---|
| Editable configuration | JSON/XML and string names at the authoring boundary; validated as a complete candidate |
| `CompiledProjection` | Immutable shared profile: source bindings, target names/specifications, row offsets, contiguous ordered edges, numeric-policy ID and revision |
| `ActorState` | Per actor: six regional states, nutrition state, explicit game time, identity and state revision; LP's existing pure `State` is its physiological portion |
| Input snapshot | Dense indexed numeric values plus separate availability information; do not turn unknown data into a known zero |
| Scratch buffers | Reusable per worker: transformed terms, scale/compensation or ordered sums, candidate output; never shared mutably across concurrent jobs |
| `MorphSnapshot` | Dense `vector<float>` indexed by the compiled target order, with actor/config/profile/state versions; names are referenced from the shared plan |
| Applied snapshot | Last successfully applied owned values and current 3D generation; separate from calculated values |

Use `std::array<double,6>` for fixed regional quantities, indexed vectors for
variable morph targets, `std::span` for bounded numeric interfaces, and an
`ActorKey -> ActorRecord` registry for actor lookup. A hash map is suitable for
that registry, not for each inner arithmetic operation. There is no need for
an `N*N` result matrix: one actor's result is one vector. Only an explicit
multi-actor batch needs several vectors, and actors should share immutable
profile data rather than copy it.

For a bounded changed-source set, adjacency can identify affected target rows.
Recompute each affected row from the complete current input snapshot, then run
the same clamp and reducer. Updating a clamped output with a delta is incorrect:
an old raw sum of 2 clamped to 1, then reduced by 0.5, must remain 1. Blindly
subtracting 0.5 from the stored output would give 0.5. Repeated delta updates to
raw sums also introduce drift and lose LP's scaled compensated-sum contract.
At the current small profile sizes, full row evaluation on a dirty actor is the
simpler initial choice; measure before adding finer invalidation.

Always distinguish pure numeric projection from applying SKEE values and
rebuilding visible meshes. Source capture, provider calls, skinning/outfits and
mesh refresh can dominate, but their latency must be measured in-game. No claim
about an unlimited number of NPCs follows from these offline counts.

## Deferred calculation applies to the player too

The owner's clarification is that immediate results are unnecessary even for
the player. Foreground observation is not foreground calculation. Record the
admitted event's game timestamp, enqueue it, and let a worker update physiology
and project morphs later. A delayed calculation must use the original event
times and elapsed game time, never the worker's wall-clock execution time.
Committing a newer state does not require immediately refreshing visible meshes.

Keep three independent phases: cheap game-thread capture; bounded asynchronous
numeric batches; budgeted game-thread result commit and SKEE application. No
render/game callback waits for a worker or waits on a mutex while the worker does
its batch. Workers operate on copies and only publish bounded immutable results.
The existing native timer merely queues game-thread work; it does not already
implement background physiology or projection.

A low-priority numeric worker is feasible on Windows. The official
[scheduling-priority guidance](https://learn.microsoft.com/en-us/windows/win32/procthread/scheduling-priorities)
and [SetThreadPriority contract](https://learn.microsoft.com/en-us/windows/win32/api/processthreadsapi/nf-processthreadsapi-setthreadpriority)
allow a lower worker priority independently of the game's main thread. This
does not guarantee a render-idle window or zero contention for CPU caches,
memory bandwidth or locks. Do not lower the entire Skyrim process priority.

Schedule due dirty actors in small bounded batches; coalesce pending visual
results to the newest valid state per actor, without dropping state events.
Configurable minimum intervals suppress needless wakeups, while age/deadline
weighting prevents background actors from being forgotten. A desired maximum
staleness is a scheduling target, not a hard guarantee under arbitrary load.
Recent frame timings can delay optional application after long frames or until
several steadier frames, but are only load hints: a busy GPU and a busy CPU are
not interchangeable observations. Apply a global per-frame work budget, limit
actors started per frame, and measure actual provider cost. One engine model
refresh may exceed that budget; it cannot necessarily be interrupted mid-call.

Saving must persist already admitted work consistently without waiting for a
long numeric batch. On-demand diagnostics can show the last committed state and
pending age. Do not synchronously calculate in every query just to hide latency.
The UI should distinguish calculated and applied revisions when exposing this.

## Actor selection and scheduling tiers

Implemented native scope switches are **Player**, **Companions** and **All
NPCs** in settings.json. Player-only remains the default; companion and all-NPC
opt-ins are off. Morphbench continues to preview one explicit actor scenario;
its virtual clock does not run the native threaded scheduler.

Selection is `isPlayer ? playerEnabled : allNPCsEnabled ||
(companionsEnabled && isCurrentCompanion)`. Thus All NPCs includes companions;
Companions alone is the narrower option. For each actor that becomes unselected,
stop admitting observations, fold already admitted events to an explicit cutoff
(or persist those events and the cutoff), and clear only owned applied morphs.
Retain physiology without charging the unselected interval later; resuming
rebases its clocks and grace timestamps consistently. This also applies when a
companion is dismissed while only Companions is selected. All three switches off
performs that transition for every selected actor. Per-actor exclusions still apply
for unsupported bodies, transformations and invalid actor lifetimes. The
implementation must define time rebasing on re-enable so it cannot invent
disabled-period activity, food or decay. This is a new scheduling contract,
not a claim about the existing global enabled flag.

The following tiers choose urgency and observation detail; all numeric work may
be deferred, including player and companion work.

| Tier | Capture and state calculation | Morph projection/application |
|---|---|---|
| Player and current companions | Observe admitted actions; enqueue their independent physiology with the shortest permitted delay | Reconcile dirty or elapsed-time state at a bounded visual cadence; batch owned writes per actor |
| Other loaded/nearby NPCs | Capture eligible events cheaply, enqueue bounded chronological numeric records; deduplicate dirty actors | Limited fair queue; refresh when needed and when a valid supported 3D is available |
| Unloaded or distant NPCs | Keep compact state, timestamps and any actually admitted pending events; lazy elapsed-time catch-up | No periodic morph projection or mesh update while no relevant 3D exists; catch up on promotion/activation |

Tier membership changes scheduling urgency, not physiological formulas or quotas.
Promotion from incidental NPC to companion catches up the same state rather
than resetting it. When All NPCs remains enabled, demotion only lowers observation
urgency without discarding state. When demotion also removes selection, use the
cutoff/pause/resume rule above instead of charging the excluded interval.
Loaded does not necessarily mean visible; 3D availability, distance and tier are
separate scheduler facts. Companion classification needs a defined game/mod
integration contract, not just proximity or a permanent follower-faction guess.

Use a bounded dirty queue and a due-time queue for tracked actors that need a
future reconciliation. No per-frame scan of all Skyrim actors is needed. A
configured per-frame/game-task budget and fixed worker concurrency prevent a
crowded cell from requesting unlimited mesh work. Add aging/fairness so the
background queue cannot starve. Thresholds, queue limits and time budgets need
measurement; this document does not invent hardware-independent safe values.

Only pure numeric work may run on worker threads. Capture engine facts and apply
RaceMenu results on the game task thread. A job contains copied scalar state,
an immutable configuration/plan reference, session generation, actor identity,
state revision and an ordered event prefix. Never pass an `RE::Actor*`, a 3D
pointer, a mutable registry entry or a SKEE interface to the worker.

Have at most one in-flight state job per actor. Commit on the owner thread only
if its session, actor incarnation, base state revision, configuration/profile
versions and event-prefix sequence still match. New events appended after that
prefix can remain for the next job without invalidating valid prior work.
Re-resolve the actor and eligibility before application; require the current 3D
generation for mesh work. Loading another save invalidates old jobs. A temporary
actor that reuses an identifier must not inherit another actor's body state.

The state store needs bounded registration, stable save-remappable actor
identities, explicit temporary/deleted actor retirement and a versioned multi-actor
codec. Serialization must atomically snapshot the checkpoint, committed event
sequence and every unapplied event. An in-flight event prefix remains unapplied
until its result commits. Persist those pending events or fold them before
serialization; loading invalidates jobs and rebuilds queues from that snapshot.
The
current one-player 192-byte codec is not a multi-actor format; extending it must
retain its migration reader and corruption handling.

## What to accumulate for deferred NPCs

A lifetime or even daily sum is useful as a statistic, not a sufficient state.
The actual C++ core reproduces these counterexamples:

| Same total activity | Chronology A | Chronology B | Final arms condition |
|---|---|---|---|
| Two units, end day 2 | One at day 0, one at day 1 | Both at day 1 | 0.21337214 vs 0.11307956; daily cap resets |
| One unit on day 2, same final daily load and last-active day | 0.5 at 2.1, 0.5 at 2.9 | One at 2.9 | 0.07958209 vs 0.05601769; earlier grace refresh |

Food order also matters. Starting from reserve 1 at the same timestamp,
food 8 then expenditure 8 gives reserve 0.80952381; expenditure 8 then food 8
returns to 1. The same totals differ because the upper bound discards surplus.

Retain bounded chronological records such as
`{sequence, gameDay, activityId, units}` and distinct food/source-change records.
Fold admitted events through the existing pure core into a checkpoint in bounded
batches. Accumulate checkpoint state rather than replay a lifetime history.
Validate each original event before admission. Overflow must trigger bounded
backpressure/folding or an explicit admission failure, never silent event loss.
Do not merge different timestamps just because they share a calendar day.

Adjacent same-time compatible activities can mathematically combine requested
regional loads and energy, while preserving positive activity presence after
the growth cap. This does not establish bit-identical floating-point results;
retain sequential core calls initially. Food and expenditure retain their order.
Configuration reload is an ordered barrier: fold admitted events under their old
rules before publishing the new configuration. Alternatively retain explicit
versioned immutable rule segments with those events. Invalidating a stale job
does not permit replaying its old events under new coefficients. Serialize this
barrier with event admission. Rules and nutrition availability/sample changes are
separate boundaries. A later
approximate daily-bucket mode would need an explicit contract and quantified error.

If no events occurred, catch-up is already cheap: one `advance(state, now)`
updates six regions using the elapsed interval in a closed-form exponential,
and nutrition is one additional scalar operation. It does not replay missed
seconds or days. One 30-day update and 120 quarter-day updates differ by only
`1.67e-15` in the recorded native test, within the established tolerance.

Unloaded NPC actions are not automatically observable. Do not treat missing
observations as measured training, food or individual Survival hunger. An optional
occupation/AI-schedule model could estimate those actions, but must label them
as estimates and avoid double counting on activation. Bethesda's inspected
Survival globals describe player hunger, not a verified hunger source per NPC.

## Reproduction and implementation order

Run `src/test/python/matrix-state-cases.py --native <JSONL-CLI.exe> --output <report.json>`
after a native workbench build. It drives the actual C++ through 153 requests
and four temporal cases; no simulation formulas are copied into Python. Its
explicit arms-only probe and standalone food mode are test overrides, not shipped
configuration. The 2026-11-03 run passed all four cases. It does not benchmark
the evaluator, run workers or qualify engine behavior.

The owner subsequently prioritized and authorized the bounded actor/event
scheduler, migration, NPC capture and budgeted application; those are implemented
and tested offline as described in deferred-runtime.md. Next qualify engine
capture/streaming/provider costs separately. Indexed profiles and an independently
versioned dependency repository remain proposals; the current pinned shared
evaluator is compiled in place by both products and preserves their separate
numerical settings. Current small numeric maps remain on the worker.
Defaults stay player-only, with no estimated offscreen activity.

Local primary sources: LP `Core.hpp`, `Core.cpp` (`advance`, `train`,
`valid(Profile)`, `evaluate`), `Config.cpp` (`trainActivity`), `Runtime.cpp`,
`Deferred.cpp` and `Skee.cpp`; CLAW `shared/MatrixKernel.{h,cpp}`,
`include/claw/MorphLink.h`, `include/claw/Preset.h`, `src/Plugin.cpp` and
`resources/profiles/MorphLinks.xml` under their respective `src/main/cpp` or
`src/main` trees. The source revisions and exact file paths are recorded above;
no CLAW source, RaceMenu source or game setup was changed by this design work.
