# Offline verification

Use Node.js with Playwright and its Chromium installation, or set LP_PLAYWRIGHT and LP_CHROME. Run from the editor folder. Browser output defaults to target/evidence. For an external destination set LP_EVIDENCE_ROOT to a dedicated folder and use a child of it for each run.

Run `python -B src/test/test_component.py` for the checkout, source-lock and output checks.
Run `node src/test/node/offline.cjs --previews-only` to exercise the SDK
boundary without WASM or a native build. The cases cover duplicated handles,
unconfirmed slider values, sparse zero entries and a superseded edit while
the host is reading or writing. A confirmed rollback preserves the last valid
form and its two previews. A failed rollback closes only those owned previews.
This reports to stdout and leaves native/WASM parity results untouched.

Run `node src/test/node/host-preview.cjs <trusted-morphbench-checkout>` to load
the real host, slider and geometry code against one synthetic vertex. The test
reports source hashes. It simulates the DOM, camera, discovery and transport.

The parity tests use the actual generated WebAssembly and the exact native JSONL comparator.
Build both targets before running these commands from the editor directory:

```powershell
node src/test/node/offline.cjs target/plugin '../../../../target/native/Release/living-physique-workbench-cli.exe'
node src/test/browser/run.cjs --url http://127.0.0.1:55572 --output 'target/evidence/results-final'
node src/test/browser/matrix-time-ui.cjs --url http://127.0.0.1:55572 --output 'target/evidence/ui'
```

The first suite compares the shared C++ on four supported profiles with absolute
and relative tolerance 2e-12, checks codec roundtrips/corruption, input atomicity,
classifiers and preview lifecycle in a detached SDK mock. It records the actual
instantiated WASM byte hash and native/source/asset identities in
`target/test-results/offline.json`. Numerical tolerance allows different platform
`std::exp` implementations; exact equality in measured cases is not a universal
bit-identity claim.

The browser runner installs/updates only `living-physique` in the explicitly
selected loopback host, using the public plugin HTTP routes. **Use a private
development host**, since installation changes that host's plugin registry.
It starts an isolated headless system Chrome profile and closes it on completion;
it never attaches to existing user tabs or starts Skyrim. Playwright and Chrome
are external dependencies (`--playwright` and `--chrome` override local defaults).

Prepare a Morphbench 0.8.8 host with four original-source NIF/TRI resources at
these exact catalog names: `HIMBO-5.8/malebody_1.nif`,
`CBBE-2.0.3/femalebody_1.nif`, `3BA-2.48/femalebody_1.nif`, and
`BHUNP-3.34-NeverNude/femalebody_1.nif`. Assets are external, independently
source-accounted test inputs, never part of this repository or plugin archive.
The current private fixture's `staged.json` records source paths and SHA256;
`fixtures-qualified.json` records actual native reader/profile checks.

The runner drives actual iframe controls and public SDK calls: paired previews,
30 daily swimming sessions, caps and positive condition, vertex deformation,
unchanged baseline, exact LPST roundtrip, 60 days of inactivity below baseline,
wrong-body rejection, scoped cleanup and stale measurement invalidation. It
checks actual sandbox/CSP and browser failures, retains report snapshots and
screenshots, and verifies that the host main model remains unchanged.

The matrix/time runner uses the already-installed plugin, without replacing it.
It verifies matrix cells and rules against C++ `describe`, dry-run ownership,
daily-cap and fractional-clock behavior, exact grace boundary, below-baseline
decline, action/time trace metadata, signed CBBE coefficients, equal-world camera
framing and narrow inspector layout. Camera math in `src/main/web/preview-framing.js`
is shared by the product and capture helper; the offline suite also checks a
synthetic shifted/scaled-cloud counterexample to equal raw camera zoom.

Successful automation establishes calculation and preview operation. Untextured
fixed-NIF screenshots do not accept artistic quality, morph pacing, RaceMenu
composition, runtime skinning, animation, physics or native game integration.

`interaction-sequence.cjs --url <private-loopback-host> --output <evidence-dir>
--zip <exact-addon-archive>` drives the mixed interaction sequence in the installed
add-on. It verifies both preview contributions, vertex changes, invalid-draft
preservation, step order, deterministic repeat, report import, rule-edit replay
and scoped cleanup. It retains the actual UI and numeric result. The offline
suite independently compares the sequence's expanded C++ requests with the
native CLI on all four supported body profiles.

## Visual calibration

Use the installed plugin's actual C++/WASM and the public SDK to capture neutral,
trained and detrained bodies. The optional configuration envelope is validated
by that C++ parser; there is no JavaScript body-condition formula. Each capture
records complete states, morph vectors, source/configuration identity, camera,
lighting and PNG hashes. `--singles true` retains unmodified canvas PNGs for a
slider/blink comparison as well as three-state rows and full-page evidence.

```powershell
node src/test/browser/calibration-capture.cjs --url http://127.0.0.1:55572 --singles true --strictgeometry true --output 'target/evidence/after-final'
node src/test/browser/calibration-capture.cjs --url http://127.0.0.1:55572 --days 365 --rest 3650 --framings body --strictgeometry true --output 'target/evidence/endpoints-final'
node src/test/browser/calibration-gallery.cjs --before 'target/evidence/before-fixed' --after 'target/evidence/after-final' --output 'target/evidence/gallery'
```

`--config <file>` uses a saved `{settings,profiles}` envelope, for example the
retained original coefficients in a before-calibration capture. `--profiles`,
`--views`, `--framings` and `--activity` bound exploratory runs. `--geometry true`
retains full public geometry; ordinary captures retain diagnostics only.

`--fixtures <file>` selects explicit external catalog NIFs by profile. Each
entry has `model` and may include `reference`, the neutral catalog NIF used for
framing. A low- and a high-weight capture can use the same `reference` and
retain the same world scale and projected center in both runs. `visibleShapes`
can select a fixed set of surface shapes for the whole comparison. `outfit:
true` enables a garment capture with the fixture's available subset of the
profile's native values. The report includes the supported and missing names
and verifies the values returned by the scoped preview. Body captures require
the full profile catalogue. The capture tools supply no assets and perform no
animation or collision simulation.

Morphbench normally fits each deformed cloud independently. The capture tool
uses public geometry and camera setters to compensate that fit, retaining the
neutral body's world projection. It records both returned camera settings and
the common world frame, checks fixed neutral landmark projections, and changes
page layout only to give the three canvases equal dimensions. The gallery
validates matching world frames, lighting, raster sizes and PNG hashes before
overlaying images. Raw zoom/pan numbers can differ as part of this compensation.
The gallery starts with a side torso closeup and trained/detrained comparison;
split, hold and blink modes expose local contour changes. The before/after inputs
can compare any two profile revisions with matching capture frames and scenarios.

`calibration-checks.cjs` diagnoses changed triangle area/direction, edge stretch,
geometric boundaries and exact coincident-rest positions. Existing UV splits,
nearly coincident seams and absent adjoining body parts limit interpretation.
These diagnostics supplement direct visual review, not replace it; neither
normal checks nor screenshots prove an absence of self-intersections.


## Matrix editor and nutrition checks

Run src/test/browser/editor-ui.cjs against the already installed reviewed package
before using the editor as a calibration tool. It verifies actual input edits,
latest revision handling, invalid-draft preservation, scenario replay, native JSON
downloads, nutrition controls and owned-preview cleanup. It includes a near-budget
repeat regression to prevent partially committed batches. It reimports the native
settings, profile, complete configuration and report with an open comparison. It
checks both matrices and rates, independent nutrition projection, retained handles,
and removal of stale morph values when a profile drops an output. matrix-time-ui.cjs
retains clock, diagnostics and camera checks against editable inputs.

The offline native/WASM runner also verifies standalone food balance, exercise
expenditure beyond muscle quotas, Survival unavailable/unknown-mode selection,
legacy migration and deterministic edit replay without invented history.

calibration-capture.cjs additionally accepts --scenario <json> with three independent
states named neutral/trained/rested, each a bounded list of explicit activity,
advance or feed operations, plus three literal labels. This names photograph slots,
not simulation formulas. It records exact scenario bytes/hash, config override,
state and source identities. Use an explicit standalone/zero-muscle-decay override
for isolated nutrition pictures; never label these as default nutrition (off).

`scenario-gallery.cjs --training <capture-dir> --nutrition <capture-dir> --exercise
<capture-dir> --output <gallery-dir>` assembles those three scenario types into
one standalone local gallery, verifying report and PNG identities. Use
`gallery-ui.cjs --gallery <gallery-dir> --output <evidence-dir>` for actual Chrome
checks of all 72 selectors, all comparison pairs, split/blink/pointer/keyboard
hold, narrow layout and resource errors. Generated output remains outside Git.

`editor-ui.cjs --url <private-loopback-host> --capture-only true --output <evidence-dir>`
captures five browser viewport screenshots with the requested controls visibly
in frame. This read-only capture path does not replace the functional editor
suite or establish artistic/game quality.

## Layered profile transport

`node src/test/browser/layers-editor.cjs <built-plugin-folder> <report.json>`
checks the actual browser DOM editor against its packaged C++/WASM parser and
scenario replay: both authoring layers, common bounds, inherited/row responses,
sparse export, transient all-zero edits, active-config isolation and legacy format.
It opens no Morphbench host or game and accepts no model/physics appearance.
