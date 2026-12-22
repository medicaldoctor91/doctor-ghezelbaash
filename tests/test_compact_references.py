"""Check compact relationship syntax against the actual RDF, including negative cases."""
from copy import deepcopy
import json
from pathlib import Path
import unittest

from lxml import html

from tests.inline_resources import inline_resources
from tools import claim_edges, pages
from tools.relationships import DOCTOR, HOME, refs

DIST = Path(__file__).resolve().parents[1] / "dist"
CLINIC = HOME + "dr-saeed-ghezelbash-aesthetic-clinic-kermanshah"
SCHEMA = "http://schema.org/"


def named_label(node, nodes):
    """Lexical labels describe their targets. They cannot introduce an additional entity."""
    if "Offer" in pages.types(node):
        service, = refs(node, "itemOffered")
        return "ارائهٔ " + named_label(nodes[service], nodes)
    if "Answer" in pages.types(node):
        question, = (n for n in nodes.values() if "Question" in pages.types(n)
                     and node["@id"] in refs(n, "acceptedAnswer"))
        return "پاسخ به " + named_label(question, nodes)
    for prop in ("name", "headline", "serviceType", "alternateName"):
        if prop in node:
            return pages.literal(pages.as_list(node[prop])[0])
    raise ValueError("Unnamed resource")


def check_labels(doc, url):
    docs = pages.active_documents(doc)
    _, nodes = pages.collect_nodes(docs, url)
    expected = set()

    def check(value):
        if isinstance(value, list):
            for child in value:
                check(child)
        elif isinstance(value, dict):
            context = value.get("@context")
            if isinstance(context, dict):
                for key, spec in context.items():
                    if not isinstance(spec, dict) or spec.get("@type") != "@vocab":
                        continue
                    source = value["@id"]
                    raw = value[key]
                    if isinstance(raw, dict) and "@set" in raw:
                        raw = raw["@set"]
                    for text in pages.as_list(raw):
                        if isinstance(text, dict):
                            continue
                        target = context[text]
                        pages.require(target in nodes and named_label(nodes[target], nodes) == text,
                                      f"Wrong label or dangling resource on {url}")
                        expected.add((source, SCHEMA + key, target))
            for child in value.values():
                check(child)

    check(docs)
    if expected:
        expanded = {(s, p, o) for s, p, kind, o, _ in claim_edges.statements(doc, url) if kind == "IRI"}
        pages.require(expected <= expanded, f"Wrong expanded links on {url}")


def sample(term="practicesAt"):
    return {
        "@context": "https://schema.org",
        "@graph": [
            {"@id": DOCTOR, "@type": "Person", "name": "Doctor",
             "@context": {term: {"@id": SCHEMA + term, "@type": "@vocab"}, "Clinic": CLINIC},
             term: "Clinic"},
            {"@id": CLINIC, "@type": "PhysiciansOffice", "name": "Clinic"}]}


def page(graph, body=""):
    return html.document_fromstring(
        f'<html><head><script type="application/ld+json">{json.dumps(graph)}</script></head>'
        f'<body><span itemscope itemtype="https://schema.org/Person" itemid="{DOCTOR}">'
        f'{body}</span></body></html>')


class CompactResourceTests(unittest.TestCase):
    def test_actual_iri_and_its_label(self):
        for f in sorted(DIST.rglob("*.html")):
            doc = pages.load_page(f)
            url = pages.ORIGIN + pages.route(f.relative_to(DIST))
            with self.subTest(path=f.name):
                check_labels(doc, url)
                if doc.xpath("//*[@about or @resource or @rev]"):
                    list(inline_resources(doc, url))

    def test_labels_are_not_identifiers_or_plain_strings(self):
        graph = sample()
        check_labels(page(graph), HOME)
        _, nodes = pages.collect_nodes([graph], HOME)
        self.assertEqual(refs(nodes[DOCTOR], "practicesAt"), {CLINIC})
        for label, target in (("Unrelated", CLINIC), ("Clinic", DOCTOR),
                              ("Clinic", HOME + "missing"), ("Clinic", "https://example.org/")):
            with self.subTest(label=label, target=target):
                bad = deepcopy(graph)
                node = bad["@graph"][0]
                node["@context"].pop("Clinic")
                node["@context"][label] = target
                node["practicesAt"] = label
                with self.assertRaises(ValueError):
                    check_labels(page(bad), HOME)
        graph["@graph"][0]["@context"]["practicesAt"]["@id"] = SCHEMA + "owns"
        with self.assertRaises(ValueError):
            check_labels(page(graph), HOME)

    def test_compact_set_and_ordinary_list(self):
        subjects = [HOME + "one", HOME + "two"]
        graph = sample()
        physician = graph["@graph"][0]
        physician["@context"]["subjectOf"] = {"@id": SCHEMA + "subjectOf", "@type": "@id"}
        for values in (subjects, {"@set": subjects}):
            physician["subjectOf"] = values
            _, nodes = pages.collect_nodes([graph], HOME)
            actual = {(k, v) for s, p, k, v, _ in claim_edges.statements(page(graph), HOME)
                      if s == DOCTOR and p == SCHEMA + "subjectOf"}
            self.assertEqual(actual, {("IRI", x) for x in subjects})
            self.assertEqual(refs(nodes[DOCTOR], "subjectOf"), set(subjects))
        for wrong in ({"@set": []}, {"@set": subjects * 2}, {"@set": subjects, "name": "extra"},
                      {"@set": ["one", {"@value": subjects[1]}]}):
            physician["subjectOf"] = wrong
            with self.assertRaises(ValueError):
                pages.collect_nodes([graph], HOME)

    def test_role_shortcuts_and_literal_sets_fail(self):
        from tests.test_clinical_connections import check_named_links

        for role in ("author", "publisher", "provider", "offeredBy", "hasCredential",
                     "owner", "founder", "reviewedBy", "identifier", "instructor", "creator"):
            with self.subTest(role=role), self.assertRaisesRegex(ValueError, "explicit"):
                pages.collect_nodes([sample(role)], HOME)
        for qualified in (True, False):
            data = sample()
            subject = data["@graph"][0]
            if qualified:
                subject["@context"]["subjectOf"] = {"@id": SCHEMA + "subjectOf", "@type": "@id"}
            subject["subjectOf"] = {"@set": [HOME + "one", HOME + "two"]}
            _, nodes = pages.collect_nodes([data], HOME)
            if qualified:
                self.assertEqual(len(check_named_links(page(data), HOME, nodes)), 2)
            else:
                with self.assertRaisesRegex(ValueError, "Unresolved"):
                    check_named_links(page(data), HOME, nodes)

    def test_explicit_inline_resource(self):
        target = HOME + "topic"
        graph = {"@context": "https://schema.org", "@id": DOCTOR, "knowsAbout": {"@id": target}}
        rdfa = (f'<span about="{DOCTOR}" property="https://schema.org/knowsAbout" '
                f'resource="{target}"></span>')
        md = f'<link itemprop="knowsAbout" href="{target}">'
        for ok in (rdfa, md):
            self.assertEqual(list(inline_resources(page(graph, ok), HOME)), [(DOCTOR, "knowsAbout", target)])
        for bad in (rdfa + md, rdfa + rdfa, rdfa.replace(DOCTOR, CLINIC), rdfa.replace(target, CLINIC),
                    rdfa.replace("knowsAbout", "provider"), rdfa.replace("resource=", "content="),
                    "<template>" + rdfa + "</template>", '<span hidden>' + rdfa + '</span>'):
            with self.subTest(markup=bad), self.assertRaises(ValueError):
                list(inline_resources(page(graph, bad), HOME))
        graph["knowsAbout"] = target
        with self.assertRaises(ValueError):
            list(inline_resources(page(graph, rdfa), HOME))
