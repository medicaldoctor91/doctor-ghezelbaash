"""Offline semantic integrity checks on the actual website, without a build."""
import argparse
import csv
from hashlib import sha256
from html.parser import HTMLParser
import json
from pathlib import Path
import re
from urllib.parse import urlsplit

from pyshacl import validate
from rdflib import BNode, Graph, Literal, Namespace, RDF, URIRef
from rdflib.compare import isomorphic
from rdflib.namespace import DCTERMS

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

    check(json.loads(text))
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


def check_profile(main, html):
    """Check all RDF in the compact projection. Only paper coauthors are blank nodes."""
    reader = EmbeddedGraph()
    reader.feed(html)
    reader.close()
    require(len(reader.documents) == 1, "Missing or duplicate active profile graph")
    profile = local_jsonld(reader.documents[0], SITE)
    allowed = set(profile_links(main))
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
    require(all(t in authors for t in profile if any(isinstance(v, BNode) for v in t)),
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
    return len(profile), extras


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
    conforms, _, report = shape_result(union, turtle(root, "shapes.ttl"))
    require(conforms, str(report)[:4000])
    print(f"PASS: {count} RDF triples across JSON-LD, Turtle and CSV. {delivered} homepage triples. "
          f"{len(extras)} additional supported homepage statements. "
          f"Catalogs consistent. SHACL conforms on {len(union)} data union triples.")


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("dist", type=Path)
    validate_dist(cli.parse_args().dist)
