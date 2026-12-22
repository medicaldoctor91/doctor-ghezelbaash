"""Cross-check named in-page relations independently from JSON-LD.

Only the small, explicit RDFa form in rendered HTML is an alternative
spelling of a secondary link. No primary credit can use this path.
"""
from collections import Counter
from tools import claim_edges, microdata, pages

SCHEMA = "https://schema.org/"
SITE = pages.ORIGIN + "/"
SECONDARY = {"availableService", "makesOffer", "knowsAbout", "subjectOf",
             "availableChannel", "offers"}


# A typed RDFa subject must already exist, with the same role, in both
# Microdata and JSON-LD. These predicates are secondary associations only.
TYPED = {
    "Service": {"availableChannel", "subjectOf", "offers"},
    "IndividualPhysician": {"availableService", "knowsAbout"},
    "Answer": {"about"},
    "Question": {"about"},
    "CourseInstance": {"about"},
    "CreativeWork": {"about"},
}


def inline_resources(doc, url):
    """Yield subject, short predicate and object IRI, without merging duplicates."""
    roles = Counter()
    subjects = set()
    for _, s, properties in claim_edges.microdata_scopes(doc, url):
        subjects.add(s)
        for prop, element in properties:
            if microdata.is_link(element):
                key = claim_edges.schema_key(prop) or prop
                target = microdata.value(element, url)
                roles[s, key, target] += 1
                yield s, key, target
    # Full absolute predicate and entity URLs only. No base or vocabulary overrides.
    extra = doc.xpath('//*[@about or @resource or @rev or @typeof]')
    if not extra:
        return
    pages.require(not doc.xpath('//base|//*[@prefix and not(self::html)]')
                  and not any("https:" in el.get("prefix").split() for el in doc.xpath("//html[@prefix]")), "Ambiguous RDFa base or prefix")
    triples = {(s, p, obj) for s, p, kind, obj, _ in claim_edges.statements(doc, url) if kind == "IRI"}
    named = {(s, claim_edges.schema_key(p), obj) for s, p, obj in triples}
    types = {(s, claim_edges.schema_key(obj)) for s, p, obj in triples
             if p == "http://www.w3.org/1999/02/22-rdf-syntax-ns#type"}
    for el in extra:
        keys = {"about", "property", "resource"}
        if "typeof" in el.attrib:
            keys.add("typeof")
        pages.require(el.tag == "span" and set(el.keys()) == keys
                      and not (len(el) or el.text) and el.xpath("ancestor::body")
                      and not el.xpath("ancestor::template|ancestor::noscript|ancestor::*[@hidden or @inert]"),
                      f"Unexpected inline statement on {url}")
        subject, prop, target = (el.get(attr) for attr in ("about", "property", "resource"))
        key = prop.removeprefix(SCHEMA)
        edge = (subject, key, target)
        allowed = SECONDARY
        if "typeof" in el.attrib:
            ty = el.get("typeof")
            kind = ty.removeprefix(SCHEMA)
            owner = el.xpath("ancestor::*[@itemscope][1]")
            pages.require(ty == SCHEMA + kind and (subject, kind) in types and owner
                          and owner[0].get("itemid") == subject
                          and ty in owner[0].get("itemtype", "").split(),
                          f"Unverified inline subject type on {url}")
            allowed = TYPED.get(kind, set())
        pages.require(prop == SCHEMA + key and key in allowed and subject in subjects
                      and subject.startswith(SITE) and target.startswith(SITE)
                      and not any(c.isspace() for c in subject + target)
                      and edge in named and not roles[edge], f"Unexpected or repeated RDFa edge on {url}: {edge}")
        if key in {"availableService", "makesOffer", "knowsAbout"}:
            pages.require(subject == pages.DOCTOR, "Misplaced physician resource")
        if key in {"offers", "availableChannel"}:
            pages.require(subject != pages.DOCTOR, "Misplaced service resource")
        roles[edge] += 1
        yield edge
