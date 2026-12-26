# Runtime boundaries

Keep calculations and validation independent of Skyrim. Mutable simulation and
runtime state have explicit owners. All engine and RaceMenu access runs on the
game task thread. Write contributions under `LivingPhysique.Morphs`. Remove
the former `LivingPhysique.esp` contribution when rebuilding or clearing an actor.
Preserve other mods' keys and ActorBase weight.

Generated build/package files
stay in target or an external build path. Do not install, edit MO2, launch Skyrim,
or change RaceMenu as part of ordinary build/test commands. The
[SE release checks](../src/test/README.md) use a separate test profile and
Skyrim Autotest with the shared launch queue. Runtime.cpp captures scalar observations
and applies ready morphs; Deferred.cpp owns independent per-actor states and the
pure numerical worker. Separate player/companion/all-NPC switches preserve the
player-only default. See development/docs/deferred-runtime.md for actual boundaries,
bounded admission, time, pause and persistence semantics. Chronological
age remains outside the product. Optional nutrition is
authorized by the owner: keep it separate from regional muscle condition, disabled
by default, and share the same pure calculations with the WASM workbench. Read-only
Survival Mode integration must preserve availability and never modify its globals.

