# Fresh actor scope matrix

The three switches are `player`, `companions` and `allNPCs`. The all-NPC
scope includes companions and is independent of the player. A companion is a
living humanoid reported by the engine as a player teammate.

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
`scope-XYZ` encodes player, companions and allNPCs in that order.

```powershell
python src/test/python/actor_scope_matrix.py --resources src/main/resources --fixture <fixture.json> --output <external-staging-directory>
```

For each separate owned attempt, retain the settings file hash and the LP
startup log line with the actual switches and zero saved actors. Independently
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
