# Living Physique test reader for DevBench

## Separate subject DLL

`LivingPhysiqueReadbackSE.dll` adds the `inspect` kind
`living_physique_actor_v1` through the public DevBench API 001. It targets the
exact Skyrim SE 1.7.104.0 test runtime. Build it outside any installed profile:

```powershell
python development/src/test/devbench/build_standalone.py --reference <reviewed-SE-build-proof.json> --kits <Windows-Kits-10> --autotest-checkout <Skyrim-Autotest-Git-checkout> --out <new-build-directory>
```

The recipe checks the compiler reference and SDK/CommonLib identities, links the
LP-owned observer, and records hashes, commands and PE inspection. The generic
DevBench host needs no LP sources. Stage the subject DLL independently from the
LP game package and any other observer.

### Typed Autotest extension

The same sidecar registers `living_physique_actor_v2` as a separate read-only
provider. Its `actor-snapshot` export uses Autotest's `owned-snapshot-v2`
envelope with process identity, lifecycle epoch, ordered sample and request
nonce. It reads only the named actor and keeps the original LP response under
`result.lp` in an Autotest step. The snapshot reads official Survival globals for
the player. `hasState:false` distinguishes an untracked actor from a zero
condition. If the LP state export cannot be read, the typed snapshot is refused.

The builder reads the shared snapshot provider and SE pump sources from the
exact Autotest Git object `d42893201188725f2dcabcf42e02bf8509f3b937`. It checks
individual digests before staging them and includes their MIT notice beside the
DLL. The provider uses its guarded SE main-thread pump. The legacy v1 provider
keeps its existing request, raw response and SKSE UI-task transport.

Add `--living-physique-dll <LivingPhysique.dll> --devbench-dll <devbench.dll>` to
produce the Autotest ABI 1 manifest pinned to all three DLLs. Pass it to the
separately controlled attempt platform. A subject order keeps semantic requests.
For a direct Autotest offline parser check, the export is
`living-physique.readback` version `2.0.0`, operation `actor-snapshot`, request
`{"targetFormId":"0x00000014"}`. Assert `result.lp.actorFormId` and the relevant
values separately from the native world evidence.

Run `check_typed_extension.py --build <built-directory> --autotest-checkout
<Skyrim-Autotest-Git-checkout>` to verify the compiled descriptor and manifest
through the exact frozen Autotest code without Skyrim. Live qualification needs
the actual registered provider, pinned running modules, an owned world, and
fresh observations in gameplay and in paused Inventory on the exact profile.

The sidecar has one request slot, a 1.5-second SKSE UI-task deadline and a
lifecycle fence across save loads. An unavailable or stale request returns
`available:false` and can include a transport error. A completed read returns the
same V1 fields as the original observer. Request shape:

```json
{"kind":"living_physique_actor_v1","actorFormId":"0x00000014","readSurvivalGlobals":true}
```

Require a successful `inspect kind=extensions` registry witness, exact loaded
DLL identities, and a real read while paused before using this composition for
qualification. An offline `config-check` proves the staged manifest and scenario
only.

## Archived DevBench 1.36 composition

This read-only subject adapter builds in a separate DevBench checkout at the
pinned commits in `stage.py`. Copy the exact external source closure, then run
`python development/src/test/devbench/stage.py --source <external-devbench-tree> --tools-sha256 <reviewed-tools-hash>`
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

In the previously staged Inventory scenario, the `inspect` kind is `living_physique_actor`.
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
