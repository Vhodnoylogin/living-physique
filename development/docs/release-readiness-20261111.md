# First-release readiness

Reviewed on 2026-11-13. Living Physique 0.2.0 has a first privately checked release
candidate for the scoped SE mechanism and MCM cases below. It remains unpublished.
The existing runtime-only packager produces a private installation
archive, including the native DLL, compiled Papyrus API, settings, four supported
profile files, required notices and user instructions. Supported authored morph
families are HIMBO, CBBE, 3BA and BHUNP. The explicitly unsupported UNP catalogue
entry remains a source input for the development workbench's disabled option and
configuration rejection tests. It is omitted from the runtime archive.
Body selection is global by sex. No body assets, source archive, compiler,
test scene or Morphbench plugin belongs in that runtime archive.

## Current private candidate

RC9 uses native03 DLL
`d531e6e9290ea26f882196f8e0369407b8f7e17659ee77a5f774e44f99cbd2fd`, built from
`bbdeaca5f916185bea464a0beb56f19309c7d32d`, and unchanged MCM03 ESP/API/MCM PEX.
Its two runtime-only alternatives are retained externally under
`Builds/living-physique-first-checked-rc9-20261113`:

- Core plus compiled API: 21 files, 489,716 bytes, archive SHA256
  `6187b52cb16b290432d505e0c519af495d07f7a5f3b782fa709a892481c62323`.
- Core plus optional MCM: 23 files, 492,117 bytes, archive SHA256
  `b48de3a39341e9c63a0ca0945fe30b2c243742915e33a3cccf20a8d9ea4f0116`.

Every ZIP member matches its declared input; CRC, exact allowlists, four supported
profiles, defaults and notice provenance passed independent closure checks.
Both alternatives contain the same core bytes. The MCM alternative adds only its
regular ESP and MCM PEX. No SDK, PDB, CLI, test/source archive, body/TRI, texture or
physics resources are included. Defaults remain player-only, training enabled and
nutrition off. The generic builder's conservative qualification text is retained
in its external manifests; the separate package qualification receipt records the
actual scope below. Packaging itself does not create a new game result.

The package source snapshot and user-guide fix belong to doc head
`281028488ed75cff0b2a06142eefa64e5f48f3e4`; UI test controller
`fafe851808a1e877a52d3ab8af94a914b8eb8c58` is separate from native build source.
The native source manifest is preserved unchanged. Both native and private WASM
compile the CLAW-owned Projection.h SHA256
`3004482a0bc1cd861f968678700650c1616666b78942fbf90352b5952a011790`.
That compiled library dependency does not require installing the CLAW mod.

## Actual native03 backend and MCM qualification

SE run `20261113-002110-1638e1` retained 124 checks/observations: 63 passed and
61 observed. Backend mode APIs, invalid-mode refusal, real food credit and positive
and negative signed projection passed with the actual pinned native/WASM oracle
and original float32-getter tolerances. Owned exact-zero removal, foreign keys and
the retained ordinary morph-name checks remain in the source-accounted flow.
Test-rate/clock overrides make this mechanism evidence, not default-pacing balance.
The same-wolf case observed external actor-owned human morph source changes mapped
to changed CLAW wolf outputs, with first matches at 1.468s and 0.110s. Source keys
survived human return and only the test writer's key was removed. LP's separate
nonhumanoid pause policy was checked; no special LP-to-CLAW integration or hidden
human model is implied. These timings are witnesses, not an exact two-second SLA.

That run remains overall FAILED because its test rejected integral GFx modIndex
1.0. Its successor `20261113-012723-d66c09` remains FAILED after real registration,
the Mode row, three-choice dialog and first mode 0 selection: the test rejected
actual SkyUI 6.11 DIALOG state 8.0 using an older source enum. Both test-only boundaries
were repaired with old pinned source bytes retained; no DLL or PEX changed.

The full independent MCM continuation `20261113-020609-c8ae6d` PASSED. Natural
registration used the real widget without a synthetic event. Actual user-flow
choices 0, 1, 2, 1 each produced the native applied value and exact visible label.
Confirmed choice 1 was saved, native mode 0 applied, and owned load restored native mode 1
and visible "Fitness + Living Physique nutrition" without reselection. Cleanup
restored mode 0. Normal owned menu exit returned 0; all 333 original files, 32 profiles
and 193 Session snapshots restored, and the ten-file owned clone was contained and
archived. All 1,653 frozen paths remain exact through the ten archive relocations.
The current native03 qualification series retains four physical starts, including
its pre-subject abort and failed tests; none is relabelled or erased.

This aggregate closes the scoped backend/MCM gate for the private RC. It does not
qualify active Bethesda Survival hunger timing, broad player/NPC behavior, female
outfits, visual quality, physics or AE/VR execution. Actual screenshots and root
review are still required before the planned handoff to the originating LP chat.

## Retained RC8 development candidate

RC8 was prepared locally with the two-layer S-response profiles and optional
three-mode MCM. Its universal native DLL is
`d77b41777ab96330e661be3e76824b56ada4d0c78b36699340c8d88b8091b97b`;
the runtime-only archive is
`2e4faabcebd15a6c245cd10a47f09111347d307df0f71bc137ac1c551947ea7b`
(488,125 bytes, 23 members). Native/WASM numerical checks passed. The optional
MCM03 scripts confirm the applied mode before saving a selection. The archive
remained unqualified for its new game cases; its immutable result is not promoted
by the separate native03/MCM evidence above.
Its immutable user guide is superseded in source to clarify disabling the optional
ESP without SkyUI. A future package must include that clarification.

Attempt `20261112-202722-aedaf8` completed its retained 120 joint checks and the
postrun numerical comparisons, then failed on the Papyrus enum representation
`Unavailable` versus an expected `unavailable`. Mode selections applied, but
S-response, food and MCM cases were not reached. Keep that result failed; future
checks use an explicit case-insensitive enum predicate with raw values retained.
Native03 later added the observed/notified form-event fence and LPINv2 receipt
provenance. Its pure codec/queue tests cover delayed-origin rejection and valid
restored receipt handling; they do not prove every engine event timing in game.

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

- The native03 SE/AE/VR CommonLib target builds. Eight CTest suites pass, including
  exact-zero SKEE write policy, temporary form eligibility and actual Deferred
  pause, denied training, checkpoint roundtrip, LPINv2 form-origin invalidation
  and restored projection. The retained 256-request/16,384-output legacy oracle
  has no response-byte differences. Compile targets are not AE/VR game evidence.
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
future features. The optional MCM's scoped SE selection/save-load case passed as
recorded above; enabled Survival timing remains separate. Smithing uses the explicit Papyrus integration
API. Plain UNP Renewal remains unsupported until suitable morph inputs exist.
The first release can document those boundaries without adding these features.

## Publication state

The root operator inspected Nexus draft 198750 on 2026-11-11: Unpublished,
Gameplay, version 0.2.0 and zero uploaded files. Its existing description already
covered four bodies, six regions, player by default and optional NPC/nutrition
processing. This is delegated browser evidence; the local package audit did not
independently access Nexus. Storage access was blocked and no upload is claimed.

Canonical draft description, changelog, short file text and publication steps
are under `development/src/main/resources/publication/nexus/0.2.0`. No public release is
authorized by this first-release preparation task. Private RC9 supersedes RC8
with the native03 form-event fence and the separately checked mechanism/MCM scope;
RC7 retains its own shared-evaluator/name-validation evidence. The older RC4 DLL
also predates the exact-zero and form-suspension fixes.
Publish released sources on `main`, verify draft inputs and apply the canonical
texts before an eventual owner-authorized publication. The current checkout has
no remote; source publication is a remaining delivery step, not an accomplished
fact.

Public distribution is explicitly blocked pending the owner's own-source licence
and matching source-delivery decision. Current NOTICES selects no licence grant
for the product's own source and describes its CommonLib source closure as local.
No repository URL or source-publication claim is invented. A separate private
developer handoff may preserve local Git history and the pinned shared header;
it belongs outside the runtime archives and is not itself public source delivery.
The offline Nexus description and before/after screenshot work are separate
pending handoff items. Do not send the original LP chat a completed delivery until
root reviews those results and explicitly authorizes that handoff.
