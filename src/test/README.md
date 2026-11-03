# Verification inputs

Offline native tests run with the production core and configuration parser.
Build Release and run CTest through src/main/python/build.py; assertions are not
used as the test oracle, so Release does not erase the checks.

CoreTests covers exponential growth/decay, grace overlap, partition invariance,
per-day regional caps and isolation, below-initial condition, invalid inputs,
signed bounded morph projection, zero-preserving limits and stable serialization.
It also checks optional standalone/Survival reserve, food/exercise balance,
partitioned time, unavailable providers, independent muscle quotas and activity
expenditure after a quota is exhausted. Schema-1 records migrate to neutral
nutrition at their saved day; schema-2 nutrition corruption is rejected atomically.
It checks all truncated prefixes, single-bit changes at every byte, and
checksum-valid malformed payloads without partially overwriting decoded state.
ConfigTests parses the actual shipped JSON profiles, rejects invalid catalogue
changes, and exercises locomotion exclusions and weapon-hit classification.

## Deferred-state design examples

`python src/test/python/matrix-state-cases.py --native <workbench-CLI.exe> --output <report.json>`
drives the actual C++ JSONL CLI through four bounded cases: lifetime totals lose
daily quota resets; daily totals plus last-activity time lose earlier grace
refresh; meal/expenditure totals lose saturation order; lazy elapsed-time catch-up
matches partitioned idle advancement within tolerance. The explicit probe
activity and standalone nutrition override belong only to these examples.
No Python simulation formulas, NPC runtime, worker or performance claim is added.

## In-game scenario to qualify separately

No test order, profile installation or launch is performed by these sources.
When requested, prepare a Skyrim-Polygon order with exact DLL/PEX/config hashes,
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
