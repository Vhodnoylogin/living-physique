# Skyrim SE four-body photo matrix

Use the approved photo declaration and a disposable QASmoke save pair
for each combination of HIMBO, CBBE, 3BA and BHUNP at weights 0, 50 and 100.
The two clothing cases use the body without equipped armor and the matching
Hinterland outfit. The approved static declarations contain nonplayable
fixture markers. Replace only the fixture leaf with the actual save stem and
both file hashes when preparing the owned Polygon order.

Each case captures front and side views before training, after 21 game days
with a scripted workout schedule and after 21 days of rest. It uses ordinary
game waits, the stock muscle and morph settings, and no nutrition effects.
The scripted `SubmitActivityFor` calls give each body the same stimulus
schedule. Ordinary input delivery is covered by the separate activity
subjects.

## Collecting the archive

Retain the original run directory, the exact initial ESS/SKSE pair, the
reviewed static declaration, the expected photography and readback configuration
from the approved profile, the native reproducibility receipt, native Workbench
and the settings and profiles staged with the current DLL. The source and image
archive reader accepts reviewed Autotest portable builds by SHA-256.

```text
python development/src/test/python/collect_four_body_photo_attempt.py --case 3ba-w50-hinterland --run <original-run-directory> --reviewed-scenario <reviewed-declaration.json> --reviewed-config <reviewed-config.json> --build-proof <REPRODUCIBILITY.json> --ess <Fixture.ess> --skse <Fixture.skse> --executor-archive <reviewed-autotest.zip> --native <workbench.exe> --resources <staged-LivingPhysique-directory> --output <evidence.json>
```

The collector ties each of six original PNGs to the owning process, exact
request and separate strict photo proof. It requires 42 original wait receipts
and verifies the 44 explicit activity receipts. It checks the race, weight
and worn armor on the same player in QASmoke. It also compares the separate
keyed RaceMenu reads to the original reads inside the capture and to the
native calculation from the six observed LP conditions. It requires stable
before/after readbacks and camera/HUD restoration.

## Reviewing the result

For each of the two angles, present the original neutral, trained and rested
frames as a group. Keep their scale fixed and use the verified group for
the pose, camera and sampled lighting. Inspect the silhouette of the torso,
arms and legs and any stretching or clipping of the outfit. Preserve the
winning ARMA, NIF, TRI and skeleton evidence from the approved profile. A
numerical RaceMenu readback or a verified photo archive can establish which
inputs accompanied the render. Visible geometry and the active asset winners
need their own checks.
