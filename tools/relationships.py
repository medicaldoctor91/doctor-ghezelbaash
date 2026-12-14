"""Audit the site's JSON-LD projections against the current scientific edition."""
import argparse
import json
from pathlib import Path

if __package__:
    from . import pages
else:
    import pages

require = pages.require
DOCTOR = pages.DOCTOR
HOME = pages.ORIGIN + "/"


def values(node, key):
    """Support the site's compact, explicitly prefixed and absolute properties."""
    for prefix in ("", "schema:", "https://schema.org/", "http://schema.org/"):
        yield from pages.as_list(node.get(prefix + key, []))


def refs(node, key):
    result = set()
    for value in values(node, key):
        if isinstance(value, dict):
            value = value.get("@id", value.get("@value"))
        require(value is not None, f"Missing value or identifier for {key}")
        result.add(str(value))
    return result


def compare_fields(node, expected, fields):
    for field in fields:
        require(refs(node, field) == refs(expected, field),
                f"{expected.get('@id')} has inconsistent {field}")


def owl_aliases(node):
    return refs(node, "owl:sameAs") | refs(node, "http://www.w3.org/2002/07/owl#sameAs")


def emails(node):
    return {value.removeprefix("mailto:") for value in refs(node, "email")}


def check_contacts(named, graph, entity, required):
    """Keep anonymous online inquiries distinct from the shared reception point."""
    expected = list(values(graph[entity], "contactPoint"))
    allowed = {point["@id"] for point in expected if isinstance(point, dict) and "@id" in point}
    inline = [point for point in expected if isinstance(point, dict) and "@id" not in point]
    seen = set()
    for point in values(named[entity], "contactPoint"):
        require(isinstance(point, dict), f"Invalid contactPoint for {entity}")
        if "@id" in point:
            key = point["@id"]
            require(key in allowed and key in named and key in graph, f"Unknown contactPoint {key}")
            seen.add(key)
            point, candidates = named[key], [graph[key]]
            compare_fields(point, graph[key], ("telephone",))
            require(emails(point) == emails(graph[key]), f"Inconsistent email for {key}")
        else:
            candidates = inline
            require(emails(point) or refs(point, "url") or refs(point, "telephone"),
                    f"Missing contactPoint destination for {entity}")
        # Match all projected fields against a single supported channel. Do not
        # assemble a new channel from individually valid but unrelated fields.
        fields = ("telephone", "url", "faxNumber", "contactType", "availableLanguage", "sameAs")
        require(any(pages.types(point) <= pages.types(source) and emails(point) <= emails(source)
                    and all(refs(point, k) <= refs(source, k) for k in fields)
                    for source in candidates), f"Unsupported contactPoint for {entity}")
    require(required <= seen, f"Missing shared contactPoint for {entity}")


def check_actions(named, graph, entity, links):
    """A projected action must still reach the documented recipient and destination."""
    allowed = refs(graph[entity], "potentialAction")
    for action in values(named[entity], "potentialAction"):
        key = action.get("@id") if isinstance(action, dict) else None
        require(key in allowed and key in named and key in graph, f"Unknown potentialAction for {entity}")
        node, source = named[key], graph[key]
        require(pages.types(node) == pages.types(source), f"Inconsistent action type for {key}")
        compare_fields(node, source, ("target", "recipient", "object"))
        if links is not None and pages.types(node) & {"CommunicateAction", "ViewAction", "FollowAction"}:
            require(refs(node, "target") & links, f"Missing action link for {key}")


def labels(node, key):
    """Retain the language of a projected name or title, including untagged text."""
    result = set()
    for value in values(node, key):
        lang = ""
        if isinstance(value, dict):
            lang = value.get("@language", "")
            value = value.get("@value")
        require(isinstance(value, str) and value and isinstance(lang, str),
                f"Invalid {key} label")
        result.add((value, lang.lower()))
    return result


def check_names(node, source, language):
    names = labels(node, "name")
    original = labels(source, "name")
    allowed = original.copy()
    # Removing a title is authorized only by a matching localized full name,
    # a documented short form and the separately projected title. A shared
    # surname or membership in alternateName is insufficient.
    if source["@id"] == DOCTOR:
        aliases = labels(source, "alternateName")
        projected = labels(node, "honorificPrefix")
        titles = labels(source, "honorificPrefix")
        require(all(any(t == v and (not tag or tag == k) for t, k in titles)
                    for v, tag in projected), "Unrecognized honorificPrefix")
        for title, lang in titles:
            if not lang or not ({(title, lang), (title, "")} & projected):
                continue
            for full, tag in original:
                if tag == lang and full.startswith(title + " "):
                    short = full[len(title) + 1:]
                    if {(short, lang), (short, "")} & aliases:
                        allowed.add((short, lang))
    # Explicit tags must match the source. For plain text use the document
    # language, falling back from a regional tag to its parent language.
    locale = (language or "").lower()

    def matches(text, tag):
        if tag:
            return (text, tag) in allowed
        return any(text == name and
                   (not locale or not lang or locale == lang or locale.startswith(lang + "-"))
                   for name, lang in allowed)

    require(names and all(matches(*name) for name in names),
            f"Unrecognized name for {source['@id']}")


def check_claims(named, graph, entity):
    node, source = named[entity], graph[entity]
    for field in ("alternateName", "additionalType", "jobTitle", "medicalSpecialty", "memberOf",
                  "affiliation", "award", "skills", "alumniOf", "hasCredential", "hasCertification",
                  "availableService", "makesOffer", "hasOfferCatalog"):
        require(refs(node, field) <= refs(source, field), f"Unsupported {field} for {entity}")
    for field in ("hasCredential", "hasCertification"):
        require(role_targets(node, field) == refs(node, field), f"Expected an IRI for {field}")
    for key in refs(node, "hasCredential") | refs(node, "hasCertification"):
        # A projection may link without repeating every detail of the record.
        if key not in named:
            continue
        item, original = named[key], graph.get(key, {})
        require(original and pages.types(item) <= pages.types(original),
                f"Unsupported credential type at {key}")
        for field in ("name", "identifier", "url", "recognizedBy", "issuedBy", "credentialCategory",
                      "educationalLevel", "competencyRequired", "certificationStatus", "validIn",
                      "expires", "about", "prov:wasDerivedFrom"):
            require(refs(item, field) <= refs(original, field),
                    f"Unsupported credential {field} at {key}")


def role_targets(item, role):
    # Authorship can include inline coauthors without identifiers.
    return {v.get("@id") if isinstance(v, dict) else v for v in values(item, role)}


def check_actors(named, graph, office):
    # Organization-compatible roles can still be wrongly assigned to the
    # practice. Check the actual endpoint even on a shallow projection.
    actors = {DOCTOR, office}
    for key, node in named.items():
        source = graph.get(key, {})
        for role in ("provider", "offeredBy", "author", "publisher", "reviewedBy",
                     "creator", "mainEntity", "founder", "owner"):
            # Some editorial answers and derived images are HTML-only. The
            # upgrade gate compares their roles against the previous HTML.
            if not source and role not in ("provider", "offeredBy"):
                continue
            actual = role_targets(node, role)
            expected = role_targets(source, role)
            if actual and (actual | expected) & actors:
                require(actual <= expected and actual & actors == expected & actors,
                        f"Unverified {role} at {key}")
            if role in ("provider", "offeredBy") and DOCTOR in expected:
                kind = "Service" if role == "provider" else "Offer"
                if kind in pages.types(node):
                    compare_fields(node, source, (role,))
                if role == "offeredBy" and actual:
                    require(role_targets(node, "itemOffered") == role_targets(source, "itemOffered"),
                            f"Misassigned itemOffered at {key}")
                if role == "provider" and actual:
                    require(refs(node, "serviceType") <= refs(source, "serviceType"),
                            f"Unsupported serviceType at {key}")


def check_pair(named, graph, office, links=None, *, language=None):
    doctor, practice = named.get(DOCTOR, {}), named.get(office, {})
    require({"Person", "IndividualPhysician"} <= pages.types(doctor) <= pages.types(graph[DOCTOR])
            and not pages.types(doctor) & {"Organization", "MedicalOrganization", "MedicalClinic",
                                           "PhysiciansOffice", "Hospital", "LocalBusiness"},
            "Missing physician or ambiguous physician type")
    require("PhysiciansOffice" in pages.types(practice) <= pages.types(graph[office])
            and not pages.types(practice) & {"Person", "IndividualPhysician"},
            "Missing office or ambiguous practice type")
    require(not (refs(doctor, "worksFor") & {office} or DOCTOR in refs(practice, "employee")),
            "Ownership does not establish employment")
    for entity, field in ((DOCTOR, "worksFor"), (office, "employee")):
        require(refs(named[entity], field) <= refs(graph[entity], field),
                f"Unsupported employment relationship {field}")
    # Explicit literals cannot establish identity, even when their text is
    # the correct URL. Other projections also use context-coerced strings.
    for entity, fields in ((doctor, ("owns", "practicesAt", "workLocation", "worksFor")),
                           (practice, ("owner", "founder", "employee"))):
        for field in fields:
            for value in values(entity, field):
                require(isinstance(value, str) or
                        (isinstance(value, dict) and "@id" in value and "@value" not in value),
                        f"Expected an IRI for {field}")
    for field in ("owns", "practicesAt", "workLocation"):
        require(office in refs(doctor, field) <= refs(graph[DOCTOR], field),
                f"Missing or unsupported physician {field}")
    compare_fields(practice, graph[office], ("owner", "founder", "mainEntityOfPage"))
    require(DOCTOR in refs(practice, "owner"), "Missing reciprocal ownership")

    # Resolve the practice document independently of the current article and
    # keep the care provider distinct from the office and its page.
    for key in refs(practice, "mainEntityOfPage"):
        page = named.get(key, {})
        source = graph.get(key, {})
        require(any(kind.endswith("Page") for kind in pages.types(page))
                and office in refs(page, "mainEntity"), f"Unresolved office page {key}")
        compare_fields(page, source, ("url", "mainEntity", "author", "publisher"))
    check_actors(named, graph, office)

    # A person and a practice can share a phone number or a handle. An identifier
    # is scoped by its issuer. Compare its record, not just its string value.
    for entity, other in ((DOCTOR, office), (office, DOCTOR)):
        node, expected = named[entity], graph[entity]
        check_names(node, expected, language)
        check_claims(named, graph, entity)
        compare_fields(node, expected, ("url", "telephone", "address"))
        require(emails(node) <= emails(expected), f"Unsupported email for {entity}")
        aliases = refs(node, "sameAs") | owl_aliases(node)
        other_aliases = (refs(named[other], "sameAs") | owl_aliases(named[other])
                         | refs(graph[other], "sameAs") | owl_aliases(graph[other]) | refs(graph[other], "url"))
        require(not aliases & ({other} | other_aliases),
                f"Conflicting sameAs for {entity}")
        require(aliases <= (refs(expected, "sameAs") | owl_aliases(expected))
                and owl_aliases(node) <= owl_aliases(expected), f"Unsupported sameAs for {entity}")
        check_actions(named, graph, entity, links)
        ids = refs(node, "identifier")
        require(ids and ids <= refs(expected, "identifier"), f"Misassigned identifier for {entity}")
        for key in ids:
            compare_fields(named.get(key, {}), graph[key], ("propertyID", "value", "url"))

    reception = refs(graph[office], "contactPoint")
    shared = reception & {point.get("@id") for point in values(graph[DOCTOR], "contactPoint")
                          if isinstance(point, dict)}
    check_contacts(named, graph, office, reception)
    check_contacts(named, graph, DOCTOR, shared)
    compare_fields(practice, graph[office], ("hasMap", "location", "openingHours"))
    for key, fields in (
        ("geo", ("latitude", "longitude")),
        ("address", ("addressLocality", "addressRegion", "addressCountry", "streetAddress", "postalCode")),
        ("openingHoursSpecification", ("dayOfWeek", "opens", "closes")),
    ):
        compare_fields(practice, graph[office], (key,))
        for link in refs(practice, key):
            require(link in named, f"Unresolved practice {key}")
            compare_fields(named[link], graph[link], fields)


def subject_pages(graph, office):
    """Use declared identities and canonical URLs, not slugs or document order."""
    return {url: node for node in graph.values()
            if any(t.endswith("Page") for t in pages.types(node))
            and refs(node, "mainEntity") & {DOCTOR, office}
            for url in refs(node, "url")}


def check_subject(named, reference):
    key = reference["@id"]
    page = named.get(key, {})
    require(pages.types(reference) <= pages.types(page), f"Missing or incorrect page type for {key}")
    compare_fields(page, reference, ("url", "mainEntity"))
    for node in named.values():
        if (any(t.endswith("Page") for t in pages.types(node))
                and refs(node, "url") & refs(reference, "url") and "mainEntity" in node):
            compare_fields(node, reference, ("mainEntity",))


def check_guide_links(page, named, edition, doctor):
    """Preserve documented page relationships, without freezing future articles."""
    key = page["@id"]
    original = edition.get(key)
    if not original:
        return
    # The home profile and a biography may both describe the same person.
    # The doctor's page must not become the main subject of each service page.
    profiles = refs(doctor, "mainEntityOfPage")
    require(refs(edition[DOCTOR], "mainEntityOfPage") <= profiles,
            "Missing physician profile link")
    for profile in profiles:
        item = named.get(profile, {})
        require(refs(item, "mainEntity") == {DOCTOR}, "Misassigned physician profile")
        if profile in edition:
            compare_fields(item, edition[profile], ("url",))
    for edge, reverse in (("isPartOf", "hasPart"), ("hasPart", "isPartOf")):
        for peer in refs(original, edge):
            target = edition.get(peer, {})
            if not any(t.endswith("Page") for t in pages.types(target)):
                continue
            if key not in refs(target, reverse):
                continue
            require(peer in refs(page, edge), f"Missing page {edge} {peer}")
            require(peer in named and refs(target, "url") == refs(named[peer], "url"),
                    f"Wrong destination for {peer}")


def validate(root):
    source = json.loads((root / "graph.jsonld").read_bytes())
    _, graph = pages.collect_nodes([source], HOME)
    doctor = graph[DOCTOR]
    offices = refs(doctor, "owns") & refs(doctor, "practicesAt")
    require(offices, "No physician-owned practice in the published graph")
    subjects = {office: subject_pages(graph, office) for office in offices}
    checked = 0
    for file in root.rglob("*.html"):
        url = pages.ORIGIN + pages.route(file.relative_to(root))
        doc = pages.load_page(file)
        _, named = pages.collect_nodes(pages.active_documents(doc), url)
        links = {pages.address(href, url) for href in doc.xpath(
            "//body//a[not(ancestor::template or ancestor-or-self::*[@hidden])]/@href"
        )}
        try:
            for item in named.values():
                if (url in refs(item, "url") and DOCTOR in refs(item, "author")
                        and any(t.endswith("Page") for t in pages.types(item))):
                    check_guide_links(item, named, graph, named.get(DOCTOR, {}))
            for office in offices:
                if url in subjects[office]:
                    check_subject(named, subjects[office][url])
                if (office in named or office in refs(named.get(DOCTOR, {}), "practicesAt")
                        or url in subjects[office]):
                    check_pair(named, graph, office, links, language=doc.get("lang"))
                    checked += 1
        except (ValueError, KeyError) as error:
            raise ValueError(f"{url}: {error}") from error
    require(checked, "No active practice projections found")
    return checked


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("dist", type=Path)
    print(f"Verified {validate(cli.parse_args().dist)} physician/practice projections.")
