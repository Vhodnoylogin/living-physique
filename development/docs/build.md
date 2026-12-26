# Build and package

Use Python 3.10 or newer, CMake 3.25 or newer and an x64 C++23 compiler. The
SKSE DLL needs Windows/MSVC and the pinned external SDK below. Offline core and
configuration tests can be built with `LP_BUILD_PLUGIN=OFF` without game SDKs.
All builds require the header-only `nlohmann_json` CMake package. Dependencies
remain external. This release uses a verified local projection snapshot.
Pass `--offline` to prevent any resolver network access. The commands here
build files without installing mods or launching Skyrim.

Production sources and resources live in `development/src/main/`; test sources live in
`development/src/test/`. Generated files belong under ignored `target/` or an explicit
external build directory. A directory inside the source tree outside `target/`,
or a game/mod/overwrite/download destination, is refused by the Python tools.

## Source companion

The matching source ZIP includes `upstream/` beside `development/`. Use an x64
Visual Studio developer shell with CMake and Ninja on PATH. Provide the
official external RaceMenu header identified below. The dependency command
verifies the inventory, unpacks the pinned CommonLib SDK, supplies OpenVR
and builds the six CMake dependencies in an empty work directory. It writes
a candidate local configuration. Merge it into an existing `build.local.json`
or copy it when creating a fresh checkout.

```powershell
python -B development/tools/build_dependencies.py --skee-header "<SKEE>/IPluginInterface.h"
Copy-Item -LiteralPath target/deps/build.local.json -Destination build.local.json -ErrorAction Stop
python -B development/tools/build.py all --source-sdk --offline --reproducible --jobs 4 --build-dir target/native
```

The repository alone omits the `upstream/` source companion. In that case
supply the external inputs below. Skyrim, SKSE, SkyUI, the RaceMenu runtime,
mod manager profiles, Papyrus compiler, Spriggit, the compiler toolchain
and Emscripten are separate installations. No game directory is a build output.

## External inputs

- The CLAW-owned numerical evaluator uses interface `morph_matrix::v1`.
  The complete input directory must contain `include/Projection.h`,
  `src/Projection.inl` and `src/CMakeLists.txt`, with the LF bytes recorded in
  [projection-source.json](../src/main/dependencies/projection-source.json).
  [projection.sha256](../src/main/dependencies/projection.sha256) independently
  pins the public header. Implementation and build hashes identify this release.
  The snapshot came from local work based on CLAW `9ed12c0`. Its `revision`
  is null because the base commit alone does not contain these files.
  Point `projectionDir` or `--projection-dir` at the supplied snapshot root
  or at a matching `development/common part` checkout. With CMake use
  `-DLP_PROJECTION_DIR=<directory>` and `-DLP_DEPENDENCIES_OFFLINE=ON`.
  Both native and WebAssembly builds validate the same three inputs with the
  [shared resolver](../src/main/python/projection.py). They compile the
  templates separately with strict floating-point settings. The CLAW mod
  is unnecessary at runtime.

  The resolver rejects mismatched overrides. Automatic download is available
  only for a manifest with a full immutable upstream revision. A locally
  pinned snapshot must be provided explicitly. A branch tip or an arbitrary
  sibling checkout is never selected automatically.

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
  "projectionDir": "<verified CLAW projection root>",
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
PEX. The compiler's account, host and timestamp fields are blanked in our
Skyrim 3.2 PEX metadata. This keeps the source basename, indexed strings,
line records and bytecode intact. The compiler can still emit different string
table orderings across invocations. Reuse one validated API PEX for both game
archives. No game script directory is used as output.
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

## Rebuild the two release variants

Start with the native build above. For a full build add the Papyrus compiler,
flags, source imports, SkyUI public headers and Spriggit 0.41 to your ignored
configuration as described in [mcm.md](mcm.md). Keep the two game packages
on one compiled API. The commands below use the native output directly under
`target/native` with the single-configuration Ninja generator.

```powershell
python -B development/tools/build.py mcm --build-dir target/component
python -B development/src/test/python/run_suite.py --native target/native --component target/component/mcm
python -B development/tools/package.py --build-dir target/native --script target/component/mcm/Scripts/LivingPhysique.pex --require-api --output target/package/LivingPhysique-0.2.0-SE-Core.zip
python -B development/tools/package.py --build-dir target/native --mcm-dir target/component/mcm --require-api --output target/package/LivingPhysique-0.2.0-SE-With-MCM.zip
```

Core can also use a standalone compilation of LivingPhysique.psc. The
`--component` argument to the suite is optional for developers working
without the SkyUI build inputs. The Python suite reports missing historical
fixtures as skips. Those scenarios require the original external input
sets and are separate from the [December release checks](release-0.2.0.md).

For the [editor](../morphbench-plugin/src/main/docs/build.md), use Emscripten
6.0.13, its runtime notices and the same compiled dependency prefix. In a
fresh source companion, the editor's `jsonInclude` points to
`target/deps/prefix/include` and `projectionDir` to `upstream/projection`,
both relative to the companion root. Use absolute paths in the editor's
own ignored configuration. Run `python -B build.py --offline` from
`development/morphbench-plugin`. There is no reason to update the source
lock when reproducing this version. See the [gallery recipe](../tools/gallery/README.md)
for isolated preview checks.

## Comparing repeated Papyrus builds

Copy each pair of the authored PEX files into its own temporary directory.
Run `PapyrusAssembler.exe LivingPhysique -D` and
`PapyrusAssembler.exe LivingPhysiqueMCM -D` in each directory. Compare the
resulting listings from the product root with

```text
python -B development/src/test/python/compare_pex_listings.py <tested-listings> <rebuilt-listings>
```

The helper compares these specific scripts after sorting declaration blocks
and renaming jump labels consistently. It preserves operation order and
branch destinations. It is useful when matching source and toolchain produce
different PEX table orderings. A successful comparison is separate from
running the exact PEX files in the game.
