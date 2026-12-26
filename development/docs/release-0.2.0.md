# Living Physique 0.2.0 for Skyrim Special Edition

Prepared 26 December 2026. Local release kit. The November RC6 and RC7 builds
had different inputs. Their tests do not qualify the files below.

## Files

| Download | Install location | SHA-256 |
| --- | --- | --- |
| LivingPhysique-0.2.0-SE-Core.zip | Game mod manager | `0c37fb09965fd87ab4bbc54328cca579ed067b1f2be15f6ba556d9cdcc1f943d` |
| LivingPhysique-0.2.0-SE-With-MCM.zip | Game mod manager, instead of Core | `110b14ef39026c9178b824b3fd9c43bc595ec5173f092361d88ea20c9c89fa5f` |
| LivingPhysique-Morphbench-0.2.0.zip | Morphbench add-ons | `5da4d64d7897687fbafc692d06f3b2e6ae882bafe313a6a03ac09b9c7481f582` |

The 24 Core files match the corresponding With MCM members byte for byte.
The two additional files are LivingPhysiqueMCM.esp and its quest script.
Both use LivingPhysique.dll SHA-256
`63d64d3d83b02a79814108ba4c4de67a2d8893aaa74952700e7af264664efc8a`.
Install one game archive. Its [player guide](../src/main/resources/USER.md)
describes prerequisites, configuration and save handling.
The [Russian guide](guide.ru.md) is also supplied separately.

## What ran in Skyrim

SE 1.7.104.0 on Windows x64 with SKSE 2.3.1, Address Library, RaceMenu NG
(skee64 0.5.0.0), a matching HIMBO NeverNude body and TRI, and SkyUI for
the menu tests. All runs used separate test saves. Checked runtime paths
were matched to the DLL, JSON, compiled API and, where applicable, both
menu files in the archives. A test-only Papyrus probe supplied readbacks.
The mod needs neither this probe nor the test tools.

| Run | Evidence |
| --- | --- |
| `20261226-115342-4778a2` | Core. A scripted 600-second swim raised arm and leg condition to 0.113080. RaceMenu reported 0.035469 for the owned ArmsFore key. The value survived reload. A separate test key stayed at 0.072 until its own removal. |
| `20261226-115647-69791c` | Menu component registration, choice and readback. No dedicated capture provider was available. |
| `20261226-120231-aa7f27` | Installed full archive. SkyUI registered the mod. The three option strings and native choices 0, 1, 2 and 1 matched. After loading, the saved mode was 1. A final selection restored fitness only. |
| `20261226-121446-577953` | Six actual apple consumption events raised reserve to 0.142762 and the RaceMenu Chubby contribution to 0.005532. Reload retained 0.142547. An 8,000-second simulated exercise request reduced reserve to −0.009907. Arm condition remained at the one-day cap. |
| `20261226-122807-da40dc` | A 3.2-second forward input moved the player about 793 game units. Leg condition changed from zero to 0.001155 and survived reload. Arms remained neutral. This test did not submit an exercise request. |
| `20261226-125832-25e329` | SkyUI opened through the Journal and displayed all three options. The same player was recorded at baseline, after 30 days of exercise and after 60 further days of rest in QASmoke. The run passed 183 checks and recorded 26 observations. |

For the last run, the [test clock](../src/test/papyrus/LPReleaseClock.psc)
temporarily raised the timescale from 20 to 28,800 during each step and
returned it to 20. Game days read 0.3434, 30.3652 and 90.3706. The probe
called `SubmitActivity` for 600 seconds of swimming per day for 30 days.
The character remained in the test room. No exercise was submitted during
the next 60 days. Nutrition was off. Arm condition measured 0.965869 at
day 30 and −0.746276 at day 90. RaceMenu's `ArmsFore` contribution went
from zero to 0.994846 and then −0.457573. The actor's base weight stayed
at 100. The readings are observations near the captures. Script calls,
animations and capture frames are asynchronous.

For each angle, camera position, yaw, pitch and 80° field of view matched
across the three stages. The nine character frames and two SkyUI frames
come from the same process. The English menu was visible on a Russian
installation. The release kit includes the unmodified window images and
their hashes separately from the publication layouts. A second offline
viewer compares the original Skyrim frames directly and displays the
measured RaceMenu contributions beside them.

All credited runs ended normally, preserved original saves and closed their
launch notices. The first five used Skyrim Autotest 0.5.0, DevBench 1.43.0
and the common Launch Queue. The later calendar and media work used Autotest
0.5.1. The test configuration includes extra inspection tools. The runtime
ZIP does not install an observer, a clock controller or a test profile.

### Limits and earlier attempts

The tests distinguish in-engine movement and consumption from exercise
reported by script. They cover the observed SKSE inputs. Other game
versions, VR, official Survival hunger over time, complete combat and
follower coverage, all clothing or physics combinations, and long-term
progression balance remain outside the demonstrated scope.

Early attempts encountered missing observer capabilities and an incomplete
fixture load. The successful scripts use a disposable save and an explicit
confirmation for its known achievements notice. A direct change to the
game-days variable and the reply to a calendar jump both proved transient
across frames. One engine wait timed out and the runner stopped that attempt.
The first Journal tutorial also obscured an early screenshot. None of these
attempts count as a pass. The kit’s private verification report lists them.

In run `20261226-122221-1bcbfc`, native screenshot numbering collided with
three existing files in the Skyrim directory. All three were recovered from
that run’s backups and checked against their original SHA-256 values.
The game tree and Root Builder data matched their inventories before and
after recovery. The runner confirmed unchanged saves and the notice was
closed after restoration. That run remains failed. Later photos used a
separate output directory and Windows Graphics Capture scoped to the test
game process and its creation time.

## Native build and editor

- The [source companion build](build.md) uses MSVC 19.51, Ninja, an external
  SKEE header and the included source inputs for CommonLibSSE-NG, OpenVR and
  six CMake dependencies. The three CLAW projection inputs match
  [the manifest](../src/main/dependencies/projection-source.json).
  Interface v1 is local work based on CLAW `9ed12c0`. It is identified by
  its three digests. CLAW is unnecessary at runtime.
- A clean build in a separate directory reproduced the tested DLL,
  LivingPhysiqueMCM.esp and the complete Morphbench ZIP byte for byte.
  Both native builds passed 18 CTest cases. Each Python suite passed 292
  tests. Another 43 cases needed optional archived builds and fixtures and
  were skipped. The menu component and script metadata checks ran.
- The Papyrus compiler changed table order across three builds. The game
  archives use the tested PEX files. After `PapyrusAssembler -D`, the
  [listing comparison](../src/test/python/compare_pex_listings.py) agreed
  on all 18 API and 16 menu functions after sorting declarations and
  normalizing the assembler's label numbers. Whole game ZIPs should not
  be assumed byte-reproducible from newly compiled scripts.
- The [editor](../morphbench-plugin/README.md) pins 17 shared source files,
  the projection inputs and 46 JSON headers. For 34 cases the native and
  Emscripten 6.0.13 builds answered 1,257 requests each. The 185,812
  assertions found no numerical difference. The preview boundary checks
  passed 20 cases and 894 assertions. Host rollback and the two-view
  batch path were exercised.
- In isolated Morphbench 0.11.0 RC2 with SDK v1 the actual plug-in frame
  loaded all four test bodies. Browser checks covered wrong-body handling,
  geometry export, main model isolation, time controls, sequences and
  import/export. The 17 editor interactions passed with the batch-aware
  harness. An earlier check watched only individual writes and missed a
  valid paired call.

## Gallery

The [capture recipe](../tools/gallery/README.md) describes 192 original
Morphbench frames from 48 numerical snapshots. The training comparison
covers weights 0 and 100 on HIMBO 5.8, CBBE 2.0.3, CBBE 3BA 2.48 and
BHUNP 3.34. The other two sets compare separate exercise and food schedules.
A neutral, trained and rested triplet shares camera and scale. The offline
viewer supports four angles and a draggable comparison. Its 64 combinations
and page layout were checked in Chromium.

The 3BA NeverNude calibration reduced three positive endpoints after
diagnostics found reversed normals on the garment. The final preview
capture checks found no new degenerate faces or opposed normals in these
examples. A separate sampled check against linear TRI deltas found no
reversals on a three-level grid across seven channels at both weight
endpoints. This geometric check is approximate. A different preset,
clothing, pose, skinning or physics can change the result.
