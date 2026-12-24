# Rebuild the workbench

Run the commands here from the editor directory at development/src/main/morphbench-plugin.
The build uses the enclosing Living Physique checkout. The native-source.json lock
covers 18 native inputs, the projection and the external JSON headers. The revision
in this lock identifies the reviewed native baseline. Unrelated commits leave the
input lock unchanged. The external build report identifies the packaging revision.

Use Python 3.12+, an external Emscripten SDK with C++23/libc++ support and the exact
nlohmann/json headers used by the native build. Generated output stays in `target/`
or in an explicit external build directory.

Create ignored `build.local.json` with the external dependency paths:

```json
{
  "emscripten": "<emsdk>/upstream/emscripten/em++.bat",
  "jsonInclude": "<native-prefix>/include",
  "runtimeNotices": {
    "Emscripten": "<actual external SDK licence>",
    "LLVM/libc++": "<actual external SDK runtime licence>"
  }
}
```

For a normal build use python build.py. Supply --config followed by an absolute JSON
path to keep configuration outside the checkout. Old nativeSource settings may only
refer to the directory containing this product. Remove obsolete overrides.

When native inputs change, first review and commit them. Then refresh the lock
explicitly in a separate commit.

```powershell
python build.py --pin-source --pin-only
python build.py
```

The workbench lock records its reviewed Living Physique source revision. Both WASM and native builds compile
the same numeric evaluator from CLAW's portable `Projection.h` at commit
`c2ce5497ea70393e9a88ada5ba9fd72ea6802ebb`, SHA256
`3004482a0bc1cd861f968678700650c1616666b78942fbf90352b5952a011790`.
The native checkout supplies both reviewed SHA256 pins and `projection-source.json`.
The workbench pins those files and the native `src/main/python/projection.py`
resolver before executing it. That same resolver downloads just the two pinned
files from immutable commit URLs into `<output-parent>/dependencies/projection`.
No sibling CLAW checkout is consulted. Both files are checked on every cache reuse,
including during a deliberate relock. Downloads publish only a complete checked
pair; a corrupted existing cache fails without silent repair.
Use `--offline` to prohibit downloads and require a valid existing cache, or
`--projection-dir` / local `projectionDir` for explicit read-only inputs containing
both `Projection.h` and `CMakeLists.txt`. An invalid override fails without fallback.
Other SDK/header dependencies still need to exist externally. This freezes
projection inputs; it does not promise identical binaries from different toolchains.

Ordinary builds reject a missing or changed dependency lock. A recorded Git revision
identifies its origin; the complete pinned file hashes are authoritative when other
files in the native repository advance. The builder verifies every shared input
and JSON header before compilation, rejects changes to either or to authored UI
assets during compilation, and records the compiler command/version, JSON headers,
runtime asset hashes and final archive identity in `target/build-report.json`.
The compiler maps the Living Physique source, JSON include and Projection roots
to stable diagnostic names. With the same toolchain and inputs, moving these
trees to a different directory preserves the generated WebAssembly and ZIP.

Emscripten produces one local classic `kernel.js` script containing the compiled
WASM bytes. `SINGLE_FILE`, synchronous compilation and `DYNAMIC_EXECUTION=0` avoid
fetching a `.wasm` file or requiring JavaScript evaluation permission. The module
factory is `LivingPhysiqueModule`; its C ABI exports only the JSON workbench entry,
response size and allocation functions. Exceptions are caught by the C++ protocol
boundary. Memory starts at 16 MiB and is capped at 64 MiB.

Native actor selectors and scheduling settings remain in the configuration when
the matrix editor validates, replays and exports `settings.json`. They configure
the SKSE adapter; the browser uses its explicit manual clock and does not compile
the native worker, actor registry or deferred application queue into WebAssembly.

The package contains runtime HTML/CSS/JS/JSON only. It excludes source bundles,
compilers, game assets and test inputs. `notices.json` retains exact dependency
licence texts; no product licence grant is invented. A successful build is not
native/WASM arithmetic equivalence or a browser/game qualification result; run the
separate offline verification and actual Morphbench preview checks.
