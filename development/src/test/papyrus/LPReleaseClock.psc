Scriptname LPReleaseClock Hidden

; Disposable QASmoke only. Never installed by the product.
Bool Function AdvanceTo(Float targetDay) Global
    Actor player = Game.GetPlayer()
    If !player || player.GetParentCell() != (Game.GetForm(0x00032AE7) as Cell)
        Return False
    EndIf
    GlobalVariable rate = Game.GetForm(0x0000003A) as GlobalVariable
    GlobalVariable elapsed = Game.GetForm(0x00000039) as GlobalVariable
    If !rate || !elapsed || rate.GetValue() != 20.0
        Return False
    EndIf
    Float delta = targetDay - elapsed.GetValue()
    If delta <= 0.0 || delta > 2.1 || targetDay > 91.0
        Return False
    EndIf
    Float begin = Utility.GetCurrentRealTime()
    Int reads = 0
    rate.SetValue(28800.0)
    While elapsed.GetValue() < targetDay && Utility.GetCurrentRealTime() < begin + 7.7 && reads < 170
        Utility.Wait(0.04)
        reads += 1
    EndWhile
    rate.SetValue(20.0)
    Utility.Wait(0.15)
    Float arrived = elapsed.GetValue()
    Return rate.GetValue() == 20.0 && arrived >= targetDay && arrived <= targetDay + 0.12
EndFunction
