"""Acquire the exact CLAW-owned numeric source; never inspect a sibling checkout."""
from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path
import re
import tempfile
import urllib.error
from urllib.parse import quote
import urllib.request
import sys

ROOT = Path(__file__).resolve().parents[3]
MANIFEST = ROOT / "src/main/dependencies/projection-source.json"
HEADER = "include/Projection.h"
FILES = {HEADER, "src/Projection.inl", "src/CMakeLists.txt"}
MAX_FILE_BYTES = 1024 * 1024


def load_manifest(path: Path = MANIFEST) -> dict:
    identity = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(identity, dict) or "revision" not in identity:
        raise ValueError("Invalid frozen projection source manifest")
    revision = identity["revision"] if identity["revision"] is not None else identity.get("baseRevision")
    if (identity.get("schema") != 2 or
            identity.get("repository") != "https://github.com/Vhodnoylogin/claw" or
            not isinstance(revision, str) or not re.fullmatch(r"[0-9a-f]{40}", revision) or
            identity.get("directory") != "development/common part" or
            not isinstance(identity.get("files"), dict) or
            set(identity.get("files", {})) != FILES):
        raise ValueError("Invalid frozen projection source manifest")
    if any(not isinstance(v, str) or not re.fullmatch(r"[0-9a-f]{64}", v)
           for v in identity["files"].values()):
        raise ValueError("Invalid projection digest")
    if identity["files"][HEADER] != (path.parent / "projection.sha256").read_text(encoding="ascii").strip():
        raise ValueError("Projection source manifest disagrees with projection.sha256")
    return identity


def verify(directory: Path, identity: dict) -> Path:
    for name, expected in identity["files"].items():
        path = directory / name
        if not path.is_file() or hashlib.sha256(path.read_bytes()).hexdigest() != expected:
            raise ValueError(f"Pinned projection input missing or changed: {path}")
    return directory


def acquire(cache: Path, *, source: Path | None = None, offline: bool = False,
            manifest: Path = MANIFEST) -> Path:
    identity = load_manifest(manifest)
    if source is not None:
        return verify(source.resolve(), identity)
    # Content-addressed generation: no branch tip, Git index or installed CLAW state.
    digest = hashlib.sha256(json.dumps(identity, sort_keys=True).encode("utf-8")).hexdigest()
    cache = cache.resolve()
    destination = cache / digest
    if destination.exists():
        return verify(destination, identity)  # Corruption is an error, never silently repaired.
    if offline:
        raise ValueError("Frozen projection cache is absent in offline mode; supply --source-dir")
    if identity["revision"] is None:
        raise ValueError("Local CLAW snapshot: supply --source-dir pointing to the reviewed common part")
    cache.mkdir(parents=True, exist_ok=True)
    base = ("https://raw.githubusercontent.com/Vhodnoylogin/claw/" + identity["revision"] +
            "/" + quote(identity["directory"]) + "/")
    # Publish only a complete, verified generation. Interrupted/network failures leave no usable cache.
    with tempfile.TemporaryDirectory(prefix=".projection-", dir=cache) as temporary:
        staging = Path(temporary) / "source"
        staging.mkdir()
        for name in identity["files"]:
            request = urllib.request.Request(base + name, headers={"User-Agent": "LivingPhysique-build"})
            with urllib.request.urlopen(request, timeout=30) as response:
                data = response.read(MAX_FILE_BYTES + 1)
            if len(data) > MAX_FILE_BYTES:
                raise ValueError(f"Projection download exceeds size limit: {name}")
            (staging / name).parent.mkdir(exist_ok=True)
            (staging / name).write_bytes(data)
        verify(staging, identity)
        (staging / "source.json").write_text(json.dumps(identity, indent=2) + "\n", encoding="utf-8")
        try:
            staging.rename(destination)
        except OSError:
            # Another simultaneous builder may have published the same immutable generation.
            if not destination.is_dir():
                raise
        return verify(destination, identity)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--cache-dir", required=True, type=Path)
    parser.add_argument("--source-dir", type=Path, help="Explicit offline input containing the pinned CLAW include and src directories")
    parser.add_argument("--offline", action="store_true", help="Forbid network access; require cache or explicit input")
    args = parser.parse_args()
    try:
        print(acquire(args.cache_dir, source=args.source_dir, offline=args.offline))
        return 0
    except (ValueError, OSError, urllib.error.URLError) as error:
        print(f"Projection dependency failed: {error}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
