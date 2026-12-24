# First actor integration game check

Status: offline preparation only. No installed input identities, released order
or Skyrim acceptance follow from this document. Respect Skyrim-Foundation's
current shared preparation hold before any game, MO2, profile or install writes.

Use the autonomous fixture under `../../src/test/fixtures/actor-integration`. It has two own
persistent humanoid actors and a bounded startup quest. The quest invokes
`SubmitActivityFor(trained, "smithing", 100.0)` once after readiness, observes
cached condition, and traces control/player invariance. It must report refusal,
missing readiness or timeout explicitly. Merely starting Skyrim/entering QASmoke
is preparation, not a factual mod-test checkpoint.

Stage the actual numerical oracle, without Python formulas:

```text
python development/src/test/python/actor-integration-oracle.py --native <built-workbench-cli.exe> --output-dir <external-stage>
```

The fixture uses ordinary non-teammate NPCs. Its configuration enables
`player` and `otherNPCs`, disables `companions` and nutrition, and uses
the distributed matrices, rates and profiles. Both fixtures are male, so the expected
profile is the configured HIMBO. The native CLI computes neutral and one-submission
results. The arbitrary zero oracle day is valid only for a fresh game/fixture
that remains within initial regional grace; use a fresh pinned fixture/save and
do not replay the quest's action on a previously trained actor.

After settled coordination, the origin owns a pinned subject package, fixture,
installed settings/profile/body/TRI/SKSE/RaceMenu/runtime identities and actual
reference/base IDs from the current load order. Polygon owns its separately
qualified tool platform and copied-profile/launch/restoration lifecycle. Do not
guess load-order prefixes, insert provider versions into a schema-2 subject, or
use unsupported Papyrus script/function selectors in a semantic subject plan.

Independent existing subject semantics can read actual SKEE key storage:

```json
{
  "operation": "world.read",
  "request": {
    "quantity": "body-morph-storage",
    "actor": {"reference": "<actual reference FormID>", "base": "<actual base FormID>"},
    "morph": "ArmsBiceps",
    "key": "LivingPhysique.Morphs"
  },
  "timeout": 20,
  "assert": [{"field": "morph.value", "min": "<native oracle minus tolerance>"}]
}
```

This is an illustrative fragment, not a valid ready order: substitute actual
installed identities and numeric bounds, and verify the exact actor/SKEE mapping
has factual platform qualification. Prefer a pair of lower/upper reads for each
selected coefficient. Verify trained arms/shoulders/back/core, neutral chest/legs,
control neutral coefficients, and unchanged ActorBase weight through a qualified
observation. Inspect native and Papyrus traces and owned/unrelated key behavior.

For a save/load check, record both actors' `LivingPhysique.Morphs` values and a
distinct nonzero foreign contribution before saving. Use a persistent foreign
namespace or the actual fixture ESP name. After loading, read the same actors
and keys and check the values again. Include a migration case with the old
`LivingPhysique.esp` key and an obsolete morph. A forced projection must remove
both legacy entries while preserving the foreign contribution.

The first factual subject boundary must be the observed LPh response (not merely
world readiness). Collect all expected checks, logs, before/after SKEE values,
actual identities and profile/save restoration evidence. Missing provider
capability is a tooling preparation finding; never replace it with a quest's own
claimed pass. This first case qualifies neither real crafting event detection,
rendered anatomy/outfits, other runtimes, nor scope switching/save separation.

See [the fresh actor scope matrix](actor-scope-matrix.md) for independent
engine role and LP admission observations for all eight switch combinations.
