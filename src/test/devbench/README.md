# Living Physique test reader for DevBench 1.36

This read-only subject adapter builds in a separate DevBench checkout at the
pinned commits in `stage.py`. Copy the exact external source closure, then run
`python src/test/devbench/stage.py --source <external-devbench-tree> --tools-sha256 <reviewed-tools-hash>`
to review the overlay. `--apply` writes only the external source copy. The
expected Tools.cpp hash can be from the pinned DevBench source or a separately
reviewed generic Autotest overlay. Build from that copy with autodeploy disabled.
The subject reader is not part of the LP game archive or Morphbench.

The adapter resolves only `LP_CopyActorReadbackV1` from the already-loaded
`LivingPhysique.dll`. Module absence, an unavailable ABI or a busy copy is
reported as `available:false`. A successful copy with an untracked actor reports
`hasState:false`. The optional raw Survival globals are the checked plugin-local
records for the player. An absent or invalid global remains unavailable.
The V1 structure contains scalars, uses a fixed byte length and carries no owned
memory or engine pointers. Mode and source values are pinned by the LP runtime.

For qualification, use the DevBench `inspect` extension `living_physique_actor`.
It takes `actorFormId` as an exact runtime `0xXXXXXXXX`; only the player permits
`readSurvivalGlobals:true`. In the player meal scenario, bind the `player.read`
operation to this fixed player identity and expose named `lp` fields. Keep
`world.read` on the generic Autotest adapter so saved-pair, lifecycle and SKEE
observations can be read in the same attempt. Synchronous polling uses
Autotest's existing read-only `inspect` route. Do not put provider selectors
in the mod order. Verify actual plugin and tool pins, sample live paused
Inventory, and check that missing state never
appears as an observed zero. An observed sample cannot by itself establish
continuous pause, selection, consumption, survival gate timing or SKEE output.
