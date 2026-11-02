# Living Physique — Activity-Driven Body Morphs

Development candidate 0.1.0. Initial static Morphbench calibration on four exact
high-weight body fixtures; Skyrim runtime qualification remains outstanding.

Install as a separate mod. Requires runtime-matched SKSE, Address Library (VR
Address Library for VR), RaceMenu/SKEE and Microsoft Visual C++ x64 runtime.
Install the selected body and its own dependencies separately; build that body
and the clothing you use with Build Morphs enabled. Bodies and RaceMenu are not
bundled. Skyrim Legendary Edition is not supported.

Edit SKSE/Plugins/LivingPhysique/settings.json before playing: maleProfile defaults
to himbo, femaleProfile to 3ba. Alternatives are cbbe and bhunp. Plain UNP Renewal
has no verified morph TRI and is explicitly unavailable. Profiles contain
authored coefficients for restrained muscle mass and definition; actual equipped
presets, weight interpolation, outfits and first-person meshes still need checks.

Walking, running, sprinting, sneaking and swimming train regional condition from
observed movement. Successful melee/archery hits and blocked incoming hits add
training. Daily regional caps limit repetitive actions. After a grace period,
inactivity gradually reduces form below its starting level. This is condition,
not chronological aging. No NPC, diet or gameplay-stat penalties are applied.

Movement is counted in real seconds; combat is counted in admitted hit/block
events. Skill levels, carried weight and armour weight do not modify training.
The default daily load cap is 1 per region. Positive regional activity preserves
form for one game day; further inactivity gradually reduces that region's form.
Sleep, waiting and travel advance Skyrim's calendar without granting exercise.
Growth and loss rates are editable balancing values, not physiological data.

The Morphbench companion uses manual virtual game days: submitting activity
adds workload at the current day, while its day/rest/repeat controls advance
time. Waiting with the page open does not change the body. The full source
contract, including both matrices and worked examples, is
[activity-matrix.md](../docs/activity-matrix.md) in the source checkout.

The mod owns only the LivingPhysique.esp morph key; no ESP is required. It does
not change ActorBase weight. RaceMenu's morph aggregation mode affects how keys
combine with your preset and other mods. Set enabled=false and reload the save
to remove this mod's contribution while retaining its saved condition. Enable
again to resume; elapsed game time then counts as inactivity. Back up saves
before removing a co-save-based development plugin.

If the compiled Papyrus API is present, integrations may call
LivingPhysique.SubmitActivity("smithing", 1.0) per actual craft, or define another
activity in settings. Smithing has no automatic detector in this version.
ReloadConfiguration() re-reads validated JSON; consult LivingPhysique.log for
errors. GetCondition(region) returns -1..1 for the six regions in the order arms,
shoulders, chest, core, back, legs. IsReady() indicates an initialized session.

