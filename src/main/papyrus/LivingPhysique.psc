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
Bool Function IsReady() Global Native

; Atomic validation: a malformed file leaves the previous configuration active.
Function ReloadConfiguration() Global Native
