"""Verify edits, including failure cases, only on disposable distribution copies."""
from hashlib import sha256
import json
from pathlib import Path
import shutil
from tempfile import TemporaryDirectory
import unittest

from tools import seal
from tools.check_dist_dependencies import Document, run
from tools.quality import diff

DIST = Path(__file__).resolve().parents[1] / "dist"


class ReleaseTests(unittest.TestCase):
    def clone(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        return shutil.copytree(DIST, Path(temp.name) / "dist")

    def test_readonly_idempotent(self):
        self.assertFalse(seal.plan(DIST))

    def test_expansion_and_review_only(self):
        root = self.clone()
        extra = root / "more.html"
        content = b'<!doctype html><html lang="en"><title>Test only</title><h1>Test</h1></html>'
        extra.write_bytes(content)
        self.assertIn(seal.MANIFEST, seal.plan(root))
        self.assertEqual(diff(DIST, root)["added"], ["more.html"])
        seal.refresh(root)
        self.assertFalse(seal.plan(root))
        self.assertEqual(extra.read_bytes(), content)
        self.assertEqual(diff(DIST, root)["changed"], ["integrity-manifest.json"])

    def test_metadata_follows_edited_shapes_without_regenerating_content(self):
        root = self.clone()
        path = root / "shapes.ttl"
        content = path.read_bytes() + b'\n# review fixture\n'
        path.write_bytes(content)
        self.assertEqual(diff(DIST, root)["changed"], ["shapes.ttl"])
        updates = seal.refresh(root)
        self.assertEqual(updates[-1], seal.MANIFEST)
        self.assertEqual(path.read_bytes(), content)
        expected = sha256(content).hexdigest().encode()
        for name in ("dcat.ttl", "croissant.json", "datapackage.json", "_worker.js", "integrity-manifest.json"):
            self.assertIn(expected, (root / name).read_bytes(), name)
        self.assertEqual(diff(DIST, root)["changed_static_text"], [])
        self.assertEqual(run(root, seal.SITE)["status"], "PASS")

    def test_manifest_cannot_include_itself_or_have_static_worker_identity(self):
        root = self.clone()
        path = root / "_worker.js"
        path.write_text(path.read_text().replace('"runtimeIdentity":true', '"runtimeIdentity":false'))
        with self.assertRaisesRegex(ValueError, "runtime identity"):
            seal.refresh(root)

    def test_reject_links_outside_payload(self):
        root = self.clone()
        (root / "external").symlink_to(DIST / "index.html")
        with self.assertRaisesRegex(ValueError, "Unsafe"):
            seal.refresh(root)

    def test_no_silent_provenance_repair(self):
        root = self.clone()
        p = root / "doi-policy.json"
        value = json.loads(p.read_bytes())
        value["currentArchive"]["doi"] = "test"
        p.write_text(json.dumps(value))
        with self.assertRaisesRegex(ValueError, "scientific"):
            seal.refresh(root)

    def test_missing_integrity_survives_parser_for_rejection(self):
        doc = Document("untrusted", seal.SITE)
        doc.feed('<script src="/a.js"></script><link href="/b.css" rel="stylesheet">')
        self.assertEqual([a["integrity"] for a in doc.integrity], ["", ""])

    def test_rehashing_does_not_hide_missing_sri_or_visible_change(self):
        root = self.clone()
        file = root / "index.html"
        page = file.read_text()
        file.write_text(page.replace(' integrity="', ' data-omitted="', 1).replace("</body>", "test</body>", 1))
        seal.refresh(root)
        self.assertEqual(diff(DIST, root)["changed_static_text"], ["index.html"])
        self.assertTrue(any(e["check"] == "sri" for e in run(root, seal.SITE)["errors"]))
