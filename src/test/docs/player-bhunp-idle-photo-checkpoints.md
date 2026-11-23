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
`python -B src/test/python/build_bhunp_idle_photo_steps.py --fixture <descriptor> --output <new-file>`.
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
full-body frame. The 2bf8edc photographic action accepts only the full-body
policy. Its strict provider event check also requires a capture field absent
from the current DevBench 1.39 SE combined module. Keep the original
full-body image for context and qualify the native calf close-up separately.
The static scenario check exercises neither provider admission nor live
photography.
