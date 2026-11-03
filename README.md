# Living Physique — Activity-Driven Body Morphs

An independent, player-only Skyrim SKSE plugin. Activities train six body regions;
inactivity gradually reduces condition and may take it below the starting form.
RaceMenu/SKEE supplies morph application and remains a separate dependency.
Optional nutrition tracks visual depletion and fat independently of muscle
condition. It can run alone or read Bethesda Survival Mode; it is off by default.

This is unreleased development source. Native build coverage and actual game
qualification are separate. The four supported profiles have initial static
Morphbench calibration on source-accounted high-weight bodies; a successful
compilation does not qualify other presets, outfits or game compatibility.

Production code, resources, packaging and documentation live in `src/main/`.
Offline tests and inspection scenarios live in `src/test/`. Generated files are
kept in ignored `target/` or an explicit external build directory. No dependencies
or original third-party mod assets are redistributed with this source.

See `src/main/docs/architecture.md` and `src/main/docs/build.md` for the contract
and build instructions. The initial configuration is intentionally editable JSON.

The independent `../living-physique-morphbench-plugin` workbench compiles this
repository's portable C++ into WebAssembly. Its dependency lock pins the actual
simulation, parser, activity classifiers, codec and body profiles. The JSONL
comparison executable and protocol are documented in `src/main/docs/workbench.md`.
The workbench edits both matrices and regional growth/decline rates, replays an
explicit preview scenario, and exports native settings/profile JSON files.

The source-grounded [matrix and actor-scheduling design](src/main/docs/matrix-runtime-design.md)
compares CLAW and Living Physique, specifies numeric result storage, and proposes
deferred NPC updates. NPC simulation is not part of the current player-only binary.

