# Optional body reserve and nutrition

Nutrition is off by default. It tracks a single independent signed body reserve
`r` in `[-1,1]`: negative values project emaciation, positive values project fat,
and zero preserves the player's initial appearance. It never changes the six
muscle conditions, health, stamina, disease, ActorBase weight or Survival globals.
These are provisional game balancing units, not calories or physiological advice.

`settings.nutrition` accepts `mode` (`off`, `standalone`, `survival`, `auto`),
`basalPerDay` (default 3 abstract portions), `reserveDays` (14), `foodPortion` (1)
and `maxMeal` (8). Basal demand must be 0.001..1000, reserveDays 0.01..10000,
maxMeal positive and at most 1000, and foodPortion positive and at most maxMeal.
Omitting the object preserves old configurations with nutrition disabled.

In standalone mode, elapsed absolute game days consume reserve:

`rNext = clamp(r - elapsedDays / reserveDays, -1, 1)`.

A meal adds `portions / basalPerDay / reserveDays`, with one request bounded by
maxMeal. Three default portions per game day replace the default basal demand.
Skipping meals crosses zero toward emaciation; repeated surplus meals cross zero
toward fat. Advancement uses the nutrition state's own clock. With a fixed
source, splitting elapsed time or a meal before a clamp yields the same result.
Off/unavailable modes preserve reserve and move its clock forward, so enabling
later does not charge time that was already observed while disabled.

Each configured activity also has optional `energyPerUnit` (0..1000 abstract
portions per admitted activity unit; omitted means zero). An admitted activity
expends `units * energyPerUnit / basalPerDay / reserveDays` in either active
nutrition mode. Locomotion units are real seconds; hit/block units are events.
This reduces positive fat reserve first and can continue below zero. Consuming
food replenishes the same reserve. Muscle daily quotas constrain muscle growth,
and do not stop expenditure from continued admitted activity. Nutrition off or
unavailable prevents that expenditure. Activity `scale` scales regional muscle
loads; energyPerUnit is separately authored per original activity unit.

The core (`Core.cpp`), parser and workbench compile into both the DLL and WASM.
`trainActivity` remains muscle-only. Both adapters call the same
`advanceNutrition`, `feedNutrition` and `expendNutrition` functions; JavaScript
does not implement nutrition formulas. Profile morph rows add scalar
`nutritionAbove` and `nutritionBelow`. Projection sums them with regional terms
before the existing finite signed clamp. Nutrition contributions are hidden
when disabled or unavailable, while the stored reserve remains recoverable.

## Native food capture

The native adapter admits selected-actor TESEquipEvent records with `equipped=true`,
resolves the form on the game task thread, and requires AlchemyItem::IsFood().
Each admitted event credits the configured foodPortion. Ordinary potions,
weapons and unequip events do not count. Each selected actor receives its own
food event; NPC actions do not change the player reserve. Inventory menus may be
paused while food is consumed, so this event does not use the locomotion menu
filter. This requires actual in-game event delivery qualification. Scripted
feeding without an equipped food form (including werewolf/Namira feeding) is
not an automatically detected meal. Food size/nutrition differences are not
inferred from price, weight, healing or visual appearance.

The event captures the effective nutrition rules, including the mode and
portion. The first eligible game-task preparation, after identity registration
and food classification, freezes the meal's `SurvivalSample`. Retries and saves
retain the sample and rules even if a different configuration loads before the
receipt is admitted. LPIN schema 4 stores both. Older receipts acquire missing
rules or samples at their first preparation. Engine event callbacks read no
provider globals. An invalidated origin still prevents credit.

## Read-only Bethesda Survival linkage

Official globals describe only the player. NPC standalone mode is independent;
NPC auto mode uses standalone, while NPC survival mode reports unavailable.
No player hunger sample is broadcast to NPCs.


`survival` requires verified, finite official globals and enabled Survival Mode.
Otherwise it returns `unavailable`: no standalone fallback, nutrition drift,
food credit, expenditure or nutrition morphs. Fitness remains available.
`auto` chooses Survival when enabled; absent or disabled Survival chooses
standalone. Enabled Survival with missing/malformed hunger data is unavailable.
An installed provider with an unreadable enabled flag is also unavailable;
absence and an unknown flag are distinct, so auto cannot invent a standalone
hunger simulation when the official provider's state cannot be verified.

The source is `ccQDRSSE001-SurvivalMode.esl`, looked up by filename and local
form ID rather than load-order prefixes. Types and editor IDs are verified:

| Local form ID | GLOB editor ID | Inspected default |
| --- | --- | --- |
| 0x826 | Survival_ModeEnabled | 0 |
| 0x81A | Survival_HungerNeedValue | 145 |
| 0x80C | Survival_HungerNeedMaxValue | 1000 |
| 0x806 | Survival_HungerStage1Value | 80 |

Maximum hunger and the stage-1 boundary are read dynamically. Nonpositive max,
out-of-range hunger, invalid boundary, unexpected mode value, wrong record type,
wrong editor ID, missing records or non-finite values cannot establish a link.
Hunger and stage-1 are normalized by maximum hunger for the portable sample.

Survival's observed hunger replaces standalone basal demand. Deprivation is
`max(0,hunger - boundary)/(1 - boundary)`; over an elapsed interval it consumes
`deprivation * elapsedDays / reserveDays`. Food adds reserve only when its sampled
hunger is strictly below the stage-1 boundary. Bethesda independently performs
the meal's hunger relief; Living Physique does not credit that relief a second
time. Exercise expenditure is a separate authored body-reserve cost in both
modes and does not write or increment Bethesda hunger.

This is a low-hunger surplus approximation, not proof of Bethesda's Well Fed
bonus. Official NeedBase grants its private `hasBonus` at minimum hunger and
clears it at the stage-1 boundary. NeedHunger uses a separately buffered Papyrus
food queue, so the first game-task preparation may precede that meal's hunger
relief. The frozen sample makes an already prepared receipt independent of later
queue refusal, provider changes and save/load; it does not reconstruct event-time
hunger or synchronize with Bethesda's queue. A receipt not yet prepared still
has no hunger witness.
When a retry finds a different provider sample, the food uses its original
sample and rules. The newer reading governs passive time starting at its
observation boundary. If earlier player receipts are waiting, the runtime
refreshes the sample after they drain, including with Inventory still paused.
The runtime holds its previous observed sample over the next interval; the first
observation after session/configuration changes is used when history is absent.
Sleep/travel/loading gaps do not provide a reconstructed hunger history. The
workbench uses the explicitly supplied sample over each requested interval.
This implementation claims neither exact meal energy nor historical hunger
reconstruction. SE/AE/VR game delivery and timing remain unqualified.

Local read-only primary evidence inspected on 2026-11-02:

* `D:/SteamLibrary/steamapps/common/Skyrim Special Edition/Data/ccQDRSSE001-SurvivalMode.esl`,
  240724 bytes, SHA256 `0aeb0734128137f77fed4c2c329fd4ce71a4d043a2093871886ad84e5821ac47`.
* `Data/Source/Scripts/Survival_NeedHunger.psc`, 9748 bytes, SHA256
  `8aa72b2a252b5941f4839f73f29bb06dd826ef0e2c9b8abc2979d1276b69e9eb`.
* `Data/Source/Scripts/Survival_NeedBase.psc`, SHA256
  `a97928c637ee0a339d7fb2f687153fe4752a498a97d5ae7c197708819aa4c13e`.
* `Data/Source/Scripts/Survival_HungerEatingDetection.psc`, SHA256
  `fcd1a3ddeca19b60bd8efb9821fd5552b1a6ed151e88019c50787c31d9a1ab60`;
  its OnObjectEquipped(Potion) path corroborates the consumption-event adapter.

These files were inspected without changing or redistributing them. The adapter
is specific to Bethesda's official creation; third-party survival systems are
not inferred from similarly named globals or represented as verified support.

## Persistence and validation

The multi-actor runtime now wraps each core state and all unapplied timed commands
in LPAS/LPDF schema 2, with pending scalar receipts in LPIN. See
[deferred-runtime.md](deferred-runtime.md). The portable LPST format below stays
unchanged for the workbench and legacy player migration. Native writes use the
new outer multi-actor record, not a single LPST record.


LPST schema 2 is exactly 192 little-endian bytes. The original six regions,
clock and quotas retain their offsets. Nutrition reserve/day doubles are added
at offsets 172/180; checksum occupies 188..191. Payload size is 176. Schema 1's
exact 176-byte records decode with reserve zero and nutrition day equal to the
saved simulation day, preserving every muscle field and quota. Portable writes
use schema 2; legacy SKSE record version 2 remains readable. Outer record versions must match the exact expected
length. Both schemas require matching header, exact length, checksum, finite
bounded fields, consistent clocks and valid quota day. Decode replaces output
only after the complete candidate validates; unknown/corrupt records retain the
existing durable disabled/copy-through behavior.
