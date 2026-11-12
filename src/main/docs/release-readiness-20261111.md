# First-release readiness

Reviewed on 2026-11-12. Living Physique 0.2.0 remains an unpublished development
candidate. The existing runtime-only packager produces a private installation
archive, including the native DLL, compiled Papyrus API, settings, four supported
profile files, required notices and user instructions. Supported authored morph
families are HIMBO, CBBE, 3BA and BHUNP. The explicitly unsupported UNP catalogue
entry remains a source input for the development workbench's disabled option and
configuration rejection tests. It is omitted from the runtime archive.
Body selection is global by sex. No body assets, source archive, compiler,
test scene or Morphbench plugin belongs in that runtime archive.

## Current private candidate

RC8 is prepared locally with the two-layer S-response profiles and optional
three-mode MCM. Its universal native DLL is
`d77b41777ab96330e661be3e76824b56ada4d0c78b36699340c8d88b8091b97b`;
the runtime-only archive is
`2e4faabcebd15a6c245cd10a47f09111347d307df0f71bc137ac1c551947ea7b`
(488,125 bytes, 23 members). Native/WASM numerical checks passed. The optional
MCM03 scripts confirm the applied mode before saving a selection. The archive
remains unqualified for its new game cases; it is not a checked first-release RC.
Its immutable user guide is superseded in source to clarify disabling the optional
ESP without SkyUI. A future package must include that clarification.

Attempt `20261112-202722-aedaf8` completed its retained 120 joint checks and the
postrun numerical comparisons, then failed on the Papyrus enum representation
`Unavailable` versus an expected `unavailable`. Mode selections applied, but
S-response, food and MCM cases were not reached. Keep that result failed; future
checks use an explicit case-insensitive enum predicate with raw values retained.
Delayed raw events crossing notified/observed form changes are also under review.
Do not hand LP back until those known boundaries and the first RC are checked.

## Retained RC7 acceptance

RC7 uses the native DLL from source `3cfc8c89149dccbf1a6099f6cbf312c43a455c32`,
SHA256 `04e1640d128ef859082d041400dac0222407d74fe1d299939e94345e39ceb258`.
Its numerical projection compiles the same pinned, domain-neutral evaluator as
CLAW. Profile validation rejects duplicate definitions of one RaceMenu morph
under different letter case; valid authored spellings and coefficients are
unchanged. Six offline suites passed, and all 16,384 outputs from 256 retained
requests kept their exact earlier JSONL response bytes.

SE run `20261112-162527-512364` qualified this exact DLL alongside CLAW's current
minimal native cut. All 120 assertions/observations completed, including positive,
small and exact-zero owned morph contributions, foreign-key preservation,
human/wolf transitions and save/load. The native case-variant checks establish
provider-compatible morph identity; they do not establish runtime rejection of
an invalid profile file. That rejection is covered by the actual offline parser
and core tests. The game closed normally and the test environment was restored.

The unchanged compiled Papyrus API and other runtime payloads retain RC6's
source/accounting checks. RC7 is a private runtime-only archive under
`Builds/living-physique-first-release-rc7-20261112`; it is not a public release
or proof of the remaining gameplay and AE/VR boundaries listed below. Raw
native, workbench and game receipts remain in the dated external build packets.

## Current evidence

- The native SE/AE/VR CommonLib target builds. Six CTest suites pass, including
  exact-zero SKEE write policy, temporary form eligibility and actual Deferred
  pause, denied training, checkpoint roundtrip and restored projection.
- The LP Morphbench plugin compiles the same portable source and pinned CLAW
  Projection.h. Its latest measured 1,225 native and 1,225 WASM requests matched
  exactly. Four body families passed actual Chromium/public-SDK deformation,
  unchanged baseline, state roundtrip and detraining checks. Twelve editor checks
  passed, including immediate matrix updates and native configuration export.
- Earlier SE stock player-only locomotion and explicit NPC API scenarios
  established regional development, owned SKEE writes, an unchanged control,
  foreign key preservation and save/load. Their manifests retain the earlier DLL
  identity, so they are inherited feature evidence rather than an exact-package
  retest of the current build.
- Previously qualified RC6 DLL SHA256
  `2f7da01df92d7342dd5722c031b6f76ce975f055c5564e654b0f860fadb5e8b1`
  passed SE run `20261111-161842-ee13ea`. The owned ArmsBiceps contribution
  decreased from `0.0035000001080334187` through `0.0014960457338020205` to zero.
  Its own key was absent at zero, while the independent provider key remained
  at `0.4000000059604645`. The run passed and restoration completed.
- The same DLL passed joint run `20261111-161116-c5bff9`. A human contribution
  `0.0035000001080334187` remained readable in wolf form and after save/load.
  Returning to human form restored condition `0.017500000074505806` and the same
  owned contribution. The foreign contribution survived. Five resulting CLAW
  morph values matched its actual Morphbench WASM exactly. The run passed and
  restoration completed.
- The same DLL passed three isolated SE stock-settings scenarios. Unarmed
  combat `20261111-174511-055c3c` delivered real damage (target health
  `10000 -> 9952`), automatic attacker arm training and an owned SKEE write;
  the restrained target received no arm training from incoming unblocked hits.
- Eligibility run `20261111-174754-fdad71` rejected missing actors and the
  disabled player scope. Scripted movement gave no leg/core training. A human
  smithing action produced ArmsBiceps `0.0226159133`; a queued action in wolf
  form did not increase condition or remove that human source contribution.
- Nutrition run `20261111-175015-ad752e` reached the stock daily muscle cap
  `0.1130795628`. Further exercise left condition capped while reserve changed
  `-0.4761904776 -> -0.9523809552`. An actually consumed apple raised reserve
  to `-0.9285714030`; an actually consumed healing potion gave no reserve credit.
  The independent actor's reserve stayed zero. Both consumables left inventory.
  Standalone nutrition was enabled only in this task-owned test overlay.
- All three final cases completed collection, restored their environment and
  closed the exact owned game normally with exit code zero. Original profile,
  manager INI and DLL hashes remained unchanged. Their 155 steps include
  72 passed assertion-bearing steps and 83 retained observations. This is
  technical SE coverage on two fresh HIMBO actors, not AE/VR or outfit coverage.

Raw records reside under the workspace Builds directories
`living-physique-first-release`, `living-physique-zero-fix-20261111` and
`claw-lp-repair-20261111` and
`living-physique-live-preparation-v2-20261111`. The latter's
`batch-acceptance.json` pins all three reports and retains six startup attempts,
five physical game starts and local startup/fixture defect records. The failed
attempts are not overwritten or counted as feature acceptance. A private package readiness manifest records their
hashes. These directories remain external to source Git.

## Remaining qualification

The following behavior needs actual game scenarios before broad acceptance
claims. Its implemented numerical and queue contracts already have offline
coverage.

- Armed melee, power attack, archery and block delivery; mounted, airborne and
  paused locomotion-mode controls. Unarmed hits and scripted displacement now
  have the focused actual-game controls above.
- Consumed food in inventory menus and enabled Bethesda Survival timing. NPC
  standalone food/potion classification and post-cap exercise expenditure now
  have the focused actual-game controls above.
- Companion frameworks, large NPC discovery, streaming/deletion and reference
  recycling, scope changes and rapid profile/configuration transitions.
- Female CBBE/3BA/BHUNP equipped-body and outfit behavior. The actual runtime
  cases above use HIMBO and a focused regression profile. Morphbench tests
  establish deformation of the exact external fixed-NIF fixtures.
- Skyrim AE and VR execution, first-person views and room-scale movement.

Automatic smithing completion and an actor-specific body-family resolver remain
future features. The optional MCM is implemented and compiled; game checks remain. Smithing currently uses the explicit Papyrus integration
API. Plain UNP Renewal remains unsupported until suitable morph inputs exist.
The first release can document those boundaries without adding these features.

## Publication state

The root operator inspected Nexus draft 198750 on 2026-11-11: Unpublished,
Gameplay, version 0.2.0 and zero uploaded files. Its existing description already
covered four bodies, six regions, player by default and optional NPC/nutrition
processing. This is delegated browser evidence; the local package audit did not
independently access Nexus. Storage access was blocked and no upload is claimed.

Canonical draft description, changelog, short file text and publication steps
are under `src/main/resources/publication/nexus/0.2.0`. No public release is
authorized by this first-release preparation task. RC7 supersedes RC6 with the
shared evaluator and provider-name validation changes above; the older RC4 DLL
also predates the exact-zero and form-suspension fixes.
Publish released sources on `main`, verify draft inputs and apply the canonical
texts before an eventual owner-authorized publication. The current checkout has
no remote; source publication is a remaining delivery step, not an accomplished
fact.
