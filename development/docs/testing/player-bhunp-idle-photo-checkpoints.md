# SE BHUNP neutral and idle photography

Use a saved female player at weight 100 in QASmoke with BHUNP 3BBB Advanced
Ver 4 and the BHUNP–UNP preset. The expected equipped armor is
`00ArmorevgHinterlandPants1` from `evgHinterRanger - Adjustments.esp`.
Trace the actual winning body, pants, skeleton, NIF and TRI files in the
authorized MO2 profile. An independent inventory observation checks the worn
armor before and after each capture. Set only `femaleProfile` to `bhunp` in
the stock LP settings. The source co-save needs neutral conditions, no daily
load, no pending observations or commands and no clock offset.

Generate the two-capture subject with
`python -B development/src/test/python/build_bhunp_idle_photo_steps.py --fixture <descriptor> --output <new-file>`.
Pass `--framing calf` to generate the calibrated calf pair and
`--config <file>` to validate the two-photo budget before writing a scenario.
The descriptor contains `saveStem`, `essSha256` and `skseSha256` for the
owned pair. The scenario frames a full-body side view, captures the neutral
original with independent LP and RaceMenu witnesses, and restores camera and
HUD. It observes fourteen 24-hour native waits. The rested frame uses the same
comparison group, original image dimensions and actor. Retain the original
renderer events, the PNGs and their sidecars, and the complete run directory.

`collect_bhunp_idle_photo_attempt.py` reads the original run, pinned fixture
pair, reviewed portable, LP resources, matching Workbench and co-save
inspector. The collector checks the raw wait receipts and calendar between the
photographs, then replays the stock passive model from the saved LP state.
It compares the projected state and RaceMenu values with each camera bracket.
Pass `--help` for arguments. Inspect the visible contour and effective game
assets separately.

A measurable calf view needs higher native magnification than the standard
full-body frame. The calf pair uses the regional observer and two native
1920×1080 originals. The left calf and foot anchors must span at least
400 pixels and drift by at most 0.5 pixels. Use the full-body pair for context.

With the exact `1939278` portable, the collector runs the vendor
`verify-photo` command and binds its two frames and originals to the
same accepted LP steps, source lines and comparison group. That route
requires a passed terminal result, the strict capture provider and the
reviewed pose policy. The existing `2bf8edc` path accepts its full-body
declaration. Static checks do not exercise provider admission or live
photography. The collector reports visual and MO2 asset assessment as pending.
