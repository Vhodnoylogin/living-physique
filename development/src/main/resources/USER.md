# Living Physique 0.2.0

Living Physique changes your character's shape through exercise, rest and
optional nutrition. Running trains the legs most. Melee hits build the upper
body. Swimming works all six regions. Changes are visual. Your stats and the
actor's base weight stay the same.

## Install one game archive

1. Back up your saves, including their matching SKSE co-saves. Install SKSE,
   Address Library, RaceMenu with BodyMorph enabled and the Microsoft Visual
   C++ x64 runtime for your Skyrim installation. Match every SKSE plugin to
   your game version. The release test target is Skyrim SE 1.7.104 on Windows.
   Original 32-bit Skyrim is unsupported.
2. Install the body you use and its requirements. In BodySlide enable **Build
   Morphs** and build the body and outfits for your preset. Keep the generated
   NIF and matching TRI together in the winning mod. Living Physique supplies
   profiles for HIMBO, CBBE, CBBE 3BA and BHUNP. Vanilla bodies and plain UNP
   Renewal have no supported profile.
3. Install **Core** as a separate mod in MO2 or Vortex. If you use SkyUI and
   want the in-game menu, install **With MCM** instead. That archive includes
   Core and adds `LivingPhysiqueMCM.esp` and its menu script. Enable the regular
   ESP after SkyUI. Core has no ESP. Neither package requires CLAW or Morphbench.
4. Edit `SKSE/Plugins/LivingPhysique/settings.json` in your mod. Use `himbo`
   for `maleProfile`. Set `femaleProfile` to `3ba` (default), `cbbe` or `bhunp`
   to match your installed body. These are global selections by sex. For custom
   settings, put the edited JSON in a higher-priority mod so it survives updates.
5. Start Skyrim through SKSE. Use a third-person view and compare the same
   clothing and pose after several game days of activity. Effects start small.
   There is no instant muscle slider or stat bonus.

## What changes

Walking, running, sprinting, sneaking and swimming count real seconds of
observed movement. Successful melee and archery hits and blocked incoming
hits add training. Skill, armour and carried weight do not multiply it.
The six regions are arms, shoulders, chest, core, back and legs. Each has a
daily load limit of 1 by default. After the last positive activity each region
has one game day of grace. Longer inactivity can lower it below the starting
shape. Waiting, sleeping and fast travel advance game time without granting
exercise. This system models condition, independent of character age.

The `actors` switches `player`, `companions` and `otherNPCs` are independent.
Initially only `player` is on. Companions are eligible living humanoids marked
as player teammates by the game or a follower mod. Other eligible NPCs belong
to `otherNPCs`. Legacy `allNPCs: true` enables both groups when `otherNPCs` is
absent. NPCs are discovered among loaded high-process actors. Each keeps
individual progress and quotas across cells. An unloaded actor can lose form
over time. No unseen exercise or meals are invented.

## Nutrition and SkyUI

The default `nutrition.mode` is `off`. With the optional menu, open **Mod
Configuration → Living Physique → General → Mode** after SkyUI registers it.

| Choice | JSON mode | Effect |
| --- | --- | --- |
| Fitness only | `off` | Exercise and detraining only |
| Fitness + Living Physique nutrition | `standalone` | Food, exercise and elapsed time change reserves |
| Fitness + Bethesda Survival hunger | `survival` | Reads official Survival Mode hunger for the player |

A manual menu choice belongs to the save and overrides the JSON mode.
A successful `ReloadConfiguration()` returns control to the file. Changing
unrelated JSON and loading the same save keeps an explicit menu choice.

Standalone starts with three portions per day for maintenance, before
exercise. Ordinary food adds one abstract portion per consumption event.
Ordinary potions do not count. Activity still spends energy after reaching a
daily training limit. A negative reserve gives a leaner appearance and a
positive reserve adds body fat. Portions are game balance values, independent
of food type. Disabled or unavailable nutrition hides its visual contribution
and retains the reserve.

Turn on Bethesda Survival Mode separately before selecting its hunger option.
Living Physique reads official hunger without writing to it. This replaces
standalone maintenance and uses a low-hunger threshold for surplus food. The
JSON-only `auto` mode prefers active Survival and otherwise uses standalone.
An active but unreadable provider suspends nutrition. For NPCs, `auto` uses
standalone and `survival` is unavailable. Third-party survival overhauls have
no automatic integration.

## If the shape does not change

- Check `LivingPhysique.log` in the SKSE log folder. Look for `RaceMenu
  BodyMorph v4/v5 connected` and `Deferred simulation ready`. If the first
  line is absent, check the runtime versions and the winning RaceMenu files.
- If only some outfits respond, check their BodySlide build, TRI references
  and mod priority. A first-person mesh may differ from the third-person body.
  Different presets and outfits can produce different shapes or clipping.
- Check `enabled`, the actor switches and the exact profile names. Invalid
  JSON is reported in the log. The contribution uses the RaceMenu key
  `LivingPhysique.Morphs`. Other keys remain separate. RaceMenu aggregation
  settings influence the combined shape.
- Allow time for sampling, calculation and application while unpaused.
  The default `tickSeconds` is 1 for the player and known companions.
  `npcIntervalSeconds` is 15. A below-normal-priority worker uses
  `computeDelaySeconds` of 2. `morphIntervalSeconds` is 5. The fair queue
  applies up to `maxApplyPerTick` (2) with `applyBudgetMilliseconds` (1).
  `captureActorsPerTick` and `captureBudgetMilliseconds` limit sampling.
  A single engine refresh can exceed the budget.

## Saves and switching profiles

Back up the save and co-save before upgrading or removing mods. Keep a copy
of custom JSON. Replace the old distribution as a unit and merge changes into
the new defaults. To clear this mod's visual contribution, set `enabled` to
`false`, load the save with the plugin still installed and let the affected
actors load. Check the result before making a separate save. Disabling an actor
scope works the same way. Tracked condition is retained, and re-enabling a scope
excludes the disabled interval. Avoid removing an active quest plugin mid-save.

A tracked humanoid temporarily in a nonhumanoid form pauses training and keeps
human morph contributions available to consumers such as CLAW. Returning to
a supported form resumes the saved condition and excludes the transformed
interval, including across save/load. Disabled scopes, death and an unsupported
selected profile clear Living Physique's contributions.

## Optional Morphbench editor

Import the separate add-on ZIP into Morphbench. Open a compatible mesh with
matching morph data. The editor uses manual virtual days. Activity adds
workload at the current day, and the day, rest and repeat controls advance
time. Both matrices, regional speeds and nutrition rules are editable. Export
`settings.json` and each edited profile to their respective locations under
`SKSE/Plugins/LivingPhysique/` and `profiles/`. Keep a backup. The editor report
is a workbench snapshot. Only settings and profile JSON are game inputs.
Restart Skyrim or call `ReloadConfiguration()`. The source guide at
`development/docs/activity-matrix.md` includes worked examples.

## Integration API

Both archives include the Papyrus API. Integrations may call
LivingPhysique.SubmitActivity("smithing", 1.0) per actual craft, or define another
activity in settings. Smithing has no automatic detector in this version.
Use SubmitActivityFor(actor, "smithing", 1.0) for an actual NPC action;
GetConditionFor(actor, region), GetNutritionReserveFor(actor) and
GetNutritionSourceFor(actor) read its last calculated state. HasStateFor(actor)
distinguishes an untracked actor from neutral condition. None is rejected.
Actor switches still govern eligibility. Integrations never enable a group.
Actual integration actions may be reported from paused crafting menus.
Submit only actions not already captured by the movement/hit adapters to avoid
double credit. A queued receipt waits on bounded calculation backpressure;
a blocked hit's defender and attacker receive credit together, once.
ReloadConfiguration() re-reads validated JSON. Consult LivingPhysique.log for
errors. GetCondition(region) returns -1..1 for the six regions in the order arms,
shoulders, chest, core, back, legs. GetNutritionReserve() returns -1..1 and
GetNutritionSource() reports the selected source. IsReady() indicates an
initialized session. Queries return the last calculated snapshot. Queued actions
may not appear yet. Settings reload is atomic. If a bounded selection barrier is
refused, the old settings remain active and the log explains the refusal.

