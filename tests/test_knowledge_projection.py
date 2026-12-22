"""Resolve the physician's knowledge claims by subject and term, in each format."""
from pathlib import Path
import unittest
from urllib.parse import urljoin

from tests.inline_resources import inline_resources
from tools import claim_edges, microdata, pages, strict_json

ROOT = Path(__file__).resolve().parents[1] / "dist"
SITE = pages.ORIGIN + "/"
BIO = "saeed-ghezelbash-research-education-and-clinical-decisions"
SKILLS = ("botulinum-toxin-injection", "dermal-filler-injection", "subcision", "thread-lifting",
          "hyaluronidase-filler-revision-complication-management")
TOPICS = {
    "botox": "botulinum-toxin-aesthetic-treatment",
    "filler": "facial-and-lip-dermal-filler",
    "thread-lift": "thread-lift",
    "subcision-for-tethered-acne-scars": "subcision",
    "hyaluronidase-filler-dissolution-limitations": "hyaluronidase-and-filler-revision",
    "mesobotox-and-borderline-treatments": "mesobotox",
}


def knowledge(slug):
    url = SITE + slug
    page = pages.load_page(ROOT / ((slug or "index") + ".html"))
    rows = list(claim_edges.statements(page, url))
    linked = {(kind, lexical) for s, p, kind, _, lexical in rows
              if s == pages.DOCTOR and claim_edges.schema_key(p) == "knowsAbout"}
    inline = {("IRI", obj) for s, key, obj in inline_resources(page, url)
              if s == pages.DOCTOR and key == "knowsAbout"}
    inline.update(("literal", microdata.value(el, url))
                  for _, s, props in claim_edges.microdata_scopes(page, url) if s == pages.DOCTOR
                  for prop, el in props if (claim_edges.schema_key(prop) or prop) == "knowsAbout"
                  and not microdata.is_link(el))
    return linked, inline, rows


class KnowledgeProjection(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        doc = strict_json.loads((ROOT / "graph.jsonld").read_bytes())
        cls.nodes = {urljoin(SITE, n["@id"]): n for n in doc["@graph"]}
        cls.known = {urljoin(SITE, n["@id"]) for n in cls.nodes[pages.DOCTOR]["knowsAbout"]}

    def test_profile_terms_match_the_biography(self):
        home, _, rows = knowledge("")
        biography, micro, _ = knowledge(BIO)
        for skill in SKILLS:
            with self.subTest(skill=skill):
                iri = SITE + "skill-" + skill
                self.assertIn(iri, self.known)
                name, = [v["@value"] for v in self.nodes[iri]["name"] if v.get("@language") == "fa"]
                self.assertIn(("IRI", iri), home)
                self.assertIn(("literal", name), biography)
                self.assertIn(("literal", name), micro)
                self.assertIn((iri, "name", name), {(s, claim_edges.schema_key(p), text)
                                                    for s, p, _, _, text in rows})
                self.assertTrue(any(s == iri and p == claim_edges.RDF_TYPE and k == "IRI"
                                    and claim_edges.schema_key(v) == "DefinedTerm"
                                    for s, p, k, v, _ in rows))

    def test_article_procedure_id_is_already_a_physician_topic(self):
        for slug, procedure in TOPICS.items():
            with self.subTest(page=slug):
                iri = SITE + "procedure-" + procedure
                linked, inline, rows = knowledge(slug)
                self.assertIn(iri, self.known)
                self.assertIn(("IRI", iri), linked)
                self.assertIn(("IRI", iri), inline)
                self.assertTrue(any(s in {SITE + slug + "#article", SITE + slug + "#webpage"}
                                    and claim_edges.schema_key(p) == "about" and k == "IRI" and v == iri
                                    for s, p, k, v, _ in rows))
