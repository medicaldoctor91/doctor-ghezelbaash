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
    def __init__(self):
        super().__init__()
        self.documents = []
        self.active = False

    def handle_starttag(self, tag, attrs):
        attrs = dict(attrs)
        media = (attrs.get("type") or "").partition(";")[0].strip().lower()
        if tag == "script" and media in {"application/json", "application/ld+json"}:
            self.active = True
            self.documents.append("")

    def handle_data(self, data):
        if self.active:
            self.documents[-1] += data

    def handle_endtag(self, tag):
        if tag == "script":
            self.active = False


def check_embedded(main, html):
    """Find the full local RDF copy by its meaning, independent of element ID."""
    reader = EmbeddedGraph()
    reader.feed(html)
    reader.close()
    for text in reader.documents:
        # Active schema.org projections may rely on external contexts. They
        # are checked separately. Never dereference a URL to find a match.
        try:
            candidate = local_jsonld(text, SITE)
        except ValueError:
            continue
        if len(candidate) == len(main) and isomorphic(main, candidate):
            return
    raise ValueError("Missing or inconsistent complete homepage graph")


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


def validate_dist(root):
    main = turtle(root, "graph.ttl")
    # RDFLib normalizes typed literals (e.g. double 4.98E0 vs 4.98). Blank-node
    # labels are scoped to each serialization so compare graph isomorphism.
    require(isomorphic(main, jsonld(root, "graph.jsonld")), "JSON-LD and Turtle differ")
    require(isomorphic(main, csv_graph(root / "entity-facts.csv")), "CSV and Turtle differ")
    check_embedded(main, (root / "index.html").read_text(encoding="utf-8"))
    check_catalogs(main)
    count = len(main)
    union = data_union(root, main)
    conforms, _, report = shape_result(union, turtle(root, "shapes.ttl"))
    require(conforms, str(report)[:4000])
    print(f"PASS: {count} RDF triples across JSON-LD, Turtle, CSV and homepage. "
          f"Catalogs consistent. SHACL conforms on {len(union)} data union triples.")


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("dist", type=Path)
    validate_dist(cli.parse_args().dist)
