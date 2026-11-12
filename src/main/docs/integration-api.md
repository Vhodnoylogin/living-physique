# Integration API

The compiled `Scripts/LivingPhysique.pex` declares native global functions. It
requires the matching DLL. No quest or ESP belongs to the production API.

| Function | Contract |
| --- | --- |
| `SubmitActivity(activity, units=1)` | Queue an actual action for the player |
| `SubmitActivityFor(subject, activity, units=1)` | Queue an actual action for the specified Actor |
| `GetCondition(region)` / `GetConditionFor(subject, region)` | Last committed regional condition, -1..1 |
| `GetNutritionReserve()` / `GetNutritionReserveFor(subject)` | Last committed independent body reserve, -1..1 |
| `GetNutritionSource()` / `GetNutritionSourceFor(subject)` | `off`, `standalone`, `survival` or `unavailable` |
| `HasStateFor(subject)` | Whether this save currently has a tracked numerical record, including a paused record |
| `IsReady()` | Initialized session with the morph provider connected |
| `ReloadConfiguration()` | Queue complete configuration validation/replacement |
| `GetNutritionMode()` | Current configured mode: 0 off, 1 standalone, 2 Survival, 3 legacy auto; -1 if unavailable |
| `SetNutritionMode(choice)` | Queue a menu mode 0..2 on the configuration owner; false rejects an invalid choice or unavailable task queue |

Region indexes: 0 arms, 1 shoulders, 2 chest, 3 core, 4 back, 5 legs. Invalid
indexes and untracked actors return zero; `HasStateFor` disambiguates an untracked
actor from a tracked neutral body. None returns false/zero/`off` as appropriate.
NPC nutrition source is `off` until an active numerical record exists. Teammate
selection and nutrition source are cached observations, not synchronous engine
queries. Queries never force calculation, wait for the worker or apply morphs.

Papyrus activity names match the settings keys case-insensitively for ASCII letters.
Use a unique spelling per activity. Two keys differing only in case are ambiguous
and cannot receive Papyrus submissions. Receipts retain the configured spelling.
Units must be finite and in (0,10000].
A successful submission means the bounded 1024-receipt inbox accepted it, not
that training has already happened. Full inbox, disabled relevant scope, unknown
activity, invalid units or an uninitialized/changing session returns false.
Do not retry a successful submission while waiting for its visible result.

At the game-task boundary, the actor must be a living, loaded humanoid and
selected by the independent player/companion/all-NPC switches. A companion-only
configuration may initially queue an NPC receipt and later reject it if the
actual actor is not a player teammate. Excluded/deleted/unloaded actors do not
receive invented training. An integration cannot enable a group or bypass the
regional quota. Accepted numerical commands retain their original rules and day
through queue delays and save/load. Default calculation delay is 2 seconds;
morph application is a separate budgeted queue.

Report completed actions, never time merely spent at a workstation. For example:

```papyrus
; After this integration has confirmed exactly one actual completed craft:
Bool queued = LivingPhysique.SubmitActivityFor(worker, "smithing", 1.0)
```

Actual integration actions are processed even in paused crafting/inventory
menus. Their explicit units do not create locomotion seconds, advance the game
calendar or infer XP. The matrix and `energyPerUnit` apply exactly as for the
player: muscle quotas and optional reserve expenditure remain independent.
Bethesda Survival observations belong only to the player; an NPC's `auto` uses
standalone and its explicit `survival` is unavailable.

Avoid reporting events already captured automatically (movement, melee/archery
hits and blocked incoming hits). The API cannot identify two callers describing
the same action and does not guess a deduplication interval. Smithing remains
integration-only until an actor/session-safe completion detector is qualified.

Numeric worker pressure leaves a raw receipt at the FIFO head until all of its
eligible commands fit. A blocked hit can have two recipients, so both commands
are accepted atomically. Save retains unresolved receipts. Later menu pausing
does not discard a previously captured hit. Initialization, selection/source
checks and actual in-game VM/event delivery require separate game qualification.
