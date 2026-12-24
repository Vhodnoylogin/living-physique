# Assessment against the shared architecture guidance

2026-11-03, source review of Living Physique's implemented background runtime.
This records the owner's architecture discussion request relayed from the
architecture chat. It does not authorize work in that chat's repository.

The guidance fits this product: activity observation, physiological integration,
development rules, morph projection and engine application have different owners,
units and lifetimes. They should not be a generic inheritance hierarchy.

Implemented boundaries:

* `Core.cpp`: deterministic `advance/train` and nutrition/projection functions;
  explicit absolute game days, sampled real-second activity units, fixed six-region
  arrays and independent reserve. Configuration matrices/rates remain editable.
* `Config.cpp`: complete candidate validation; `Runtime.cpp` holds an immutable
  configuration; admitted commands retain resolved old rules through reload/load.
* `ObservationInbox`: bounded pointer-free ordered receipts and a stable codec.
  `Activity.hpp` classifiers and the player/actor-targeted Papyrus APIs are adapters;
  skill-XP changes are not inferred as activity.
* `Deferred`: encapsulated per-save physiological state, pending commands, worker,
  generation/incarnation cancellation and immutable numerical results. Save owns
  accepted commands, not callbacks or native thread memory. Every uncommitted
  in-flight prefix remains serializable and is replayed once.
* `Runtime`/`Skee`: game-thread observation, identity/selection and owned-key writes.
  `MorphQueue` separates calculated from applied state and enforces fair budgets.
  `Plugin.cpp` is bootstrap and registration rather than the physiological owner.

State lifetimes are explicit: installation configuration is external JSON;
per-save actor state/commands/inbox are SKSE records; provider pointers, timer,
worker and process generation are process resources; geometry witnesses/results
are replaceable session caches. A→B→A and new game invalidate prior work. Missing
co-save does not depend solely on Load being called: pre-load/revert clear prior
state. Numerical/codec tests cover this lifecycle at the engine-free boundary.

Priority gaps and adaptations:

1. In-game qualification remains essential for event delivery, actor streaming and
   deletion, teammate frameworks, dynamic-ID reuse, SKEE costs and body/outfit
   behavior. Offline mocks establish queue semantics, not engine facts.
2. The root runtime is a process-lifetime singleton at the SKSE entry boundary.
   Physiological mutable state is encapsulated below it; adding dependency
   injection throughout the plugin would not itself solve an observed defect.
3. `MorphValues` remains a small name map and `evaluate` validates its profile on
   the worker. Indexed compiled projections and a common CLAW kernel can reduce
   repeated work, but current measurements should guide that extraction. The
   shared kernel must retain each product's numeric policy and golden results.
4. NPC body-profile choice is currently global by sex. A race/body-availability
   resolver is a future adapter, not a fabricated automatic compatibility claim.
5. Sparse/unknown offscreen behavior stays unknown. No lifetime-total shortcut or
   estimated exercise is substituted for the time-dependent model.

Further changes should target those concrete boundaries in that order: qualify
actual multi-actor save/capture/application; measure provider cost and tune
budgets; then consider indexed projection/kernel reuse. Neither extra Papyrus
quests nor an ESP/state-pattern framework is required just to match a diagram.
