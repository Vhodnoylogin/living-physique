# Product rules

Keep calculations and validation independent of Skyrim. Mutable simulation and
runtime state have explicit owners. All engine and RaceMenu access runs on the
game task thread. Manage only the `LivingPhysique.esp` morph key (a namespace,
not an ESP dependency). Never clear another mod's keys or change ActorBase weight.

Use src/main for production and src/test for tests. Generated build/package files
stay in target or an external build path. Do not install, edit MO2, launch Skyrim,
or change RaceMenu as part of ordinary build/test commands. Runtime tests follow
the project's Skyrim-Polygon workflow. The current runtime is player-only. The
owner requested a design for separate foreground player/companion and deferred
incidental-NPC processing; see src/main/docs/matrix-runtime-design.md. That design
does not mean NPC capture, scheduling or persistence already exists. Chronological
age remains outside the product. Optional nutrition is
authorized by the owner: keep it separate from regional muscle condition, disabled
by default, and share the same pure calculations with the WASM workbench. Read-only
Survival Mode integration must preserve availability and never modify its globals.

