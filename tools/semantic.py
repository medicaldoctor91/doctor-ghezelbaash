"""Offline semantic integrity checks on the actual website, without a build."""
import argparse
import csv
from datetime import date
from hashlib import sha256
from html.parser import HTMLParser
from pathlib import Path
import re
from urllib.parse import urlsplit

from pyshacl import validate
from rdflib import BNode, Graph, Literal, Namespace, RDF, URIRef
from rdflib.compare import isomorphic
from rdflib.namespace import DCTERMS

if __package__:
    from . import strict_json
else:
    import strict_json


SITE = Namespace("https://www.ghezelbaash.ir/")
SC = Namespace("https://schema.org/")
DOC = SITE["#saeed-ghezelbash"]
VOID = Namespace("http://rdfs.org/ns/void#")


def require(condition, message):
    if not condition:
        raise ValueError(message)


def local_jsonld(text, base):
    """Forbid context lookups in untrusted changes before handing data to RDFLib."""
    def check(obj):
        if isinstance(obj, list):
            for child in obj:
                check(child)
        if isinstance(obj, dict):
            context = obj.get("@context")
            for item in context if isinstance(context, list) else [context]:
                require(item is None or isinstance(item, dict), "Remote JSON-LD context")
            require("@import" not in obj, "JSON-LD @import is not local")
            for child in obj.values():
                check(child)

    check(strict_json.loads(text))
    return Graph().parse(data=text, format="json-ld", publicID=str(base))


class EmbeddedGraph(HTMLParser):
    """Collect closed inline JSON-LD in the head or the primary article after its title.

    A body script in a footer, template, or secondary article is not evidence of
    early delivery. The fetch probe separately checks completeness in a byte window.
    """
    def __init__(self):
        super().__init__()
        self.documents = []
        self.head = False
        self.main = False
        self.article = 0
        self.titled = False
        self.inert = 0
        self.current = None

    def handle_starttag(self, tag, attrs):
        if tag in ("template", "noscript"):
            self.inert += 1
        if self.inert:
            return
        if tag == "head":
            self.head = True
        if tag == "body":
            self.head = False
        if tag == "main":
            self.main = True
        if tag == "article" and self.main:
            self.article += 1
            if self.article == 1:
                self.titled = False
        if tag == "script" and (self.head or (self.main and self.article == 1 and self.titled)):
            attrs = dict(attrs)
            media = (attrs.get("type") or "").partition(";")[0].strip().lower()
            if media == "application/ld+json" and "src" not in attrs:
                self.current = []

    def handle_data(self, data):
        if self.current is not None:
            self.current.append(data)

    def handle_endtag(self, tag):
        if tag in ("template", "noscript"):
            self.inert = max(0, self.inert - 1)
        elif not self.inert and tag == "head":
            self.head = False
        elif not self.inert and tag == "h1" and self.article == 1:
            self.titled = True
        elif not self.inert and tag == "article":
            self.article = max(0, self.article - 1)
        elif not self.inert and tag == "main":
            self.main = False
            self.article = 0
        elif tag == "script" and self.current is not None:
            self.documents.append("".join(self.current))
            self.current = None


def profile_links(main):
    """Allow page-local shortcuts only when the edition substantiates each edge."""
    # A named ImageObject and its published media URL describe the same image.
    # Google accepts actual image URLs on image/logo and expects url inside an
    # ImageObject. Preserve the named edges as RDF as well; do not infer images
    # for unrelated people, practices, publications or external resources.
    subjects = {DOC} | {office for office in main.objects(DOC, SC.owns)
                        if (office, SC.owner, DOC) in main}
    for image in main.subjects(RDF.type, SC.ImageObject):
        if (image, SC.creator, DOC) not in main:
            continue
        for url in main.objects(image, SC.contentUrl):
            if not isinstance(url, URIRef) or not str(url).startswith(str(SITE)):
                continue
            yield image, SC.url, url
            for subject in subjects:
                for field in (SC.image, SC.logo):
                    if (subject, field, image) in main:
                        yield subject, field, url
    for page in main.objects(DOC, SC.mainEntityOfPage):
        if (page, RDF.type, SC.ProfilePage) not in main or (page, SC.mainEntity, DOC) not in main:
            continue
        if (page, SC.url, URIRef(str(SITE))) not in main:
            continue
        for text in main.objects(page, SC.description):
            if isinstance(text, Literal):
                yield DOC, SC.description, text
        for image in main.objects(page, SC.primaryImageOfPage):
            if (DOC, SC.image, image) in main:
                for url in main.objects(image, SC.contentUrl):
                    if isinstance(url, URIRef):
                        yield DOC, SC.image, url
        for paper in main.objects(DOC, SITE["ontology/researchOutput"]):
            if (paper, RDF.type, SC.ScholarlyArticle) in main and (paper, SC.author, DOC) in main:
                yield page, SC.mentions, paper


def check_embedded(main, html):
    """Compare the whole scientific graph. Audit any homepage-only additions."""
    reader = EmbeddedGraph()
    reader.feed(html)
    reader.close()
    matches = []
    for text in reader.documents:
        try:
            candidate = local_jsonld(text, SITE)
        except ValueError:
            # Supplemental scripts with external contexts are verified by pages.py.
            continue
        if len(candidate) < len(main):
            continue
        extras = {t for t in profile_links(main) if t in candidate and t not in main}
        for triple in extras:
            candidate.remove(triple)
        if len(candidate) == len(main) and isomorphic(main, candidate):
            matches.append(extras)
    require(len(matches) == 1, "Missing, duplicate or inconsistent active homepage graph")
    return matches[0]


def csv_graph(path):
    def iri(token):
        require(bool(urlsplit(token).scheme), f"Expected an absolute RDF IRI: {token}")
        return URIRef(token)

    def node(token):
        if token.startswith("_:"):
            require(len(token) > 2, "Empty blank node ID")
            return BNode(token[2:])
        return iri(token)

    graph = Graph()
    seen = set()
    with path.open(encoding="utf-8", newline="") as fp:
        rows = csv.reader(fp, strict=True)
        columns = "row_id subject predicate object object_kind datatype language".split()
        require(next(rows) == columns, "Unexpected entity-facts.csv fields")
        for row in rows:
            key, subj, pred, obj, kind, dt, lang = row
            digest = sha256("\0".join(row[1:]).encode()).hexdigest()
            require(key == "sha256:" + digest and key not in seen,
                    f"Invalid or repeated RDF row_id at CSV line {rows.line_num}")
            seen.add(key)
            if kind == "literal":
                term = Literal(obj, lang=lang or None, datatype=iri(dt) if dt else None)
            else:
                require(not dt and not lang, f"Literal attributes on {kind}")
                require(kind == ("blank" if obj.startswith("_:") else "iri"),
                        f"Invalid RDF object_kind at CSV line {rows.line_num}")
                term = node(obj)
            graph.add((node(subj), iri(pred), term))
    require(len(seen) == len(graph), "Duplicate RDF facts in CSV")
    return graph


def service_lists(g):
    """Find the physician's lists of services, ignoring unrelated item lists."""
    for node in g.subjects(RDF.type, SC.ItemList):
        if (node, DCTERMS.subject, DOC) not in g and (node, SC.about, DOC) not in g:
            continue
        if any((g.value(entry, SC.item) or entry, RDF.type, SC.Service) in g
               for entry in g.objects(node, SC.itemListElement)):
            yield node


def entries_of(g, catalog):
    entries = set(g.objects(catalog, SC.itemListElement))
    size = g.value(catalog, SC.numberOfItems, any=False)
    require(entries and (size is None or int(str(size)) == len(entries)),
            f"Empty list or incorrect numberOfItems in {catalog}")
    for entry in entries:
        yield g.value(entry, SC.item, any=False) or entry


def offer_leaves(g, catalog, stack=()):
    require(catalog not in stack, f"Cyclic offer catalog {catalog}")
    for item in entries_of(g, catalog):
        if (item, RDF.type, SC.OfferCatalog) in g:
            yield from offer_leaves(g, item, stack + (catalog,))
        else:
            yield catalog, item


def check_catalogs(g):
    """Compare the physician's actual offers, not global service counts.

    Availability is an explicit clinical assertion. A specialty, topic or
    referral link alone must never require a claim that care is provided.
    """
    offers = set(g.objects(DOC, SC.makesOffer))
    advertised = {item for root in g.objects(DOC, SC.hasOfferCatalog)
                  for _, item in offer_leaves(g, root)}
    require(offers and advertised == offers, "Offer catalog and physician offers differ")
    listed = {item for catalog in service_lists(g) for item in entries_of(g, catalog)}
    require(listed == set(g.objects(DOC, SC.makesOffer / SC.itemOffered)),
            "Physician service lists and offered items differ")


def shape_result(data, shapes):
    # The local shape document is executable input. Its queries must stay local.
    for query in shapes.objects(None, URIRef("http://www.w3.org/ns/shacl#select")):
        require(not re.search(r"(?i)\bSERVICE\s+(?:SILENT\s+)?(?:<|\?|\$|\w+:)", str(query)),
                "Federated SHACL query")
    return validate(data, shacl_graph=shapes, inference="none",
                    do_owl_imports=False, advanced=False, js=False)


def turtle(root, name):
    return Graph().parse(data=(root / name).read_bytes(), format="turtle",
                         publicID=str(SITE[name]))


def jsonld(root, name):
    return local_jsonld((root / name).read_text(encoding="utf-8"), SITE[name])


def data_union(root, main):
    void = turtle(root, "void.ttl")
    count = void.value(SITE["graph.jsonld/dataset"], VOID.triples, any=False)
    require(count is not None and int(str(count)) == len(main),
            "VoID triple count differs from the published graph")
    main += void
    main += turtle(root, "dcat.ttl")
    main += jsonld(root, "provenance.jsonld")
    return main


def responsive_portraits(main):
    """Delivery variants of the credited master, without changing archived RDF.

    Only these two responsive resources may inherit the photographer's
    attribution. Their byte and srcset bindings are checked at delivery.
    """
    master = SITE['image-saeed-ghezelbash-portrait-master']
    if not ((master, RDF.type, SC.ImageObject) in main and
            (master, SC.creator, DOC) in main and (master, SC.about, DOC) in main):
        return {}
    result = {}
    for ext in ('avif', 'webp'):
        resource = SITE['media/images/physician/saeed-ghezelbash-portrait-768.' + ext]
        image = URIRef(str(resource) + '#image')
        claims = {(image, RDF.type, SC.ImageObject), (image, SC.url, resource),
                  (image, SC.contentUrl, resource), (image, SC.isBasedOn, master),
                  (image, SC.encodingFormat, Literal('image/' + ext)),
                  (image, SC.about, DOC), (image, SC.creator, DOC)}
        for field in (SC.creditText, SC.copyrightNotice, SC.license, SC.acquireLicensePage):
            value = main.value(master, field, any=False)
            if value is None:
                return {}
            claims.add((image, field, value))
        result[image] = claims
    return result


def verified_catalog_rows(profile, main):
    """Match anonymous clinical ListItems to complete reference rows, including their positions."""
    verified, used = Graph(), set()
    roots = set(profile.objects(DOC, SC.hasOfferCatalog))
    if not roots:
        return verified
    require(len(roots) == 1 and roots == set(main.objects(DOC, SC.hasOfferCatalog)),
            "Incorrect profile catalog")
    root, = roots
    groups = set(main.objects(root, SC.itemListElement))
    require(groups and set(profile.objects(root, SC.itemListElement)) == groups,
            "Profile catalog lost a clinical group")
    # Consultations are direct offers outside the visible clinical directory.
    direct = {SITE['aesthetic-medical-consultation-offer'],
              SITE['free-online-aesthetic-initial-consultation-offer']}
    expected = set(profile.objects(DOC, SC.makesOffer)) - direct
    for group in groups:
        require((group, RDF.type, SC.OfferCatalog) in profile, "Missing catalog group")
        rows = set(profile.objects(group, SC.itemListElement))
        require(rows, "Empty profile offer group")
        for row in rows:
            require(isinstance(row, BNode), "Invalid profile offer list entry")
            values = set(profile.objects(row, SC.item))
            require(len(values) == 1, "Expected a single item per offer entry")
            offer, = values
            require(offer in expected and offer not in used
                    and (offer, RDF.type, SC.Offer) in profile
                    and (offer, SC.offeredBy, DOC) in profile, "Wrong or reused catalog offer")
            candidates = [ref for ref in main.objects(group, SC.itemListElement)
                          if (ref, SC.item, offer) in main]
            require(len(candidates) == 1, "Unverified clinical catalog membership")
            facts = set(profile.predicate_objects(row))
            require(facts == set(main.predicate_objects(candidates[0]))
                    and {k for k, _ in facts} == {RDF.type, SC.position, SC.item}
                    and (RDF.type, SC.ListItem) in facts, "Changed clinical listing or position")
            require(set(profile.subject_predicates(row)) == {(group, SC.itemListElement)},
                    "Unexpected link to anonymous catalog member")
            used.add(offer)
            verified.add((group, SC.itemListElement, row))
            for key, value in facts:
                verified.add((row, key, value))
    require(used == expected, "Missing catalog offer")
    return verified


def check_profile(main, html):
    """Check all RDF in the compact projection. Verify coauthors and anonymous catalog rows separately."""
    reader = EmbeddedGraph()
    reader.feed(html)
    reader.close()
    require(len(reader.documents) == 1, "Missing or duplicate active profile graph")
    profile = local_jsonld(reader.documents[0], SITE)
    check_profile_serialization(strict_json.loads(reader.documents[0]))
    allowed = set(profile_links(main))
    responsive = responsive_portraits(main)
    for claims in responsive.values():
        allowed.update(claims)
        if any((subject, None, None) in profile for subject, _, _ in claims):
            require(all(t in profile for t in claims), "Incomplete responsive portrait credit")
    extras = set()
    for s, p, obj in profile:
        if isinstance(s, BNode) or isinstance(obj, BNode):
            continue
        if (s, p, obj) not in main:
            require((s, p, obj) in allowed, f"Unsupported profile claim {s} {p} {obj}")
            extras.add((s, p, obj))

    def anonymous_authors(graph):
        # Blank labels cannot be compared across serializations. Compare each
        # cited paper's entire author list, including named and unnamed people.
        result = Graph()
        for paper in profile.subjects(RDF.type, SC.ScholarlyArticle):
            for author in graph.objects(paper, SC.author):
                result.add((paper, SC.author, author))
                if isinstance(author, BNode):
                    for statement in graph.triples((author, None, None)):
                        result.add(statement)
        return result

    authors = anonymous_authors(profile)
    require(isomorphic(authors, anonymous_authors(main)), "Different paper authors")
    catalog_rows = verified_catalog_rows(profile, main)
    require(all(t in authors or t in catalog_rows for t in profile if any(isinstance(v, BNode) for v in t)),
            "Unverified anonymous profile claim")
    home = URIRef(str(SITE))
    roots = {s for s in profile.subjects(SC.url, home) if (s, RDF.type, SC.ProfilePage) in profile}
    require(len(roots) == 1, "Expected a unique homepage profile")
    page = roots.pop()
    require(set(profile.objects(page, SC.mainEntity)) == {DOC}
            and (DOC, SC.mainEntityOfPage, page) in profile
            and (DOC, RDF.type, SC.Person) in profile, "Wrong homepage subject")
    for role in (SC.author, SC.publisher, SC.reviewedBy):
        require((page, role, DOC) in profile, f"Missing physician {role}")
    for field in (SC.identifier, SC.alternateName, SC.sameAs):
        require(set(profile.objects(DOC, field)) == set(main.objects(DOC, field)),
                f"Missing or conflicting physician identity field {field}")
    identifier_subjects = {DOC}
    identifier_subjects.update(office for office in main.objects(DOC, SC.owns)
                               if (office, SC.owner, DOC) in main
                               and any((office, RDF.type, kind) in main
                                       for kind in (SC.PhysiciansOffice, SC.MedicalClinic)))
    identifier_subjects.update(paper for paper in profile.subjects(RDF.type, SC.ScholarlyArticle)
                               if (paper, SC.author, DOC) in main)
    for subject in identifier_subjects:
        require(set(profile.objects(subject, SC.identifier)) == set(main.objects(subject, SC.identifier)),
                f"Incomplete profile identifiers {subject}")
        for identifier in main.objects(subject, SC.identifier):
            for predicate in (RDF.type, SC.propertyID, SC.value, SC.url):
                require(set(profile.objects(identifier, predicate)) == set(main.objects(identifier, predicate)),
                        f"Incomplete profile identifier {identifier}")
    # Validate the type even if it vanished along with the attribution.
    # Projected role edges define the scope independently of the type being
    # checked. Mere mentions and unprojected records do not require expansion.
    for kind, incoming, outgoing in (
        (SC.ImageObject, (SC.image, SC.logo, SC.primaryImageOfPage), (SC.contentUrl, SC.creator)),
        (SC.Service, (SC.itemOffered, SC.providesService), (SC.provider, SC.availableChannel, SC.offers)),
    ):
        selected = {obj for edge in incoming for obj in profile.objects(None, edge)}
        selected.update(subject for edge in outgoing for subject in profile.subjects(edge, None))
        for key in selected:
            if (key, RDF.type, kind) in main:
                require((key, RDF.type, kind) in profile, f"Missing projected type {kind} on {key}")

    image_subjects = {DOC} | {office for office in main.objects(DOC, SC.owns)
                              if (office, SC.owner, DOC) in main}
    for image in profile.subjects(RDF.type, SC.ImageObject):
        if image in responsive:
            # Already checked every required fact against the exact master.
            continue
        for field in (SC.creator, SC.contentUrl):
            require(set(profile.objects(image, field)) == set(main.objects(image, field)),
                    f"Incomplete image attribution {image} {field}")
        # Exact source support was checked above. Require each documented
        # credit field without forcing every language variant into the page.
        for field in (SC.creditText, SC.copyrightNotice, SC.license, SC.acquireLicensePage):
            if (image, field, None) in main:
                require((image, field, None) in profile, f"Missing image credit {image} {field}")
        urls = {url for url in main.objects(image, SC.contentUrl)
                if isinstance(url, URIRef) and str(url).startswith(str(SITE))}
        for url in urls:
            require((image, SC.url, url) in profile, f"Missing published image URL {image}")
        for subject in image_subjects:
            for field in (SC.image, SC.logo):
                if (subject, field, image) in main:
                    require((subject, field, image) in profile,
                            f"Missing named image relationship {subject} {field} {image}")
                    require(all((subject, field, url) in profile for url in urls),
                            f"Missing direct image URL relationship {subject} {field} {image}")
    dataset = SITE['graph.jsonld/dataset']
    require((dataset, RDF.type, SC.Dataset) in profile, "Missing active Dataset description")
    for field in (SC.name, SC.description, SC.creator, SC.license, SC.url, SC.version):
        require(set(profile.objects(dataset, field)) == set(main.objects(dataset, field)),
                f"Incomplete Dataset description {field}")
    downloads = set(profile.objects(dataset, SC.distribution))
    required_downloads = {download for download in main.objects(dataset, SC.distribution)
                          if (download, RDF.type, SC.DataDownload) in main
                          and any(str(url).startswith(str(SITE))
                                  for url in main.objects(download, SC.contentUrl))
                          and any(main.objects(download, SC.encodingFormat))}
    # External archive/project landing pages have no documented direct download
    # URL. Do not invent one, or pin this contract to a historical file count.
    require(downloads == required_downloads, "Missing or conflicting direct Dataset downloads")
    for download in downloads:
        require((download, RDF.type, SC.DataDownload) in profile, "Unresolved Dataset download")
        for field in (SC.contentUrl, SC.encodingFormat):
            expected = set(main.objects(download, field))
            require(expected and set(profile.objects(download, field)) == expected,
                    f"Incomplete Dataset download {download} {field}")
    for entity in main.objects(DOC, SC.owns):
        if (entity, SC.owner, DOC) in main:
            require((DOC, SC.owns, entity) in profile and (entity, SC.owner, DOC) in profile,
                    f"Missing reciprocal ownership {entity}")
    for service in profile.subjects(RDF.type, SC.Service):
        require((service, SC.provider, DOC) in profile, f"Missing physician provider {service}")
        for channel in main.objects(service, SC.availableChannel):
            require((service, SC.availableChannel, channel) in profile and
                    (channel, SC.providesService, service) in profile, "Missing service channel")
            for place in main.objects(channel, SC.serviceLocation):
                require((channel, SC.serviceLocation, place) in profile, "Missing service location")
    return profile, extras


def check_profile_serialization(document):
    """Reject reproduced Google parsing and creator-attribution failures.

    RDF cycles are valid and remain in the published facts. Object references in
    the crawler-facing JSON tree must not recursively expand to their ancestors;
    a backreference can instead be an IRI string with explicit @id coercion.
    Image/Dataset creators must remain typed object references: Google reads a
    coerced creator URI string as a name and cannot use its Person attribution.
    Reverse image edges retain named RDF relationships without expanding that
    creator back through a recursively nested image object.
    These offline guards cover known regressions, not all of Google's behavior.
    """
    if __package__:
        from .pages import as_list, check_uri_mappings, collect_nodes, types
    else:
        from pages import as_list, check_uri_mappings, collect_nodes, types

    check_uri_mappings(document)
    _, named = collect_nodes([document], str(SITE))
    for key, node in named.items():
        if not (types(node) & {'ImageObject', 'Dataset'}):
            continue
        for creator in as_list(node.get('creator', [])):
            target = named.get(creator.get('@id'), {}) if isinstance(creator, dict) else {}
            require(bool(types(target) & {'Person', 'Organization'}),
                    f"Creator must resolve to a typed object for Google: {key}")

    def references(value):
        if isinstance(value, list):
            for item in value:
                yield from references(item)
        elif isinstance(value, dict) and '@value' not in value:
            if '@id' in value:
                yield value['@id']
            else:
                for item in value.values():
                    yield from references(item)

    colors = {}

    def visit(key):
        require(colors.get(key) != 1, f"Cyclic JSON-LD object reference {key}")
        if colors.get(key) == 2:
            return
        colors[key] = 1
        for prop, value in named[key].items():
            if not prop.startswith('@'):
                for target in references(value):
                    if target in named:
                        visit(target)
        colors[key] = 2

    for key in named:
        visit(key)


def check_delivery(root, main, html):
    """Support complete inline editions and a focused profile with linked RDF."""
    from lxml import html as markup
    doc = markup.document_fromstring(html)
    linked = {x.get("href") for x in doc.xpath('//head/link[@rel="describedby"]')}
    if "/graph.compact.jsonld" not in linked:
        extras = check_embedded(main, html)
        return len(main) + len(extras), extras
    require("/graph.jsonld" in linked, "Missing canonical edition")
    require(isomorphic(main, jsonld(root, "graph.compact.jsonld")), "Compact RDF differs from edition")
    profile, extras = check_profile(main, html)
    for image, claims in responsive_portraits(main).items():
        if (image, RDF.type, SC.ImageObject) not in profile:
            continue
        content = profile.value(image, SC.contentUrl, any=False)
        path = urlsplit(str(content)).path
        candidates = doc.xpath('//picture/source/@srcset | //img/@srcset')
        require(any(entry.strip() == path + ' 768w' for srcset in candidates
                    for entry in srcset.split(',')), f"Missing portrait srcset {path}")
        require((root / path.lstrip('/')).is_file(), f"Missing portrait file {path}")
    return len(profile), extras


def check_observations_and_channels(graph):
    """Supplement the published shapes without rewriting the scientific distribution."""
    for node in graph.subjects(SC.propertyID, Literal("verifiedAt")):
        if (node, RDF.type, SC.PropertyValue) not in graph:
            continue
        stamp = str(graph.value(node, SC.value, any=False))
        declared = graph.value(node, DCTERMS.date, any=False)
        try:
            observed = date.fromisoformat(stamp)
        except ValueError as exc:
            raise ValueError(f"Invalid verifiedAt date for {node}: {stamp}") from exc
        require(stamp == observed.isoformat() and isinstance(declared, Literal)
                and declared.toPython() == observed, f"Inconsistent verifiedAt date for {node}")
    for channel in graph.objects(None, SC.availableChannel):
        # A correct physical location must not mask a broken digital endpoint.
        for value in graph.objects(channel, SC.serviceUrl):
            parts = urlsplit(str(value))
            require(isinstance(value, URIRef) and parts.scheme == "https" and parts.hostname,
                    f"Invalid serviceUrl on {channel}")
        for location in graph.objects(channel, SC.serviceLocation):
            require(isinstance(location, URIRef), f"Invalid serviceLocation on {channel}")


def validate_dist(root):
    main = turtle(root, "graph.ttl")
    # RDFLib normalizes typed literals (e.g. double 4.98E0 vs 4.98). Blank-node
    # labels are scoped to each serialization so compare graph isomorphism.
    require(isomorphic(main, jsonld(root, "graph.jsonld")), "JSON-LD and Turtle differ")
    require(isomorphic(main, csv_graph(root / "entity-facts.csv")), "CSV and Turtle differ")
    delivered, extras = check_delivery(root, main, (root / "index.html").read_text(encoding="utf-8"))
    check_catalogs(main)
    count = len(main)
    union = data_union(root, main)
    check_observations_and_channels(union)
    conforms, _, report = shape_result(union, turtle(root, "shapes.ttl"))
    require(conforms, str(report)[:4000])
    print(f"PASS: {count} RDF triples across JSON-LD, Turtle and CSV. {delivered} homepage triples. "
          f"{len(extras)} additional supported homepage statements. "
          f"Catalogs consistent. SHACL conforms on {len(union)} data union triples.")


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("dist", type=Path)
    validate_dist(cli.parse_args().dist)
