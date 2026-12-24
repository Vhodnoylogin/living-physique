# Living Physique — Activity-Driven Body Morphs

Version 0.2.0.

Install as a separate mod. Requires runtime-matched SKSE, Address Library (VR
Address Library for VR), RaceMenu/SKEE and Microsoft Visual C++ x64 runtime.
Install the selected body and its own dependencies separately; build that body
and the clothing you use with Build Morphs enabled. Bodies and RaceMenu are not
bundled. Skyrim Legendary Edition is not supported.

Edit SKSE/Plugins/LivingPhysique/settings.json before playing: maleProfile defaults
to himbo, femaleProfile to 3ba. Alternatives are cbbe and bhunp. Plain UNP Renewal
has no verified morph TRI and is explicitly unavailable. Profiles contain
authored coefficients for whole-body mass, definition and optional reserve changes; actual equipped
presets, weight interpolation, outfits and first-person meshes still need checks.

Walking, running, sprinting, sneaking and swimming train regional condition from
observed movement. Successful melee/archery hits and blocked incoming hits add
training. Daily regional caps limit repetitive actions. After a grace period,
inactivity gradually reduces form below its starting level. This is condition,
not chronological aging. Gameplay-stat penalties are not applied.

The actors switches independently select the player (`player`), companions
(`companions`) and other NPCs (`otherNPCs`). The defaults enable the player.
Companions are living humanoids marked as player teammates by the game or
follower mod. The `otherNPCs` switch selects eligible NPCs outside that group.
For older settings that omit `otherNPCs`, `allNPCs: true` enables both NPC
groups. Other actors are discovered in the loaded high-process list.
Unseen NPCs accumulate activity only from actual observations.
Each actor retains its own condition and quotas. Changing cells does not reset
tracked progress. NPCs use the configured male/female body profiles too.

Calculations run on one background worker at below-normal priority. Default
computeDelaySeconds=2 batches work; npcIntervalSeconds=15 reduces ordinary NPC
sampling. Known companions and the player use tickSeconds. Ready morphs apply
later at morphIntervalSeconds, through a fair queue limited by maxApplyPerTick
(default2) and applyBudgetMilliseconds (default1). A single engine refresh can
exceed that budget. captureActorsPerTick and captureBudgetMilliseconds bound
observation passes. These are balancing controls, not a guaranteed frame cost.

Optional nutrition is off by default. In settings.json set nutrition.mode to
standalone (own food balance), survival (read Bethesda Survival Mode) or auto
(Survival when available/enabled, otherwise standalone). Normal consumed food
adds configurable abstract portions; elapsed game days consume reserves, and
activity has a separate energyPerUnit cost even after its muscle-growth quota.
Negative reserve causes visual depletion, positive reserve adds fat. Survival
hunger is read only; it replaces standalone basal hunger, with an approximate
low-hunger gate for surplus food. An enabled but unreadable Survival provider
suspends nutrition. This build uses equal configurable portions per food event,
not nutritional values per individual item. No calories or physiological accuracy
are claimed. See nutrition.md in the source for exact behavior and limitations.
Bethesda's hunger globals are used only for the player. For NPCs, standalone
works independently; auto uses standalone and survival is unavailable.

Movement is counted in real seconds; combat is counted in admitted hit/block
events. Skill levels, carried weight and armour weight do not modify training.
The default daily load cap is 1 per region. Positive regional activity preserves
form for one game day; further inactivity gradually reduces that region's form.
Sleep, waiting and travel advance Skyrim's calendar without granting exercise.
Growth and loss rates are editable balancing values, not physiological data.

The Morphbench companion uses manual virtual game days: submitting activity
adds workload at the current day, while its day/rest/repeat controls advance
time. Waiting with the page open does not change the body. Both matrices,
regional speeds and nutrition rules can be edited with a live scenario preview.
Export settings.json and each edited profile JSON to their named locations under
SKSE/Plugins/LivingPhysique, then use ReloadConfiguration or reload the game.
The report JSON is a workbench snapshot, not a replacement for settings.json. The full source
contract, including both matrices and worked examples, is
`development/docs/activity-matrix.md` in the source checkout.

RaceMenu stores this mod's contribution under `LivingPhysique.Morphs` and keeps
the actor's base weight. Existing saves keep their Living Physique condition.
The core runs without an ESP. The optional SkyUI MCM component uses
LivingPhysiqueMCM.esp and adds one Mode menu with three choices: Fitness only,
Fitness + Living Physique nutrition, or Fitness + Bethesda Survival hunger.
The last requires Bethesda Survival Mode already active. Your explicit menu
choice is saved with the game; before a selection, settings.json stays in control.
Without SkyUI, leave LivingPhysiqueMCM.esp disabled; the DLL and JSON settings
continue to work. RaceMenu's morph aggregation mode affects how
keys combine with your preset and other mods. Set enabled=false and reload the save
to remove this mod's contribution while retaining its saved condition. Individual
actor switches work the same way. Re-enabling rebases its clocks and grace so
disabled time is excluded; unloaded selected actors instead catch up elapsed
time when observed again. Back up saves
before removing a co-save-based development plugin.

A tracked human temporarily taking a nonhumanoid form pauses training and keeps
its human morph contributions available to consumers such as CLAW. Returning to
a supported human form resumes the saved condition and excludes the transformed
interval. This suspension survives save/load. Disabled scopes, death and an
unsupported selected profile still clear Living Physique's contributions.

If the compiled Papyrus API is present, integrations may call
LivingPhysique.SubmitActivity("smithing", 1.0) per actual craft, or define another
activity in settings. Smithing has no automatic detector in this version.
Use SubmitActivityFor(actor, "smithing", 1.0) for an actual NPC action;
GetConditionFor(actor, region), GetNutritionReserveFor(actor) and
GetNutritionSourceFor(actor) read its last calculated state. HasStateFor(actor)
distinguishes an untracked actor from neutral condition. None is rejected.
Actor switches still govern eligibility; integrations never enable a group.
Actual integration actions may be reported from paused crafting menus.
Submit only actions not already captured by the movement/hit adapters to avoid
double credit. A queued receipt waits on bounded calculation backpressure;
a blocked hit's defender and attacker receive credit together, once.
ReloadConfiguration() re-reads validated JSON; consult LivingPhysique.log for
errors. GetCondition(region) returns -1..1 for the six regions in the order arms,
shoulders, chest, core, back, legs. GetNutritionReserve() returns -1..1 and
GetNutritionSource() reports the selected source. IsReady() indicates an
initialized session. Queries return the last calculated snapshot; queued actions
may not appear yet. Settings reload is atomic; if a bounded selection barrier is
refused, the old settings remain active and the log explains the refusal.

