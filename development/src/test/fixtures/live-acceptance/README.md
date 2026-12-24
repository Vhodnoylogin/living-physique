# Bounded live mechanics preparation

`development/src/test/python/prepare_live_acceptance.py` generates three independent scenarios
for the current two disabled, persistent male regression actors. It reads an
explicit existing scenario as the immutable save/cell template, validates the
save identities, and writes plans plus configuration overlays into a fresh
external build directory. It does not install mods, modify a manager or launch
Skyrim. Each scenario requires an independently authorized owned session and a
fresh load of that fixture. Its local bound is five minutes.

The current fixture is `test_CLAWLPRegression.esp`, references `0x0D000900` and
`0x0D000901`, bases `0x0D000800` and `0x0D000801`. Pass `--references` and `--bases`
for another qualified load order. The native world observer checks exact disabled
reference/base identity before Enable. The platform actor domain then checks its
enabled incarnation, sex and loaded model; it cannot identify a disabled actor.
The operator must verify the exact fixture, installed DLL/PEX/body identities,
DevBench 1.36 Papyrus contract and restored environment before a run. Schema
validation of a generated plan establishes structure rather than live capability.
Public LP/Actor reads use one bounded eight-second settlement followed by one
assertion. The current executor's restricted Papyrus polling list stays intact.

Example preparation from the native repository root

```text
python development/src/test/python/prepare_live_acceptance.py --template <current-owned-scenario.json> --output <fresh-workspace-Builds-directory>
```

Install only the generated `configuration/settings.json` and four profiles into
a separately copied test profile. The settings are taken from production source
and override `actors` to player=false, companions=false, otherNPCs=true. Both
fixture actors belong to the ordinary NPC scope. Only the
nutrition case also overrides nutrition.mode to standalone. Production settings
remain unchanged. The existing arms-only exact-zero fixture is incompatible with
these plans because it omits stock activities and regional/nutrition mappings.

## Actual combat capture

Two frozen fresh actors are enabled. The attacker receives AI/movement control
and starts combat against a restrained, high-health target. Acceptance requires
actual combat state, actual target health loss, positive attacker arm condition
and its real owned ArmsBiceps value. The target must receive no arm training from
an unblocked incoming hit. The plan does not inject a combat activity through the
LP API. The actual equipped weapon is retained as an observation. Actor AI and
combat are stopped before final reads. Failure to produce a real damaging hit is
unavailable event-delivery evidence, never a numerical pass.

This case does not distinguish normal from power attacks or qualify archery,
bashes, incoming blocks or spell exclusions. Those require controlled event
sources and independent hit provenance.

For a separate stock player case with one ordinary weapon attack, actual
health loss, standalone reserve expenditure, reload and elapsed idle, use
[player activity and idle checkpoints](../../../../docs/testing/player-activity-checkpoints.md).

## Eligibility and scripted displacement

The plan checks rejection of a missing actor and the disabled player scope. A
restrained actor is moved by script and must receive no core/leg credit. A second
human receives one real LP integration action. After its temporary transformation
the API can queue a receipt, while game-thread eligibility must discard the
ineligible action without changing stored condition or human SKEE source.

This is a scripted-movement and nonhuman-form control. It does not qualify
mounted, airborne, menu-paused movement or actual streaming/deletion.

## Nutrition, caps and food classification

Standalone nutrition uses stock rates. Two explicit smithing actions of 10,000
units exhaust the stock regional daily cap. The second must leave arm condition
at the cap while continuing reserve expenditure. Expected condition, reserve and
morph values come from the actual compiled native workbench using the generated
configuration. The game calendar is frozen, so no idle drift is fabricated.

One actual NPC `Actor.EquipItem` consumes a red apple and must add exactly one
configured food portion. A consumed healing potion must add no reserve credit.
Both consumption stages require the item to leave inventory. The independent
control actor's reserve remains zero. There is no public LP feed API, so this
case deliberately exercises the actual game equip/food adapter.

Source inspection of the installed Skyrim.esm ALCH records on 2026-11-11 gave

| Form | EDID | ENIT flags | Food |
| --- | --- | --- | --- |
| `0x00064B2E` | `FoodApple` | `0x00000003` | Yes |
| `0x0003EADD` | `RestoreHealth01` | `0x00000000` | No |

The CommonLib AlchemyItem contract defines food as bit 1 with poison excluded.
No original game assets are copied into this fixture. Other overrides may change
these records, so the operator must retain effective game inputs. This case does
not qualify paused player inventory delivery, Bethesda Survival timing, scripted
werewolf feeding or per-item nutritional values.

## Evidence

Generated `preparation.json` records exact template, native oracle and stock
settings hashes, explicit overrides, case bounds and remaining preflight work.
`compiled-oracles.json` contains full actual C++ responses. The raw game reports
must retain API returns, SKEE storage, actual combat/item witnesses, native log and
restoration outcome. No screenshots or aesthetic review are required here.
