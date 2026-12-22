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
    extra = doc.xpath('//*[@about or @resource or @rev]')
    if not extra:
        return
    pages.require(not doc.xpath('//base|//*[@prefix and not(self::html)]')
                  and not any("https:" in el.get("prefix").split() for el in doc.xpath("//html[@prefix]")), "Ambiguous RDFa base or prefix")
    named = {(s, claim_edges.schema_key(p), obj)
             for s, p, kind, obj, _ in claim_edges.statements(doc, url) if kind == "IRI"}
    for el in extra:
        pages.require(el.tag == "span" and set(el.keys()) == {"about", "property", "resource"}
                      and not (len(el) or el.text) and el.xpath("ancestor::body")
                      and not el.xpath("ancestor::template|ancestor::noscript|ancestor::*[@hidden or @inert]"),
                      f"Unexpected inline statement on {url}")
        subject, prop, target = (el.get(attr) for attr in ("about", "property", "resource"))
        key = prop.removeprefix(SCHEMA)
        edge = (subject, key, target)
        pages.require(prop == SCHEMA + key and key in SECONDARY and subject in subjects
                      and subject.startswith(SITE) and target.startswith(SITE)
                      and not any(c.isspace() for c in subject + target)
                      and edge in named and not roles[edge], f"Unexpected or repeated RDFa edge on {url}: {edge}")
        if key in {"availableService", "makesOffer", "knowsAbout"}:
            pages.require(subject == pages.DOCTOR, "Misplaced physician resource")
        if key in {"offers", "availableChannel"}:
            pages.require(subject != pages.DOCTOR, "Misplaced service resource")
        roles[edge] += 1
        yield edge
