# Build and package

Use Python 3.10 or newer, CMake 3.25 or newer and an x64 C++23 compiler. The
SKSE DLL needs Windows/MSVC and the pinned external SDK below. Offline core and
configuration tests can be built with `LP_BUILD_PLUGIN=OFF` without game SDKs.
All builds require the header-only `nlohmann_json` CMake package. Dependencies
remain external. Configuration downloads only the two frozen projection files
when their generated cache is absent; use `--offline` to forbid this. Commands
never install mods or launch Skyrim.

Production sources and resources live in `development/src/main/`; test sources live in
`development/src/test/`. Generated files belong under ignored `target/` or an explicit
external build directory. A directory inside the source tree outside `target/`,
or a game/mod/overwrite/download destination, is refused by the Python tools.

## External inputs

- The CLAW-owned shared numerical matrix evaluator consists of
  `src/main/cpp/shared/Projection.h` and its CMake interface target. The required
  signed endpoint S implementation comes from CLAW revision
  `c2ce5497ea70393e9a88ada5ba9fd72ea6802ebb` (header SHA256
  `3004482a0bc1cd861f968678700650c1616666b78942fbf90352b5952a011790`);
  the CMake interface target remains unchanged. The required
  source identities are the two SHA256 files below; the earlier primitive-only
  dependency from commit `48b8d4f5984b1eb4b7940af3330e88d97af08bd6` does not satisfy
  this evaluator pin. Native and
  Morphbench WASM builds verify both files against the two `.sha256` pins.
  `projection-source.json` records the canonical repository, full commit and
  file hashes, cross-checked against those pins. The native-owned standard-library
  Python resolver `development/src/main/python/projection.py` is used by both consumers.
  It downloads only these two files from immutable commit URLs, verifies the
  complete pair, then atomically publishes a content-addressed cache generation.
  Every reuse checks both files; corrupt/incomplete caches fail without fallback
  or silent repair. A `source.json` receipt records upstream identity. No branch
  tip, Git status or sibling repository is consulted. Both game DLLs still compile
  the same header-only `morph-matrix-projection` target independently.
  Native cache: `<build-dir>/_deps/projection/<manifest-digest>`; WASM cache:
  `<output-parent>/dependencies/projection/<manifest-digest>`.
  Supply `--projection-dir <path/to/shared>` or local `projectionDir` for explicit
  read-only inputs containing **both** pinned files. This override never downloads
  or repairs files. With CMake directly use `-DLP_PROJECTION_DIR=<path/to/shared>`;
  `-DLP_DEPENDENCIES_OFFLINE=ON` requires a valid cache or override. A first
  offline build without either fails clearly. To prepare an offline input:

  ```text
  python development/src/main/python/projection.py --cache-dir target/dependencies/projection
  python development/tools/build.py all --offline --projection-dir <printed-directory>
  ```

  For normal builds no CLAW checkout is required. End users only need the DLL.

- CommonLibSSE-NG 9.1.0, revision
  `0c95630c29ff98f64caeea83c29ca373cf93e58b` in
  <https://github.com/Vhodnoylogin/CommonLibSSE-NG>. This is parent
  `a898f469851c464d05137bb74b069dd234897643` plus the authorized Papyrus
  object-array tag-mask correction. Archive SHA256:
  `ae915dc622a91b3ea126e3db58de7a4afcaee110d5b7b6dbccc20d42aa40101a`.
- Populate its OpenVR submodule at
  `60eb187801956ad277f1cae6680e3a410ee0873b` before building. An empty
  `extern/openvr` is insufficient for the universal SE/AE/VR target.
- Official RaceMenu `skee64/IPluginInterface.h`, SKSE64Plugins revision
  `9ebcb733e17be695f994cd2e9cc383043446bc02`. Required SHA256:
  `875410dd22230f76a014a6841004e7d346f5fa1c748cfff695f9f495234da277`.
  The header is a compile-time input; RaceMenu remains a separate runtime mod.
- An external CMake dependency prefix providing `spdlog`, `fmt`, `directxtk`,
  `directxmath`, `rapidcsv.h` and `nlohmann_json`. The local qualified prefix uses
  fmt 12.2.0 and spdlog 1.17.0, static Release libraries with dynamic MSVC CRT
  (`/MD`). Use one consistent dependency prefix and compiler.

CMake validates two SDK sentinel hashes and the official SKEE header hash. The
sentinels catch the known parent/revision mismatch; they are not a whole-tree
provenance audit. Obtain the declared SDK revision and preserve its source
identity separately.

The default CMake path builds CommonLib from source with every Skyrim runtime
enabled. CommonLib's tests, Xbyak, instruction patch safety fetch and automatic
prebuilt downloads are disabled. Living Physique does not patch instructions.
An optional precompiled `CommonLibSSE.lib` can avoid rebuilding the SDK. The
qualified local artifact has SHA256
`7c66d088b907afaed5786ac11922dd5d721d452d1a66dac657a7bfa568368d5a`,
was built with MSVC 19.51.36256.0, `/MD`, SE/AE/VR enabled, Xbyak and patch safety
disabled. CMake requires MSVC 19.51 and verifies that artifact hash. It accepts
Release-like builds only; Debug requires a source SDK build. An independently
qualified rebuild can supply its recorded `LP_COMMONLIB_LIBRARY_SHA256`.

## Local setup and commands

Keep absolute machine paths in ignored root `build.local.json`:

```json
{
  "cmake": "<CMake installation>/bin/cmake.exe",
  "generator": "Visual Studio 18 2026",
  "commonlib": "<populated pinned CommonLib source>",
  "prefix": "<external dependency prefix>",
  "skeeHeader": "<official header directory>/IPluginInterface.h",
  "commonlibLibrary": "<optional qualified SDK build>/Release/CommonLibSSE.lib",
  "papyrusCompiler": "<optional Skyrim SE Papyrus compiler>/PapyrusCompiler.exe",
  "papyrusFlags": "<matching compiler flags>/TESV_Papyrus_Flags.flg"
}
```

Omit `commonlibLibrary` to compile SDK source. Omit `generator` to use CMake's
default. For Ninja, launch the x64 Visual Studio developer shell first and set
`generator` to `Ninja`; its compiler and linker environment must already exist.

Run from the repository root:

```text
python development/tools/build.py all
python development/tools/build.py configure --source-sdk
python development/tools/build.py build
python development/tools/build.py test
python development/tools/build.py papyrus
python development/tools/build.py package
```

`all` configures, builds and runs offline tests. If `papyrusCompiler` is supplied,
it also compiles the standalone Papyrus API using `papyrusFlags`; both inputs
must exist. It does not package. The
default build directory is `target/native`, configuration `Release`. Use
`--build-dir` to isolate another build; use a fresh build directory when changing
the generator, compiler, CRT or SDK mode. `--source-sdk` affects configuration.
The separate build and test commands use the already configured build tree.

For an offline, repeatable Release with MSVC 19.51 or newer, configure a fresh
directory using the same compiler, SDK and frozen dependency inputs:

```text
python development/tools/build.py all --reproducible --offline --projection-dir <verified-inputs> --build-dir <fresh-directory> --jobs 1
```

The equivalent CMake option is `LP_REPRODUCIBLE_RELEASE=ON`. It maps diagnostic
paths from the source and build directories and the configured dependencies to
stable names, and enables deterministic compilation and linking for Release.
Run reference builds serially and compare the resulting DLL and archives by
SHA-256. Packaging also requires identical compiled Papyrus and optional MCM inputs.

The `papyrus` command does not require CMake. It invokes the configured compiler
with `LivingPhysique.psc`, `-f=<flags>`, `-i=<source directory>` and
`-o=<target/papyrus>` as separate arguments, from `development/src/main/papyrus`. It creates
the output directory and verifies that the compiler produced a refreshed Skyrim
PEX. No game script directory is used as output.
Actor-typed signatures require external Bethesda/SKSE script sources. Import
search order is this product's `development/src/main/papyrus`, then the directories listed
in optional `papyrusImports` (an array in build.local.json). Without that array,
the flags file's parent directory is used. Imported scripts are neither copied
into this repository nor emitted or redistributed by the packaging command.

To build only the independent simulation/configuration layer:

```text
python development/tools/build.py all --core-only --build-dir target/core
```

The direct CMake equivalents also require Python 3.10+ and use `-DLP_BUILD_PLUGIN=OFF` and
`-DCMAKE_PREFIX_PATH=<prefix>`. Plugin builds additionally supply
`LP_COMMONLIB_DIR`, `LP_SKEE_HEADER` and optionally `LP_COMMONLIB_LIBRARY`.
Targets are `LivingPhysique`, `living-physique-core-tests` and
`living-physique-config-tests`. CTest reports test failures and missing tests as
errors. These are source-level tests; compilation and CTest do not establish
SE, AE or VR game acceptance.

SDK, dependency prefix and compiler identities must still match the reviewed
external inputs. Compiler and linker upgrades require a new reference build.
Downloaded dependency source stays in generated output; no new source
redistribution licence is implied.

## Runtime archive

`package.py` requires the built x64 DLL, authored
`development/src/main/resources/settings.json`, at least one `profiles/*.json`, and dependency
notice text at `development/src/main/resources/NOTICES` (a single text file or directory),
plus the exact dependency licence texts and provenance under
`development/src/main/resources/licenses`. Every licence text is checked against its
recorded SHA256 before packaging. If authored `USER.md` exists, it
is included as the brief user instructions. No sources, developer instructions,
test files, external mod assets or build trees are copied into the payload.

The default output is `target/package/Living Physique - Activity-Driven Body Morphs.zip` containing:

```text
SKSE/Plugins/LivingPhysique.dll
SKSE/Plugins/LivingPhysique/settings.json
SKSE/Plugins/LivingPhysique/profiles/*.json
Scripts/LivingPhysique.pex                 (only when compiled)
NOTICES.txt                              (single authored notice)
NOTICES/*                                (exact dependency texts/provenance)
USER.md                                  (when authored)
```

The optional Papyrus API is included only when a compiled Skyrim PEX with a
valid header exists at `target/papyrus/LivingPhysique.pex`. Override that location
with `package.py --script <compiled-file>`. `--require-api` makes an absent PEX
an error. A missing PEX is explicitly reported in the package manifest as an
unavailable Papyrus API; source PSC files are never substituted or shipped as
runtime support. Compile the authored API with the separate Papyrus toolchain
before making a package that promises it. For a local package that requires the
API, run `python development/tools/package.py --require-api` after compilation.

The adjacent `.manifest.json` records the DLL hash, every runtime
payload hash, maintained source hashes, API inclusion status and the explicit
absence of game qualification. The ZIP is reopened and its content checked
against every input after creation. Packaging itself does not run tests, install
anything or publish an archive.
