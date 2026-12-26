"""Exercise frozen-source trust boundaries without network, Git or game inputs."""
from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
import hashlib
import importlib.util
import io
import json
from pathlib import Path
import tempfile
import threading
import unittest
from unittest import mock
import urllib.error


ROOT = Path(__file__).resolve().parents[3]
SPEC = importlib.util.spec_from_file_location(
    "lp_projection_dependency", ROOT / "src/main/python/projection.py")
assert SPEC is not None and SPEC.loader is not None
projection = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(projection)


class ProjectionDependencyTests(unittest.TestCase):
    def setUp(self) -> None:
        temporary_root = ROOT.parent / "target/dependency-tests"
        temporary_root.mkdir(parents=True, exist_ok=True)
        temporary = tempfile.TemporaryDirectory(prefix="lp-projection-test-", dir=temporary_root)
        self.addCleanup(temporary.cleanup)
        self.directory = Path(temporary.name)
        self.cache = self.directory / "cache with spaces"
        self.inputs = {
            "include/Projection.h": b"#pragma once\n// Frozen fixture header.\n",
            "src/Projection.inl": b"// implementation",
            "src/CMakeLists.txt": b"add_library(morph-matrix-projection INTERFACE)\n",
        }
        dependencies = self.directory / "dependencies"
        dependencies.mkdir()
        self.identity = {
            "schema": 2,
            "repository": "https://github.com/Vhodnoylogin/claw",
            "revision": "aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa",
            "directory": "development/common part",
            "files": {name: hashlib.sha256(data).hexdigest()
                      for name, data in self.inputs.items()},
        }
        self.manifest = dependencies / "projection-source.json"
        self.write_manifest()
        (dependencies / "projection.sha256").write_text(
            self.identity["files"][projection.HEADER] + "\n", encoding="ascii")

    def write_manifest(self) -> None:
        self.manifest.write_text(json.dumps(self.identity), encoding="utf-8")

    def download(self, request: object, *, timeout: int) -> io.BytesIO:
        self.assertGreater(timeout, 0)
        expected = ("https://raw.githubusercontent.com/Vhodnoylogin/claw/" +
                    self.identity["revision"] + "/development/common%20part/")
        self.assertTrue(request.full_url.startswith(expected))
        name = request.full_url.removeprefix(expected)
        return io.BytesIO(self.inputs[name])

    def acquire(self, **arguments: object) -> Path:
        return projection.acquire(self.cache, manifest=self.manifest, **arguments)

    def populate(self) -> Path:
        with mock.patch.object(projection.urllib.request, "urlopen", side_effect=self.download) as network:
            result = self.acquire()
        self.assertEqual(network.call_count, len(self.inputs))
        return result

    def test_download_publishes_complete_tree_and_offline_reuses_without_network(self) -> None:
        result = self.populate()
        self.assertTrue(result.is_absolute())
        self.assertEqual(result.parent, self.cache)
        self.assertEqual({path.name for path in result.iterdir()},
                         {"include", "src", "source.json"})
        for name, data in self.inputs.items():
            self.assertEqual((result / name).read_bytes(), data)
        self.assertEqual(json.loads((result / "source.json").read_text(encoding="utf-8")), self.identity)
        with mock.patch.object(projection.urllib.request, "urlopen") as network:
            self.assertEqual(self.acquire(offline=True), result)
            self.assertEqual(self.acquire(), result)
        network.assert_not_called()

    def test_corrupt_or_missing_cached_file_rejected_without_fallback(self) -> None:
        result = self.populate()
        for name in self.inputs:
            with self.subTest(name=name, state="corrupt"):
                (result / name).write_bytes(b"unexpected source")
                with mock.patch.object(projection.urllib.request, "urlopen") as network:
                    with self.assertRaisesRegex(ValueError, "missing or changed"):
                        self.acquire()
                network.assert_not_called()
                self.assertEqual((result / name).read_bytes(), b"unexpected source")
                (result / name).write_bytes(self.inputs[name])
            with self.subTest(name=name, state="missing"):
                (result / name).unlink()
                with mock.patch.object(projection.urllib.request, "urlopen") as network:
                    with self.assertRaisesRegex(ValueError, "missing or changed"):
                        self.acquire(offline=True)
                network.assert_not_called()
                self.assertFalse((result / name).exists())
                (result / name).write_bytes(self.inputs[name])

    def test_explicit_source_is_read_only_and_invalid_input_never_falls_back(self) -> None:
        source = self.directory / "explicit source"
        source.mkdir()
        for name, data in self.inputs.items():
            (source / name).parent.mkdir(exist_ok=True)
            (source / name).write_bytes(data)
        with mock.patch.object(projection.urllib.request, "urlopen") as network:
            self.assertEqual(self.acquire(source=source, offline=True), source.resolve())
            for name in self.inputs:
                with self.subTest(name=name):
                    (source / name).write_bytes(b"changed override")
                    with self.assertRaisesRegex(ValueError, "missing or changed"):
                        self.acquire(source=source)
                    self.assertEqual((source / name).read_bytes(), b"changed override")
                    (source / name).write_bytes(self.inputs[name])
            (source / "src/CMakeLists.txt").unlink()
            with self.assertRaisesRegex(ValueError, "missing or changed"):
                self.acquire(source=source)
        network.assert_not_called()
        self.assertFalse(self.cache.exists())
        self.assertFalse((source / "source.json").exists())

    def test_missing_offline_cache_never_contacts_network_or_creates_directory(self) -> None:
        with mock.patch.object(projection.urllib.request, "urlopen") as network:
            with self.assertRaisesRegex(ValueError, "absent in offline mode"):
                self.acquire(offline=True)
        network.assert_not_called()
        self.assertFalse(self.cache.exists())

    def test_interrupted_second_download_does_not_publish_partial_generation(self) -> None:
        responses = [io.BytesIO(self.inputs["include/Projection.h"]), urllib.error.URLError("interrupted")]
        with mock.patch.object(projection.urllib.request, "urlopen", side_effect=responses) as network:
            with self.assertRaises(urllib.error.URLError):
                self.acquire()
        self.assertEqual(network.call_count, 2)
        self.assertEqual(list(self.cache.iterdir()), [])
        with mock.patch.object(projection.urllib.request, "urlopen") as network:
            with self.assertRaisesRegex(ValueError, "absent in offline mode"):
                self.acquire(offline=True)
        network.assert_not_called()

    def test_oversized_or_wrong_download_is_never_published(self) -> None:
        for payload, message in ((b"bad source", "missing or changed"),
                                 (b"x" * (projection.MAX_FILE_BYTES + 1), "size limit")):
            with self.subTest(message=message):
                def download(request: object, *, timeout: int) -> io.BytesIO:
                    if request.full_url.endswith("src/CMakeLists.txt"):
                        return io.BytesIO(payload)
                    return self.download(request, timeout=timeout)
                with mock.patch.object(projection.urllib.request, "urlopen", side_effect=download):
                    with self.assertRaisesRegex(ValueError, message):
                        self.acquire()
                self.assertEqual(list(self.cache.iterdir()), [])

    def test_manifest_cannot_change_interface_pin(self) -> None:
        self.identity["files"][projection.HEADER] = "0" * 64
        self.write_manifest()
        with mock.patch.object(projection.urllib.request, "urlopen") as network:
            with self.assertRaisesRegex(ValueError, "disagrees with"):
                self.acquire()
        network.assert_not_called()
        self.assertFalse(self.cache.exists())

    def test_unpublished_snapshot_never_uses_base_revision_for_download(self):
        self.identity.update(revision=None, baseRevision="a" * 40)
        self.write_manifest()
        with mock.patch.object(projection.urllib.request, "urlopen") as network:
            with self.assertRaisesRegex(ValueError, "Local CLAW snapshot"):
                self.acquire()
        network.assert_not_called()

    def test_reviewed_implementation_change_rekeys_cache_without_changing_interface(self):
        first = self.populate()
        self.inputs["src/Projection.inl"] += b"\n// reviewed change"
        self.identity["files"]["src/Projection.inl"] = hashlib.sha256(self.inputs["src/Projection.inl"]).hexdigest()
        self.write_manifest()
        self.assertNotEqual(self.populate(), first)

    def test_malformed_manifest_is_rejected_before_network(self) -> None:
        malformed = ([], {**self.identity, "revision": 123}, {**self.identity, "files": []})
        for identity in malformed:
            with self.subTest(identity=identity):
                self.manifest.write_text(json.dumps(identity), encoding="utf-8")
                with mock.patch.object(projection.urllib.request, "urlopen") as network:
                    with self.assertRaisesRegex(ValueError, "Invalid frozen projection source manifest"):
                        self.acquire()
                network.assert_not_called()
                self.assertFalse(self.cache.exists())

    def test_simultaneous_acquisition_publishes_one_verified_generation(self) -> None:
        downloads_ready = threading.Barrier(2)

        def download(request: object, *, timeout: int) -> io.BytesIO:
            response = self.download(request, timeout=timeout)
            if request.full_url.endswith("src/CMakeLists.txt"):
                downloads_ready.wait(timeout=10)
            return response

        with mock.patch.object(projection.urllib.request, "urlopen", side_effect=download) as network:
            with ThreadPoolExecutor(max_workers=2) as builders:
                first = builders.submit(self.acquire)
                second = builders.submit(self.acquire)
                results = [first.result(timeout=15), second.result(timeout=15)]
        self.assertEqual(network.call_count, 2 * len(self.inputs))
        self.assertEqual(results[0], results[1])
        self.assertEqual(list(self.cache.iterdir()), [results[0]])
        for name, data in self.inputs.items():
            self.assertEqual((results[0] / name).read_bytes(), data)


if __name__ == "__main__":
    unittest.main()
