# Two overlaid authoring matrices

Profile schema 2 separates athletic and nutrition authoring over one common list
of named outputs. These are two additive source layers in one numerical operation,
not two morph results or application passes. The four current source profiles opt
into signed S responses while retaining the previous endpoint coefficients and
output bounds as provisional tuning. RC7, its old profiles, DLL and qualification receipts remain immutable historical
evidence. New native and private WASM builds passed the offline checks recorded
below; remaining game qualification is separate.

```json
{
  "schema": 2,
  "id": "example",
  "description": "Example only; not a calibrated body profile",
  "supported": true,
  "outputs": [{"name": "BigTorso", "minimum": -0.52, "maximum": 0.61}],
  "matrices": {
    "athletic": {
      "response": "signedSmoothstep",
      "rows": [{"output": "BigTorso", "above": {"chest": 0.15}, "below": {"chest": -0.1}}]
    },
    "nutrition": {
      "response": "signedSmoothstep",
      "rows": [{"output": "bigtorso", "above": {"reserve": 0.1}, "below": {"reserve": -0.22}}]
    }
  }
}
```

Both matrix objects and their row arrays are required; an empty row array is
valid. Athletic columns are arms, shoulders, chest, core, back and legs; the
nutrition column is reserve. Missing coefficients are zero. Each layer may omit
response to select linear, and each row may override its layer with response
linear or signedSmoothstep. Invalid response names are rejected.

Output definitions own spelling and the one finite signed bound containing zero.
Row references resolve by ASCII case-insensitive SKEE identity. The same output
is expected in both layers. Duplicate definitions (including zero-valued case
aliases), duplicate rows within a layer, undeclared outputs, mixed schema layouts,
unknown schema-2 fields and wrong-layer input names are rejected. References in a
normalized export use the common output definition's spelling.

At parse/load, compileProfile creates an immutable shared numerical plan. Its
canonical edge order is output, then six regional inputs, then reserve. The
schema-2 plan omits edges whose two endpoint gains are zero; schema 1 retains all
seven terms exactly. Authored defaults and schema-2 exports omit zero coefficient
links, empty side maps and empty/response-only rows while retaining every common
output definition and its bounds. The
evaluator consumes that single plan and input vector, adds both layers before
one target clamp and one binary32 conversion, and publishes one complete named
morph vector. There are no independent layer clamps, rounding, gain cutoffs or
SKEE writes. Nutrition disabled/unavailable supplies true zero and zero endpoint
gains for its edges. All arithmetic lives in the pinned common Projection.h;
the common evaluator knows no athletic, nutrition, Skyrim or provider semantics.

Profile is a source-level value API as well. evaluate(const Profile&) never
mutates a cache or global state: an absent plan or edited source copy is bound to
a local immutable plan by the same compileProfile path. bindProjection checks
mutable source values at admission. Loaded configurations already own the plan;
Deferred retains its existing immutable Profile owner and jobs evaluate that
plan directly without repeated profile-identity validation or source-array
comparison. The Workbench uses the same immutable-plan overload after parsing.
The plan owns its output names, support flag, bounds and coefficients, so direct
plan readers do not depend on a retired or edited source Profile.
Callers must not concurrently mutate a profile being read.

For signedSmoothstep, each selected endpoint uses the common evaluator's
smoothstep magnitude on 0..1. Zero and both endpoints are preserved; each branch
has zero slope at neutral and at full magnitude. This is distinct from a centered
S over the entire -1..1 interval, whose slope is largest at zero. The legacy
linear signed endpoint mode and arithmetic order remain unchanged.

The layers have distinct stored sources and may share any output. Deficit may
reduce effective muscle/definition and excess may add soft volume or hide
definition through authored coefficients. No fixed dependency strengths or
muscle-target whitelist are embedded in the evaluator. Current CalfSize/Soleus,
BigTorso and BHUNP Butt overlaps remain provisional data. The additive model does
not invent multiplicative suppression or persistent catabolic training loss.

Physiological state, activity event/load units, game-day decline and nutrition,
daily caps, pause/resume and wolf suspension are unchanged. Time is not a direct
projection input. S responses shape values, not continuous-time animation;
discrete meals/actions and scheduled applications can still produce steps.

Schema 1 profiles remain accepted with exactly the previous linear semantics,
seven-term order, compensated reduction and final rounding. The frozen schema-1
fixtures under development/src/test/resources/legacy-schema1-3cfc8c8 come from commit
3cfc8c89149dccbf1a6099f6cbf312c43a455c32 and have independent file hashes. Retained
256-request/16384-value oracle inputs and outputs remain separate and unchanged.
New defaults are checked for endpoint preservation and S response properties;
they are not coerced to linear to pass the historical oracle.

The 12 November native and private Workbench builds subsequently passed offline
qualification, including 1,225 native/WASM requests with exact agreement and
256 retained legacy requests / 16,384 float32 values unchanged. These checks do
not establish game event delivery or MCM operation. Paired game attempt
20261112-202722-aedaf8 stopped on a case-sensitive enum-string expectation after
its retained 120 joint checks; S-response/food/MCM cases were not reached.

Native describe keeps morphMatrix.rows for existing readers. For schema 2 it also
returns profileDefinition, a complete schema-2 profile suitable for lossless
configuration export, including both response defaults and row overrides. The
simulation result still exposes only morphs, one complete vector. An older editor
that reconstructs a schema-1 profile from merged rows exports legacy linear
semantics; it cannot retain new response/layer authoring without consuming
profileDefinition. This change does not redesign or qualify that editor UI.
