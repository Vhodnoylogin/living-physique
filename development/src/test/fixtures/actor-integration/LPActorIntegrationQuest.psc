Scriptname LPActorIntegrationQuest extends Quest

Actor Property Trained Auto
Actor Property Control Auto

Bool finished = False
Bool attempted = False
Bool frozen = False
Int polls = 0
Float[] trainedBefore
Float[] controlBefore
Float[] playerBefore

Event OnInit()
    Debug.Trace("LP_ACTOR_FIXTURE INIT; API/SKEE qualification pending")
    RegisterForSingleUpdate(0.5)
EndEvent

Function Finish(String outcome)
    finished = True
    UnregisterForUpdate()
    Debug.Trace("LP_ACTOR_FIXTURE " + outcome + "; attempted=" + attempted + "; polls=" + polls)
EndFunction

Function TraceActor(String phase, Actor subject)
    Int region = 0
    While region < 6
        Debug.Trace("LP_ACTOR_FIXTURE " + phase + "; actor=" + subject + "; region=" + region + "; condition=" + LivingPhysique.GetConditionFor(subject, region))
        region += 1
    EndWhile
    Debug.Trace("LP_ACTOR_FIXTURE " + phase + "; actor=" + subject + "; tracked=" + LivingPhysique.HasStateFor(subject) + "; nutrition=" + LivingPhysique.GetNutritionReserveFor(subject) + "; source=" + LivingPhysique.GetNutritionSourceFor(subject))
EndFunction

Event OnUpdate()
    If finished
        Return
    EndIf
    polls += 1
    If Trained == None || Control == None || Trained == Control || Trained == Game.GetPlayer() || Control == Game.GetPlayer()
        Finish("FAIL_PROPERTY_WIRING")
        Return
    EndIf
    If polls > 120
        Finish("TIMEOUT_NOT_PASS")
        Return
    EndIf
    If !Trained.Is3DLoaded() || !Control.Is3DLoaded()
        RegisterForSingleUpdate(0.5)
        Return
    EndIf
    If !frozen
        Trained.SetDontMove(True)
        Trained.SetRestrained(True)
        Trained.EnableAI(False)
        Control.SetDontMove(True)
        Control.SetRestrained(True)
        Control.EnableAI(False)
        frozen = True
    EndIf
    If !LivingPhysique.IsReady() || !LivingPhysique.HasStateFor(Trained) || !LivingPhysique.HasStateFor(Control)
        RegisterForSingleUpdate(0.5)
        Return
    EndIf
    If LivingPhysique.GetNutritionSourceFor(Trained) != "off" || LivingPhysique.GetNutritionSourceFor(Control) != "off"
        Finish("SKIP_NUTRITION_NOT_OFF_NOT_PASS")
        Return
    EndIf
    If !attempted
        trainedBefore = New Float[6]
        controlBefore = New Float[6]
        playerBefore = New Float[6]
        Int region = 0
        While region < 6
            trainedBefore[region] = LivingPhysique.GetConditionFor(Trained, region)
            controlBefore[region] = LivingPhysique.GetConditionFor(Control, region)
            playerBefore[region] = LivingPhysique.GetConditionFor(Game.GetPlayer(), region)
            If Math.Abs(trainedBefore[region]) > 0.00001 || Math.Abs(controlBefore[region]) > 0.00001
                Finish("SKIP_NON_NEUTRAL_ACTOR_NOT_PASS")
                Return
            EndIf
            region += 1
        EndWhile
        TraceActor("BEFORE_TRAINED", Trained)
        TraceActor("BEFORE_CONTROL", Control)
        TraceActor("BEFORE_PLAYER", Game.GetPlayer())
        ; Set the durable guard BEFORE dispatch. Never replay an uncertain call.
        attempted = True
        Bool queued = LivingPhysique.SubmitActivityFor(Trained, "smithing", 100.0)
        Debug.Trace("LP_ACTOR_FIXTURE SUBMISSION; queued=" + queued + "; actor=" + Trained + "; activity=smithing; units=100")
        If !queued
            Finish("REFUSED_NOT_PASS")
            Return
        EndIf
    ElseIf LivingPhysique.GetConditionFor(Trained, 0) > trainedBefore[0] + 0.01
        Int region = 0
        While region < 6
            If Math.Abs(LivingPhysique.GetConditionFor(Control, region) - controlBefore[region]) > 0.00001 || Math.Abs(LivingPhysique.GetConditionFor(Game.GetPlayer(), region) - playerBefore[region]) > 0.00001
                TraceActor("CHANGED_CONTROL", Control)
                TraceActor("CHANGED_PLAYER", Game.GetPlayer())
                Finish("FAIL_CONTROL_CHANGED")
                Return
            EndIf
            region += 1
        EndWhile
        TraceActor("AFTER_TRAINED", Trained)
        TraceActor("AFTER_CONTROL", Control)
        TraceActor("AFTER_PLAYER", Game.GetPlayer())
        ; This confirms cached API observations only. Independent SKEE readback
        ; and exact numerical assertions belong to the external subject plan.
        Finish("API_OBSERVED_NOT_FULL_PASS")
        Return
    EndIf
    RegisterForSingleUpdate(0.5)
EndEvent
