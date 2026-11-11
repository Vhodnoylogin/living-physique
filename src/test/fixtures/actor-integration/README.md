# Actor integration qualification fixture

This original, test-only fixture is separate from the runtime package. It has
two persistent stationary male humanoids in QASmoke and one startup quest. The
quest waits at most 120 half-second updates for loaded actors, a connected
Living Physique provider and tracked actor states. It freezes only its two
expendable actors, snapshots six regional conditions, submits exactly one
`SubmitActivityFor(Trained, "smithing", 100)` and observes cached results.
It never writes SKEE morphs or changes actor-base weight. Player and control
conditions must stay unchanged. Explicit skip/refusal/timeout traces are not a
passing result; `API_OBSERVED_NOT_FULL_PASS` still needs the independent SKEE and
numerical checks in the external subject plan. Nothing runs in the game here.

Use a disposable **new game** and explicit test settings with all NPCs enabled,
nutrition off and the intended male HIMBO profile. Ordinary production defaults
do not enable NPCs. Keep those settings and oracle outside the fixture/runtime
package. Do not enable other activities, move the player or reuse a save with
existing physiological state during this narrow case. A successful read of the
`LivingPhysique.Morphs` key is storage evidence; it does not prove rendered geometry
or automatic crafting capture. The artificial 100-unit integration action is a
bounded API test, not 100 game crafting actions.

`recipe.json` contains only original field edits and vanilla template identities.
`build.py` reads the owner's external Skyrim.esm, creates an external seed with
the two own NPC bases/references, serializes it to generated Spriggit YAML, adds
the original quest declaration, compiles the PSC with explicit imports, then
deserializes and independently reads the final records/VMAD. A second Spriggit
text/binary roundtrip must preserve the verified wiring. Game templates, tools,
PEX, ESP, generated YAML and build reports stay in a new external directory or
ignored target; third-party game payloads are never committed here.

```text
python src/test/fixtures/actor-integration/build.py --out <NEW-BUILDS-DIR> \
  --esm <OWNER-SKYRIM.ESM> --compiler <CAPRICA.EXE> --spriggit <SPRIGGIT.EXE> \
  --flags <TESV_PAPYRUS_FLAGS.FLG> --import-path <VANILLA-PSC-DIR> \
  --api <REPOSITORY>/src/main/papyrus/LivingPhysique.psc \
  --translation-cache <EXISTING-Spriggit.Yaml.Skyrim/0.41.0>
```

The optional translation cache is copied into the isolated build TEMP; no tool
installation or live files are changed. The builder emits `build-report.json`
with input/output hashes, command logs, exact local identities and verification
facts. Its package contains only the fixture ESP/PEX. Install separately under
the coordinated Polygon/Foundation slot; this builder never installs, starts a
game, writes MO2 or submits an order.

Resolve final full reference/base IDs from the actual installed load order.
Local bases are 000800/000801, persistent references 000900/000901, quest 000820.
The only master is Skyrim.esm. The native DLL and matching production API PEX are
separate required subject inputs, not an ESP master.
