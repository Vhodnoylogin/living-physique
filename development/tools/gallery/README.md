# Release gallery

The gallery runs from a local directory. Keep `index.html`, `gallery.css`,
`gallery.js`, `data.js` and `frames/` together. It needs no service or internet
connection. The comparison slider reveals two recorded images at the same
camera angle. It never interpolates shapes.

## Repeating the captures

Use an isolated Morphbench 0.11.0 RC2 with the matching Living Physique editor
enabled. The [editor tests](../../morphbench-plugin/src/test/README.md) explain
the browser setup. Use the covered HIMBO 5.8, CBBE 2.0.3, 3BA 2.48 and BHUNP
3.34 NeverNude models, both weight endpoints and their matching TRI files.
Check coverage visually on each generated body before preparing media.
No meshes, textures or TRI files are provided here. The model names are relative
to the isolated catalog and are listed in the generated `w0.json` and `w1.json`.
Set `LP_PLAYWRIGHT` and `LP_CHROME` if Playwright and its browser are external.

Run in PowerShell from `development/morphbench-plugin` with a new output
directory. Set `$url` to your own running loopback host.

```powershell
$gallery = '../tools/gallery'
$inputs = 'target/gallery-inputs'
$evidence = 'target/evidence/release'
node "$gallery/scenarios.cjs" $inputs
$common = @('src/test/browser/calibration-capture.cjs', '--url', $url, '--framings', 'body',
            '--views', 'front,side,back,threequarter', '--strictgeometry', 'true', '--singles', 'true')
foreach ($i in 0,1) {
  node @common --fixtures "$inputs/w$i.json" --zoom 1.25 --output "$evidence/rc2-w$i"
  if ($LASTEXITCODE) { throw "Training capture $i failed" }
}
node @common --fixtures "$inputs/w1.json" --zoom 1.19 --scenario "$inputs/workouts.json" --output "$evidence/workouts"
if ($LASTEXITCODE) { throw 'Workout capture failed' }
node @common --fixtures "$inputs/w1.json" --zoom 1.19 --config "$inputs/standalone.json" --scenario "$inputs/nutrition.json" --output "$evidence/nutrition"
if ($LASTEXITCODE) { throw 'Nutrition capture failed' }
node "$gallery/collect.cjs" $evidence target/gallery
if ($LASTEXITCODE) { throw 'Capture verification failed' }
node "$gallery/render.cjs" target/gallery target/posters
```

The collector verifies the current source lock, configuration, profiles, step
sequences, geometry results, camera settings and source PNG digests. It exports
192 original frames and 48 numerical results. Frames are comparable within
each three-state set. The second zoom setting gives the independent exercise
and nutrition series extra margin. The renderer checks the page at multiple
widths and captures ten 1920 × 1080 layouts in each language. Only the `en`
and `ru` directories are publication media. The other renders are layout checks.
The game screenshots have a separate origin and stay outside this gallery.

## Separate in-game plates

Use `node game.cjs <shots> <new-output>` for the release window captures.
The input is a private directory of original 3364 × 1946 PNGs from one
managed test, with `photos.jsonl` in its parent. Each row records a
`label`, run ID (`runId`), `sha256`, `rc` and `sameStep`. The body shots
use the prefixes neutral, trained and rested with the suffixes -front,
-angle and -right. The mode selector uses mcm-choices. Compare the camera
readback and confirm clothing and menu visibility before selecting media.

The script verifies the original window files and renders a separate layout
in a local browser. All three columns display equal-size regions of the game
window. Gameplay is subject to idle animation. The script does not perform
a live capture, install anything or process an arbitrary gameplay recording.

Pass the private release verification report as a third argument to also
build the interactive Skyrim viewer. Output includes all eleven original
window captures, unmodified. The viewer reveals two frames with a movable
divider. The displayed values are the measured RaceMenu key contributions
from the selected run. They do not measure a percentage of muscle gain. It requires the same
camera readback for the three stages of each angle. The report is expected
to use the Living Physique 0.2.0 verification format.

```powershell
node game.cjs "$shots" "$output" "$report"
node check-game.cjs "$output/Skyrim"
```

Set `$shots`, `$output` and `$report` to the corresponding paths. The second command checks
the local page in both languages at six widths, including the frame and
readback for every pair, drag events, keyboard control and direct links.
The English viewer opens with `?lang=en`. The viewer uses separate local
assets, so keep the entire `Skyrim/` directory together.
