"""Derivatives must remain tied to exact source bytes, including during sealing."""
from copy import deepcopy
from hashlib import sha256
import json
from pathlib import Path
import shutil
from tempfile import TemporaryDirectory
import unittest

from tools.check_dist_dependencies import read_worker_literals
from tools.encoded_variants import codec, validate_bindings
from tools.precompress import compile_variants
from tools import seal


class EncodedVariantTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        source = b"id,assertion\n1,unchanged source content\n" * 10
        entry = dict(bytes=len(source), sha256=sha256(source).hexdigest(), mediaType="text/csv", encodings={})
        files = {"/fixture.csv": source}
        for coding in ("gzip", "br"):
            data = codec(source, coding, compress=True)
            digest = sha256(data).hexdigest()
            path = f"/assets/encoded/fixture.csv-{coding}.{digest[:12]}.bin"
            files[path] = data
            entry["encodings"][coding] = dict(path=path, bytes=len(data), sha256=digest, sourceSha256=entry["sha256"])
        cls.fixture = {"/fixture.csv": entry}, files

    def test_exact_bytes_and_fingerprints_are_verified(self):
        registry, files = deepcopy(self.fixture)
        self.assertEqual(len(validate_bindings(registry, files.__getitem__)), 2)
        name = registry["/fixture.csv"]["encodings"]["gzip"]["path"]
        files[name] = bytes([files[name][0] ^ 1]) + files[name][1:]
        with self.assertRaisesRegex(ValueError, "size/hash"):
            validate_bindings(registry, files.__getitem__)

    def test_reassigning_all_source_measurements_cannot_hide_stale_encoded_content(self):
        registry, files = deepcopy(self.fixture)
        files["/fixture.csv"] = files["/fixture.csv"].replace(b"unchanged", b"different")
        source = files["/fixture.csv"]
        entry = registry["/fixture.csv"]
        entry.update(bytes=len(source), sha256=sha256(source).hexdigest())
        for variant in entry["encodings"].values():
            variant["sourceSha256"] = entry["sha256"]
        with self.assertRaisesRegex(ValueError, "does not decode to its exact source"):
            validate_bindings(registry, files.__getitem__)

    def test_missing_and_misnamed_derivatives_fail(self):
        for failure in ("missing", "renamed", "foreign"):
            registry, files = deepcopy(self.fixture)
            variant = registry["/fixture.csv"]["encodings"]["br"]
            if failure == "missing":
                del files[variant["path"]]
            elif failure == "renamed":
                variant["path"] = variant["path"].replace(variant["sha256"][:12], "0" * 12)
            else:
                variant["path"] = "/outside.bin"
            with self.assertRaisesRegex(ValueError, "Missing encoded|Invalid encoded path"):
                validate_bindings(registry, files.__getitem__)

    def test_explicit_compiler_preserves_source_and_removes_only_registered_old_derivatives(self):
        with TemporaryDirectory() as temp:
            root = Path(temp)
            (root / "fixture.csv").write_bytes(self.fixture[1]["/fixture.csv"])
            entry = {k: v for k, v in self.fixture[0]["/fixture.csv"].items() if k != "encodings"}
            (root / "_worker.js").write_text("export default createMediaRangeWorker(" + json.dumps({"/fixture.csv": entry}) + ",{});\n")
            compile_variants(root)
            first, _ = read_worker_literals((root / "_worker.js").read_text())
            old = {v["path"] for v in first["/fixture.csv"]["encodings"].values()}
            source = (root / "fixture.csv").read_bytes() + b"2,new reviewed source\n"
            (root / "fixture.csv").write_bytes(source)
            marker = root / "assets/encoded/unrelated.bin"
            marker.write_bytes(b"not a registered derivative")
            compile_variants(root)
            current, _ = read_worker_literals((root / "_worker.js").read_text())
            checked = validate_bindings(current, lambda path: (root / path.lstrip("/")).read_bytes())
            self.assertEqual(len(checked), 2)
            self.assertEqual((root / "fixture.csv").read_bytes(), source)
            self.assertEqual(marker.read_bytes(), b"not a registered derivative")
            self.assertTrue(all(not (root / path.lstrip("/")).exists() for path in old))

    def test_seal_refuses_source_changes_before_any_write(self):
        dist = Path(__file__).resolve().parents[1] / "dist"
        with TemporaryDirectory() as temp:
            root = shutil.copytree(dist, Path(temp) / "dist")
            file = root / "clinical-passages.jsonl"
            file.write_bytes(file.read_bytes() + b"\n")
            before = {name: (root / name).read_bytes() for name in ("_worker.js", "integrity-manifest.json", "dcat.ttl", "datapackage.json")}
            with self.assertRaisesRegex(ValueError, "Stale encoded source binding"):
                seal.refresh(root)
            self.assertEqual(before, {name: (root / name).read_bytes() for name in before})
