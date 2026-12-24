# Shared native and WebAssembly workbench boundary

`Core.cpp`, `Config.cpp` and the inline activity classifiers are authoritative for
both targets. The [Living Physique editor](../src/main/morphbench-plugin/README.md) compiles them
with Emscripten, using its `native-source.json` SHA256 dependency lock. It does
not load a Windows DLL into a browser or emulate SKSE/RaceMenu. Engine capture,
lifecycle, provider scheduling and morph composition remain native-only.

`Workbench.cpp` supplies a stateless JSON boundary. `LP_BUILD_WORKBENCH=ON`
(default) builds `living-physique-workbench-cli`, reading one UTF-8 JSON request
per stdin line and writing one response per stdout line. Emscripten exports
`lp_request(pointer,size)` and `lp_response_size()`; the returned response pointer
is valid until the next call. This single-caller transport belongs to the adapter,
not the game DLL. All simulation and configuration validation delegates to the
same portable functions linked into the DLL.

```json
{
  "schema": 1,
  "op": "activity",
  "config": {"settings": "<actual settings.json object>", "profiles": ["<actual profile objects>"]},
  "profile": "himbo",
  "state": ["<192 integer LPST bytes>"],
  "day": 10,
  "activity": "run",
  "units": 600
}
```

The placeholder values above must be replaced with their actual JSON objects and
bytes. `initial` uses `day` without incoming state; `advance` uses state and day;
`activity` uses state/day/name/units and the configured load scale; `feed` uses
state/day/portions (>0 and at most nutrition.maxMeal); `evaluate`,
`encode` and `decode` inspect validated state without advancing it. All successful
simulation responses contain `schema`, `ok`, `state`, `day`, `profile`, `regions`
(condition/lastActiveDay/dailyLoad for each region), evaluated `morphs`,
`nutrition` (reserve/day/source), and `effects`. For `activity`, `advance` and
`feed`, the latter describes the actual transition:
`fromDay`, `toDay`, `elapsedDays`, activity/units (null for time alone), and each
region's before/after condition, `decayDelta`, `trainingDelta`, `requestedLoad`,
`acceptedLoad`, `cappedLoad`, and `remainingDailyLoad`. Acceptance is measured
after any midnight quota reset; it never treats a reset as negative training.
Inspection, codec and initial responses set `effects` to null. Effects are
diagnostics, not part of the 192-byte persisted state. `effects.nutrition`
contains before/after/delta reserve and `energyPortions` (units*energyPerUnit for
activity; zero otherwise). The cost is the requested authored demand; the
bounded reserve and effective source determine how much is applied. Muscle
daily caps do not stop expenditure. A client can request an
activity without adopting its returned state to preview the same real calculation.

`describe` accepts only config and profile (no state/day), returning an ordered
`regionOrder`, `activityMatrix.rows` (activity, unit, scale, weights, effective
perUnit vector and energyPerUnit), `morphMatrix.rows` (name, signed above/below
vectors, scalar nutritionAbove/nutritionBelow, individual minimum/maximum),
`rules`, `nutrition` (mode/basalPerDay/reserveDays/foodPortion/maxMeal),
`stateCodec` (schema 2, bytes 192, legacySchemas [1]), and the explicit workbench
`clock` contract. All data
comes from the validated native configuration; JavaScript does not reconstruct
the simulation. See [activity-matrix.md](activity-matrix.md) for matrix semantics,
admission rules and the distinct units of workload and game time.

All workbench time is explicit absolute game days, including fractions. Submitting
600 real seconds of locomotion describes workload only; it does not advance that
clock. `advance` provides the requested clock change. An idle browser does not
decay the body. The engine instead obtains absolute time from Skyrim's calendar.
Errors return `{schema:1,ok:false,error:string}` and never mutate caller state.
The input limit is 1 MiB, encoded state contains exactly 192 integer bytes,
or an exact legacy schema-1 176-byte record that is migrated on decode,
and activity quantities follow the native integration API's >0..10000 limit.
Disabled configuration is rejected explicitly rather than silently simulated.

Nutrition is separately optional and off by default. `advance` and `activity`
advance its own clock; `feed` also advances regional time before adding a meal.
Inspection operations do not advance either clock. A common optional `survival`
sample contains `available`, `enabled`, `hunger` normalized 0..1 and optional
`wellFedThreshold` (default 0.08, normalized stage-1 boundary).
Optional `modeKnown` defaults to true; false means
the provider exists but its enabled flag cannot be verified and auto must report
unavailable. This differs from an absent provider with a known disabled flag.
One sample is held over that requested interval. Source is `off`, `standalone`, `survival` or
`unavailable`. Explicit Survival without valid enabled evidence is unavailable,
preserving and hiding nutrition state rather than simulating a false link.
Auto chooses standalone when Survival is absent/disabled; enabled but unavailable
data stays unavailable. Read-only source verification, finite bounds, formulas,
consumption timing limits and the legacy codec layout are in [nutrition.md](nutrition.md).

Detector-only operations require no configuration: `movement` accepts a complete
`MovementSample` object in `sample` plus `tickSeconds`; `combat` accepts the five
booleans `ranged`, `melee`, `unarmed`, `power` and `bash`. They return `activity`.
These operations test admission decisions from supplied facts; they do not
establish that Skyrim will deliver those facts/events correctly.

MSVC CRT and Emscripten libc can round `std::exp` differently. Compare decoded
numeric state with a stated tolerance; require exact codec roundtrips within
each target and validate cross-target decode. Do not claim all output bytes are
bit-identical across architectures. The plugin's reusable tests additionally
exercise its actual WASM, scoped-preview lifecycle and actual browser/Morphbench
model deformation. Fixed NIF geometry and quantized browser TRI deltas do not
qualify RaceMenu composition, runtime skinning, visual quality or gameplay.
