Scriptname LivingPhysique Hidden

; Returns whether an activity request was queued. Daily caps and runtime admission
; may still reduce or reject its training. Units are activity-specific.
Bool Function SubmitActivity(String activity, Float units = 1.0) Global Native

; 0 arms, 1 shoulders, 2 chest, 3 core, 4 back, 5 legs. Range -1..1.
Float Function GetCondition(Int region) Global Native

; Independent body reserve -1..1. Negative emaciation, positive fat, zero baseline.
; Off/unavailable hides its morphs and preserves the stored reserve.
Float Function GetNutritionReserve() Global Native
; "off", "standalone", "survival", or "unavailable"; synchronized snapshot.
String Function GetNutritionSource() Global Native

; Current configured mode: 0 off, 1 standalone, 2 official Survival, 3 legacy auto.
Int Function GetNutritionMode() Global Native
; Queue one of the three menu choices (0..2) on the configuration owner.
; True means queued; GetNutritionMode reads the applied configuration.
Bool Function SetNutritionMode(Int choice) Global Native
; Compatibility request from an older save's MCM quest. Native state takes priority.
Function RestoreLegacyNutritionMode(Int choice) Global Native

; Actor-targeted equivalents. None is rejected; the old calls target the player.
; Submission queues an actual action, including a craft in a paused menu.
; The game task still checks living/loaded humanoid identity and actor switches.
Bool Function SubmitActivityFor(Actor subject, String activity, Float units = 1.0) Global Native
Float Function GetConditionFor(Actor subject, Int region) Global Native
Float Function GetNutritionReserveFor(Actor subject) Global Native
String Function GetNutritionSourceFor(Actor subject) Global Native
; Distinguishes an untracked actor from a tracked neutral condition (zero).
; Queries read the last computed snapshot and never force a calculation.
Bool Function HasStateFor(Actor subject) Global Native
Bool Function IsReady() Global Native

; Atomic validation: a malformed file leaves the previous configuration active.
Function ReloadConfiguration() Global Native
