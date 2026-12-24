# Fresh actor scope matrix

The independent switches are `player`, `companions` and `otherNPCs`. A
companion is a living humanoid reported by the engine as a player teammate.
An ordinary NPC belongs to the `otherNPCs` scope.

Use an owned fresh save with the player, a recruited humanoid companion and
an ordinary persistent NPC present in the same quiet cell. Pin the save pair,
actual game/profile/body resources, settings and effective reference and base
IDs. Keep the actors available for initial high-process discovery. The
all-enabled row is the positive control that all three actors actually become
selected in this fixture. Use the same untouched fixture for each new profile
and scope combination. The matrix checks cold admission after loading a save
with no LP actor checkpoint. Scope changes on an already trained and saved
actor have separate retention/cleanup checks.

Prepare overlays with the current source resources. The fixture JSON has a
canonical hex cell FormID in `cell` and three `actors` entries named
`player`, `companion` and `npc`, each with `reference` and `base`.
`scope-XYZ` encodes player, companions and other NPCs in that order. In
`scope-001` only the ordinary NPC is selected. In `scope-101` the player
and the ordinary NPC are selected.

```powershell
python development/src/test/python/actor_scope_matrix.py --resources development/src/main/resources --fixture <fixture.json> --output <external-staging-directory>
```

For each separate owned attempt, retain the settings file hash and the LP
startup log line with the actual `player=`, `companions=` and `otherNPCs=`
values and zero saved actors. Independently
observe each exact actor through the already-available DevBench
`inspect kind=refs`, before and after capturing the LP actor through its
`inspect kind=living_physique_actor` test extension. Confirm both NPC roles by
the engine's `actor.playerTeammate` field, plus base, cell, loaded model and
living state. Preserve identity, run, timing, profile and restoration evidence
with the raw observations. Qualify the exact read-only route through Polygon.

Each `scope-XYZ.json` capture contains `settingsSha256`, `startupLine` and
`actors` keyed by role. Each role entry contains raw `before` and `after`
engine observations and the raw LP `readback`. Rerun the command with
`--captures <capture-directory>` to compare all eight runs. A missing or
unloaded NPC cannot count as a successful switch-off observation.

The comparator can also read an archived `allNPCs=` startup line when it
receives the original legacy settings and their checksum. In those settings,
`allNPCs: true` covered both NPC groups. Current matrix generation emits
`otherNPCs` and uses the independent expectations above.

## Compare the applied workload across all three roles

Use `actor_scope_workload.py` to generate a second matrix that exercises the
production Papyrus API and independently reads RaceMenu storage. Add a `sexes`
object to the same fixture with `player`, `companion` and `npc` entries. Take
the `male` or `female` values from the effective engine actors. The generator
selects the configured profile for each sex and computes the expected
condition and morph through the pinned native Workbench. The expected arm
response must cross the configured application threshold. An unchanged thigh
morph of the same profile acts as an internal control.

```powershell
python development/src/test/python/actor_scope_workload.py --resources <packaged-resources> --native <workbench.exe> --fixture <fixture.json> --output <external-stage>
```

Each `scope-XYZ` directory contains a settings overlay and a tool-specific
`workload.steps.json` fragment. The exact fixture identities and qualified
observer and execution route still come from the owned attempt. Bind the
declared `LivingPhysique.SubmitActivityFor(Actor, String, Float)` call in the
approved subject tooling. Publish one `smithing` call of 100 units per actor,
including the unselected roles. Poll only reads. A callback result establishes
the request disposition. The native cache and the separately read
`LivingPhysique.Morphs` values establish numerical commitment and storage.
This explicit API workload exercises actor selection and deferred application.
Natural crafting and visible meshes have their own checks.

The freshness and neutral-state requirements still apply. Run each scope
combination from the same untouched owned fixture within the initial grace
interval. Before and after the calls, include native role, actor base, engine
sex, living state, loaded model and cell. Compare the same three persistent
actors. An actor lost during the attempt cannot qualify as a disabled control.

For comparison add `--captures <directory>`. Each `scope-XYZ.json` includes
`settingsSha256`, the raw `startupLine` and `rows`, the original successful
`steps.jsonl` tool rows in fragment order. For a polled step retain its final
matching result. Preserve timestamps, tool names, request arguments and raw
responses. A detached SKEE number carries no ownership information. Verify the
case receipt, installation and lifecycle separately. A zero readback confirms
the numeric value for the requested key. Strict absence of the key requires a
separate qualified key-enumeration check.

## Verify original Autotest SE attempts

Add `cellEditorId` and `fixture` with `saveStem`, `essSha256` and
`skseSha256` to the workload descriptor. Generate the eight runnable
declarations with `--receipt-scenarios`. Each case gets
`workload.scenario.json` using the standalone `living_physique_actor_v1`
reader. Stage that case's settings alongside the packaged profiles. Use the
same neutral saved fixture for every case. Keep this quiet cell within the
first game-day grace interval and use the qualified route through Polygon.

After an owned run, collect against the original source save pair and the
archive and module files corresponding to the executed toolchain.

```powershell
python development/src/test/python/collect_actor_scope_attempt.py --run <own-run-dir> `
  --scenario <workload.scenario.json> --fixture <descriptor.json> `
  --ess <fixture.ess> --skse <fixture.skse> `
  --resources <stock-packaged-resources> --settings <case-settings.json> `
  --case scope-010 --native <workbench.exe> --devbench <devbench.dll> `
  --lp-dll <LivingPhysique.dll> --lp-reader <LivingPhysiqueReadbackSE.dll> `
  --executor-archive <checked-source.zip> --output <new-report.json>
```

The collector checks the fixture-load records, executor source pins, exact LP
reader admission, staged resource hashes, fresh startup log, and final accepted
step receipts. For each morph read it checks the owned key against the
original Papyrus return value and native observer anchors. Preserve the
original attempt directory, including `evidence`, alongside the report.
Capture visible body changes separately to verify mesh deformation.
