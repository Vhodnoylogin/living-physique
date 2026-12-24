# Living Physique editor for Morphbench

This optional editor belongs to [Living Physique](../../../../README.md). Install
its ZIP into Morphbench. Skyrim uses the core package on its own.

An offline activity and body-morph workbench for Living Physique. The native mod's
actual C++ simulation, configuration parser, activity classifiers and state codec
are compiled into embedded WebAssembly. JavaScript supplies UI and scoped Morphbench
preview operations, with no second simulation formula.

The shipped profile revision includes initial visual calibration on exact HIMBO,
CBBE, 3BA and BHUNP high-weight fixtures. Reproducible captures and a comparison
gallery use the real shared C++/WASM and public preview SDK; see `src/test/README.md`.
The workbench edits both matrices, regional growth/decline rates, grace and
quotas with an immediate C++ scenario preview. It exports native settings.json
and body profile JSON files, alongside replayable workbench reports. Optional
nutrition has standalone, read-only Bethesda Survival and automatic source modes;
food and per-activity energy costs change fat/lean reserve independently of muscle
condition. The ordered sequence editor combines movement minutes, combat events or
estimated hit cadence, food item counts and explicit game-time waits in a single
before/after comparison. Profiles cover limbs, chest, core, back and glute shape; dedicated back
detail depends on the body family. Per-action load acceptance and scenario history
remain visible. Time is an explicit manual game-day clock
with hour/day advancement. Stronger dedicated mass targets preserve the authored
frame; comparison cameras compensate automatic fitting to retain neutral world
scale, with front/side/back and torso controls.

This is a development tool, not game qualification. Independent model previews use
fixed NIF geometry and Morphbench's browser TRI deltas. RaceMenu, SKSE lifecycle,
game activity capture, animation and physics require separate game testing.

Production source belongs in `src/main/`, tests in `src/test/`, generated packages,
compiler output and reports in ignored `target/`. Native inputs come from this same Living Physique checkout and are hash-pinned. No body meshes or TRI assets are bundled.
The source lock records the reviewed Living Physique revision and the common numeric evaluator from
CLAW commit `c2ce5497ea70393e9a88ada5ba9fd72ea6802ebb`. The native mod and this
workbench use that same evaluator, retaining signed endpoint terms, scaled
compensated reduction, signed clamps and final float32 results.
The locked native resolver acquires both evaluator files from that immutable
commit into a checked generated cache. No sibling CLAW checkout is required;
`--offline` accepts a verified cache or explicit pinned source directory.

See `src/main/docs/workbench.md` for use and `src/main/docs/build.md` for rebuilding.

The editor preserves schema-2 athletic and nutrition layers,
common output bounds and inherited/per-row S responses while editing. Zero links
are omitted on export. Legacy schema-1 configurations remain editable; no browser
formula substitutes for the compiled evaluator. This is a development snapshot.
