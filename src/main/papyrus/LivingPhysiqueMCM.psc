Scriptname LivingPhysiqueMCM extends SKI_ConfigBase

; The sentinel leaves JSON (including legacy auto) authoritative until selection.
Int _selectedMode = -1
Int _modeOption
String[] _choices

Int Function GetVersion()
    Return 1
EndFunction

Event OnConfigInit()
    ModName = "Living Physique"
    Pages = New String[1]
    Pages[0] = "General"
    InitializeChoices()
EndEvent

Function InitializeChoices()
    _choices = New String[3]
    _choices[0] = "Fitness only"
    _choices[1] = "Fitness + Living Physique nutrition"
    _choices[2] = "Fitness + Bethesda Survival hunger"
EndFunction

Event OnGameReload()
    Parent.OnGameReload()
    If _selectedMode >= 0 && _selectedMode <= 2
        ; Ordinary post-load script update; no default mode is applied on load.
        RegisterForSingleUpdate(1.0)
    EndIf
EndEvent

Event OnUpdate()
    If _selectedMode >= 0 && _selectedMode <= 2
        LivingPhysique.SetNutritionMode(_selectedMode)
    EndIf
EndEvent

String Function CurrentModeLabel()
    Int current = LivingPhysique.GetNutritionMode()
    If current >= 0 && current <= 2
        Return _choices[current]
    ElseIf current == 3
        Return "Automatic"
    EndIf
    Return "Unavailable"
EndFunction

Event OnPageReset(String page)
    InitializeChoices()
    SetCursorFillMode(TOP_TO_BOTTOM)
    _modeOption = AddMenuOption("Mode", CurrentModeLabel())
EndEvent

Event OnOptionMenuOpen(Int option)
    If option == _modeOption
        Int current = LivingPhysique.GetNutritionMode()
        If current < 0 || current > 2
            ; Highlight resolves legacy auto without selecting or rewriting it.
            current = 1
            If LivingPhysique.GetNutritionSource() == "survival"
                current = 2
            EndIf
        EndIf
        SetMenuDialogOptions(_choices)
        SetMenuDialogStartIndex(current)
        SetMenuDialogDefaultIndex(0)
    EndIf
EndEvent

Event OnOptionMenuAccept(Int option, Int index)
    If option == _modeOption && index >= 0 && index <= 2
        If LivingPhysique.SetNutritionMode(index)
            _selectedMode = index
            SetMenuOptionValue(_modeOption, _choices[index])
        EndIf
    EndIf
EndEvent

Event OnOptionHighlight(Int option)
    If option == _modeOption
        SetInfoText("Bethesda Survival Mode must already be active for its hunger option. Other activity and actor settings stay as configured.")
    EndIf
EndEvent
