"""Responsive file attribution and the actual clinic social preview."""
from copy import deepcopy
from hashlib import sha256
import json
from pathlib import Path
import unittest

from tools import pages, semantic

ROOT = Path(__file__).resolve().parents[1] / "dist"
BIO = "saeed-ghezelbash-research-education-and-clinical-decisions.html"
CLINIC = "dr-saeed-ghezelbash-aesthetic-clinic-kermanshah.html"
HOME = pages.ORIGIN + "/"
MASTER = HOME + "image-saeed-ghezelbash-portrait-master"


class DeliveryCredits(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.edition = semantic.turtle(ROOT, "graph.ttl")
        cls.profile, = pages.active_documents(pages.load_page(ROOT / "index.html"))

    def test_served_portraits_credit_the_verified_source(self):
        # The license and author come from the master, not the filename.
        # Only this specific set of reviewed rendition bytes can inherit them.
        approved = {
            "avif": "e9ff8624723da5db5cc3e6c403373ec8d87f78e961f73f86244964e516e56323",
            "webp": "d11aad26e8b16ea8e6eda2b890417ea77d1edbd6d007619790f24fe535ccce5b",
        }
        for page in ("index.html", BIO):
            doc = pages.load_page(ROOT / page)
            _, nodes = pages.collect_nodes(pages.active_documents(doc), HOME)
            master = nodes[MASTER]
            sources = {entry.strip() for srcset in doc.xpath("//picture/source/@srcset | //img/@srcset")
                       for entry in srcset.split(",")}
            for ext, digest in approved.items():
                path = "/media/images/physician/saeed-ghezelbash-portrait-768." + ext
                if page == BIO and ext == "avif" and path + " 768w" not in sources:
                    continue
                self.assertIn(path + " 768w", sources)
                self.assertEqual(sha256((ROOT / path.lstrip("/")).read_bytes()).hexdigest(), digest)
                url = pages.ORIGIN + path
                image = nodes[url + "#image"]
                self.assertIn("ImageObject", pages.types(image))
                self.assertEqual(image["url"], url)
                self.assertEqual(image["contentUrl"], url)
                self.assertEqual(image["encodingFormat"], "image/" + ext)
                self.assertEqual(image["isBasedOn"], {"@id": MASTER})
                self.assertEqual(image["creator"], {"@id": pages.DOCTOR})
                self.assertEqual(image["about"], {"@id": pages.DOCTOR})
                for prop in ("creditText", "copyrightNotice", "license", "acquireLicensePage"):
                    self.assertEqual(image[prop], master[prop])

    def test_derivatives_cannot_claim_unrelated_files_or_credits(self):
        for field, value in (("contentUrl", HOME + "media/other.webp"),
                             ("creditText", "Other person"),
                             ("license", None),
                             ("isBasedOn", {"@id": HOME + "unrelated"})):
            with self.subTest(field=field):
                data = deepcopy(self.profile)
                image = next(node for node in data["@graph"] if node["@id"].endswith("-768.webp#image"))
                if value is None:
                    del image[field]
                else:
                    image[field] = value
                payload = '<head><script type="application/ld+json">' + json.dumps(data) + '</script></head>'
                with self.assertRaisesRegex(ValueError, "Incomplete responsive portrait credit"):
                    semantic.check_profile(self.edition, payload)

    def check_clinic_preview(self, doc):
        # Check all occurrences of the reviewed card fields. A dict
        # comprehension silently discarded every value except the last.
        meta = {}
        for element in doc.xpath("//head/meta[@property or @name]"):
            key = element.get("property") or element.get("name") or ""
            if key.startswith(("og:image", "twitter:image")):
                value = element.get("content")
                self.assertTrue(value, key)
                self.assertEqual(meta.setdefault(key, value), value, "Conflicting " + key)
        url = HOME + "media/images/clinic/ghezelbash-clinic-interior-kermanshah-16x9.webp"
        self.assertTrue((ROOT / url.removeprefix(HOME)).is_file())
        for field in ("og:image", "og:image:secure_url", "twitter:image"):
            self.assertEqual(meta[field], url)
        self.assertEqual(meta["og:image:type"], "image/webp")
        self.assertEqual((meta["og:image:width"], meta["og:image:height"]), ("960", "540"))
        self.assertEqual(meta["og:image:alt"], meta["twitter:image:alt"])
        self.assertIn("کلینیک", meta["og:image:alt"])

    def test_clinic_previews_identify_the_practice(self):
        self.check_clinic_preview(pages.load_page(ROOT / CLINIC))

    def test_conflicting_clinic_image_in_either_order(self):
        doc = pages.load_page(ROOT / CLINIC)
        image = doc.xpath('//head/meta[@property="og:image"]')[0]
        duplicate = deepcopy(image)
        image.addprevious(duplicate)
        self.check_clinic_preview(doc)
        for item in (duplicate, image):
            original = item.get("content")
            item.set("content", HOME + "wrong.webp")
            with self.assertRaisesRegex(AssertionError, "Conflicting og:image"):
                self.check_clinic_preview(doc)
            item.set("content", original)
