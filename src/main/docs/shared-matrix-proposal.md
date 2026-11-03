# Proposal: a shared morph-matrix kernel for CLAW and Living Physique

Status: concrete integration proposal, not an extracted dependency. Reviewed
against CLAW's `src/main/cpp/shared/MatrixKernel.{h,cpp}` and
`src/main/docs/matrix-contract.md` on 2026-11-02. CLAW is unchanged by this work.
The 2026-11-03 [matrix/runtime design](matrix-runtime-design.md) adds actual
profile sizes, matrix-vector complexity, compiled buffers and NPC scheduling.

## Why generalize

There is no conceptual obstacle to sharing CLAW's mechanism. Its current public
ABI deliberately fixes float32 parameters, a float32 `1e-6` gain cutoff, ordered
binary64 accumulation, and `float32(clamp(sum, 0, 1) * cap)`. Living Physique
needs signed morph ranges, binary64 authored coefficients and its existing
overflow-safe compensated reduction. Replacing either contract silently would
change saved characters. These are configurable numeric policies rather than
reasons to maintain two permanent implementations.

## Proposed independent dependency

Create one small, versioned `morph-matrix-core` repository containing portable
C++ and a versioned C ABI. Both DLLs and both Morphbench WASM builds pin that
repository's commit and content hashes. Product wrappers retain their existing
public APIs and file formats; neither product depends on the other product.
The kernel knows no Skyrim, SKEE, JSON/XML, actor identity, UI, time or save state.

The normalized input has three parts:

| Part | Fields |
|---|---|
| Sources | finite numeric values indexed by the caller; availability validated by the product adapter |
| Ordered sparse edges | source index (absent for constants), target index, gain, transform and transform parameters |
| Targets | finite lower/upper limits containing the intended neutral, post-clamp scale and output precision |

Retain CLAW's finite, declarative `linear`, `positive`, `negative`, `smoothstep`,
integer `power` and `constant` transforms. Do not introduce arbitrary expressions
or executable configuration. Duplicate edges, reserved source namespaces,
allowed source/target identities and profile budgets remain product validation.

The target operation is:

`output = roundOutput(clamp(reduce(edgeContributions), lower, upper) * scale)`.

The versioned numeric policy explicitly selects parameter normalization,
inactive-gain cutoff and reduction. Do not encode a user's platform-dependent
compiler defaults as a policy. Disable contraction/fast-math in both consumers.

| Policy | Parameter normalization | Inactive edges | Reduction | Targets |
|---|---|---|---|---|
| `claw-v1` | float32, then binary64 arithmetic | `abs(float32(gain)) <= float32(1e-6)` | ordered binary64, reject nonfinite arithmetic | lower=0, upper=1, scale=existing cap, output=float32 |
| `living-physique-v1` | authored binary64 | exact zero only | existing scaled compensated sum | authored signed lower/upper, scale=1, output=float32 |

The compatibility policies are named contracts, not a collection of freely
combinable switches. A future policy requires a new name/version and test vectors.
This keeps validation and reproducibility tractable. The ABI takes binary64
buffers plus explicit policy/version fields; CLAW's existing 28-byte rule ABI
continues through a wrapper and is not reinterpreted as a larger structure.

Living Physique's above/below mapping becomes two edges from the same condition:
`positive(c) * above` and `negative(c) * below`. Nutrition reserve uses the same
two-edge construction. Activity-to-region loads use the linear transform; daily
quotas, diminishing gains, decay, food balance and elapsed time remain in the
stateful simulation, outside the matrix evaluator.

Diagnostics return each edge's active status/contribution, each target's raw
sum, clamped value and final output. Reject malformed input before publishing
any result. Caller-supplied buffers and explicit bounds avoid hidden ownership;
native and WASM receive the same finite validation and diagnostics.

## Safe adoption

1. Freeze actual CLAW golden vectors, inactive-edge/cap conflicts, transform
   cases and retained old assignments. Freeze Living Physique's signed inverse
   CBBE targets, saturation/cancellation and regional/nutrition projection cases.
2. Extract the existing arithmetic into the independent repository with both
   named policies. Require bit-exact CLAW regression results and the established
   native/WASM tolerance for Living Physique; verify native and WASM separately.
3. Replace CLAW internals behind its unchanged ABI and parser, then replace
   Living Physique's projection behind its unchanged configuration API. Pin both
   consumers independently. Do not rewrite old saved matrices or change their
   numeric policy during migration.
4. Rebuild both offline plugins and run their real SDK comparison tests. Qualify
   each native runtime separately before a public release.

This proposal authorizes no CLAW repository changes or release. The current
Living Physique DLL and WASM already share their actual portable C++; extraction
is a separate, reviewable migration rather than a claim made by this document.
