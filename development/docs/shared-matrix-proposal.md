# Shared numerical matrix evaluator

Status: implemented in the pinned `Projection.h` dependency on 2026-11-12.
Both CLAW and Living Physique invoke the same `morph_matrix::evaluate` function.
The existing filename is retained for incoming documentation links. A separate
versioned repository and new C ABI remain proposals; neither is required by this
source integration. The products retain their public APIs and configuration formats.

## Boundary and binding

The evaluator transforms an indexed numeric input vector through ordered sparse
edges into an indexed numeric output vector. Callers bind their input and output
names to those indices. Names have no numerical meaning. The shared code has no
Skyrim, SKEE, actor, body, activity, nutrition, UI, time, save or provider knowledge.
Products parse and validate their configuration, produce numeric inputs, select
numerical settings, and interpret or apply the completed outputs externally.

Each edge supplies input and target indices, a transform, gain and transform
parameters. Transforms are linear, positive part, negative magnitude, smoothstep,
signed integer power, constant and signed endpoints. The endpoint transform uses
one gain below zero and another at or above zero; it selects one product rather
than expanding a signed value into two terms. Each target supplies finite lower
and upper bounds and a post-clamp scale.

The numeric policy selects binary64 or binary32 parameter/result precision,
ordered or scaled compensated reduction, and an optional absolute gain cutoff.
It contains no product identifiers. The operation is:

`output = roundResult(clamp(reduce(edgeContributions), lower, upper) * scale)`.

Caller-owned workspace and accessors avoid allocation inside the evaluator.
Its cost is `O(inputs + edges + targets)`, including two edge traversals for
scaled compensated reduction. Validation and all target calculations complete
before local numeric output callbacks run. Invalid input or arithmetic failure
publishes no outputs. Optional raw-sum diagnostics require representable sums;
ordinary compensated evaluation can clamp an unrepresentable sum safely.

## Living Physique adapter

`Core.cpp` binds six conditions in `regionNames` order and optional reserve to
seven indices. Every profile morph binds one output index to its authored name,
seven ordered endpoint edges and its signed bounds. Disabled reserve supplies
an explicit positive-zero term. The adapter selects binary64 parameters, no
cutoff, scaled compensated reduction, scale one and float32 results. It creates
the public name map after successful numerical evaluation and retains zero
outputs so the application adapter can clear old owned contributions.

This preserves finite binary64 coefficients up to `DBL_MAX`, opposing-term
cancellation, independent signed endpoints, asymmetric ranges and final float32
rounding. Activity scaling, time, grace, daily quotas, diminishing growth,
inactivity loss, food and expenditure remain in the simulation. These stateful
operations are not folded into the projection matrix.

CLAW binds its own input/rule/output arrays to the same evaluator and selects its
existing precision, gain cutoff, ordered reduction and target settings. Sharing
the evaluator does not merge configuration validation or application ownership.
The compatibility helpers in the header are not an alternate product evaluator;
Living Physique has no local arithmetic fallback.

## Dependency and verification

Native CMake verifies the header and shared interface target against
`development/src/main/dependencies/projection.sha256` and `projection.cmake.sha256`, then
compiles the dependency in place. The bundled editor source separately
pins its complete native-source closure; update and qualify that lock when
adopting a changed source dependency. Neither DLL loads a shared runtime DLL.

`CoreTests.cpp` exercises the production binding with multiple named targets,
signed endpoints and limits, tiny coefficients, huge cancellation with optional
reserve, explicit zero cleanup and an empty matrix. Existing configuration,
workbench and deferred suites continue to use the same production core. Native
and WebAssembly need separate qualification; source tests establish no engine,
provider, visual or game acceptance. Indexed immutable profiles and reusable
result buffers remain future work described in [matrix-runtime-design.md](matrix-runtime-design.md).
