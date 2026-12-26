# Optional three-choice SkyUI menu

LivingPhysiqueMCM is an optional regular ESP and authored PEX component. It has
one start-game-enabled quest, one vanilla player alias using SkyUI's existing
SKI_PlayerLoadGameAlias, one page, and one three-choice menu:

1. Fitness only: nutrition mode off.
2. Fitness + Living Physique nutrition: standalone.
3. Fitness + Bethesda Survival hunger: survival.

Other numeric/activity/actor settings remain unchanged. The native DLL and JSON
configuration work without SkyUI or this component. The menu component requires
SkyUI's runtime scripts; leave its ESP disabled when SkyUI is absent. Its plugin
has only Skyrim.esm as a master and no ESM/ESL flag. No VR ESL support dependency
is introduced. Compilation and record checks do not qualify an SE/AE/VR menu.

For the December 0.2.0 packages, see the [release report](release-0.2.0.md).
The following run describes the earlier November pair.

The MCM03 component and native03 DLL passed the scoped SE1.7.104 user
flow in `20261113-020609-c8ae6d`: natural widget registration, real choices
0, 1, 2, 1 with applied native values and visible labels, then confirmed choice 1
save, native mode 0, owned load and restored native mode 1/visible label without
reselection. Cleanup restored mode 0 and the owned game exited normally. Earlier failed test
attempts remain failed. This is menu/persistence evidence, not active Survival
hunger timing, physiological balance, or AE/VR acceptance. See
[release readiness](release-readiness-20261111.md) for the private package pins.

The native DLL stores an applied explicit choice in the per-save LPNM record.
It applies that mode before the first safe game task admits observations or
advances restored actor state. A new game uses the current JSON configuration.
Successful JSON reload clears the choice and stores file authority for future
loads. Other settings continue to come from JSON. A failed reload preserves the
applied mode and its authority.

The menu still reads the applied mode after an ordinary selection and displays
the result. Its old confirmed value and sentinel remain available for migration.
OnGameReload queues a separate legacy restoration request, which the native game
task accepts only in the same world and while the loaded save has no native
mode record. Saving such a world before migration preserves the record's absence.
An explicit native selection or successful file reload supersedes a pending
legacy request. Stale confirmations are invalidated on another request or load.
Page refresh occurs only while the menu is open.
Legacy JSON auto remains accepted and API-readable as 3. Its label is Automatic.
the three-choice list only highlights its current effective source until the
user makes a selection. Automatic is not a fourth menu option.

GetNutritionMode reads the mutex-protected current configuration. SetNutritionMode
accepts only 0..2, returns queue admission without waiting, and captures the
current session epoch. Its game task checks the epoch, copies the immutable
configuration, changes only nutrition.mode, then reuses the existing configuration
replacement, time boundary and projection token path. An equal explicit choice
records its authority without adding a time boundary. JSON reload
uses that same existing replacement body. Earlier accepted actions retain their
rules, and old result tokens cannot publish against the new configuration.
GetNutritionMode is applied readback; a true setter result means queued, not a
synchronous game-thread acknowledgement. No VM thread accesses actors or SKEE.

Fitness continues under the existing enabled/actor selection rules. Off hides
nutrition contributions and preserves reserve. Standalone selects only LP's
reserve balance. Survival selects only the verified official hunger adapter and
does not silently fall back, change Bethesda's mode, or write its globals. The
four existing local form IDs/editor IDs, normalization, held-sample timing,
food-surplus approximation and exercise reserve cost are unchanged; see
[nutrition.md](nutrition.md). The selector adds no second hunger simulation.

Build the optional component with the existing build.py mcm command. Supply
external papyrusCompiler/papyrusFlags/imports, skyuiHeaders and spriggit in ignored
build.local.json. The two SkyUI public interface files are hash-pinned in
development/src/main/dependencies/skyui-mcm-sdk.json to official source revision
835428728e2305865e220fdfc99d791434955eb1. They are external compile-time interfaces,
not copied implementation or redistributed files. Official primary sources:
[MCM API](https://github.com/schlangster/skyui/wiki/MCM-API-Reference),
[public interfaces](https://github.com/schlangster/skyui/tree/835428728e2305865e220fdfc99d791434955eb1/dist/Data/Scripts/Headers),
[reload alias](https://github.com/schlangster/skyui/blob/835428728e2305865e220fdfc99d791434955eb1/dist/Data/Scripts/Source/SKI_PlayerLoadGameAlias.psc).

```text
python development/tools/build.py mcm --build-dir <external-build>
```

This emits mcm/LivingPhysiqueMCM.esp and mcm/Scripts/LivingPhysique.pex plus
LivingPhysiqueMCM.pex, without installing or launching anything. Spriggit0.41
builds the source-authored YAML records. Existing core-only Papyrus compilation
does not require SkyUI interfaces. To include all three matching files,
use `package.py --mcm-dir <external-build>/mcm`. The Core package omits the menu. No SkyUI
PEX, interface header, source PSC, compiler or plugin record source is packaged.
