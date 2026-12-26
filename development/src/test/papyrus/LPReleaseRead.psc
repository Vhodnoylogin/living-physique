Scriptname LPReleaseRead Hidden

; Read-only global wrappers for the one-actor polling contract.
; Used in a disposable scenario only. Never install as part of the mod.
Bool Function Tracked(Actor subject) Global
    Return LivingPhysique.HasStateFor(subject)
EndFunction

String Function Source(Actor subject) Global
    Return LivingPhysique.GetNutritionSourceFor(subject)
EndFunction

Float Function Forearm(Actor subject) Global
    Return NiOverride.GetBodyMorph(subject, "ArmsFore", "LivingPhysique.Morphs")
EndFunction

Float Function ArmCondition(Actor subject) Global
    Return LivingPhysique.GetConditionFor(subject, 0)
EndFunction

Float Function LegCondition(Actor subject) Global
    Return LivingPhysique.GetConditionFor(subject, 5)
EndFunction


; Wait for the menu's asynchronous Papyrus event without sending duplicate input.
Bool Function Settle(Float seconds) Global
    If seconds <= 0.0 || seconds > 6.0
        Return False
    EndIf
    Utility.WaitMenuMode(seconds)
    Return True
EndFunction

Float Function Reserve(Actor subject) Global
    Return LivingPhysique.GetNutritionReserveFor(subject)
EndFunction

Float Function Speed(Actor subject) Global
    Return subject.GetActorValue("SpeedMult")
EndFunction
