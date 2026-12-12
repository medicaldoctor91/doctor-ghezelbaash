"""Optional controlled comparison of two SHACL policies. Writes no website files.

Run: python3 tools/compare_shapes.py ../base/dist dist

The first path supplies only the previous policy. All working data, including
the published auxiliary graphs, come from the second path. Synthetic mutations
isolate SHACL behavior. They do not create a publishable release or assert that
an additional treatment is clinically appropriate.
"""
import argparse
from pathlib import Path

from rdflib import BNode, Graph, Literal, RDF, URIRef
from rdflib.namespace import SH

if __package__:
    from . import semantic as sem
else:
    import semantic as sem

DOC, SC = sem.DOC, sem.SC


def append_item(g, catalog, item):
    entries = list(g.objects(catalog, SC.itemListElement))
    size = g.value(catalog, SC.numberOfItems, any=False)
    if size is not None:
        g.set((catalog, SC.numberOfItems, Literal(len(entries) + 1, datatype=size.datatype)))
    entry = BNode()
    g.add((catalog, SC.itemListElement, entry))
    g.add((entry, RDF.type, SC.ListItem))
    g.add((entry, SC.position, Literal(len(entries) + 1)))
    g.add((entry, SC.item, item))


def grow(g):
    """Add a synthetic medical service to an existing physician channel and catalog."""
    service, offer = URIRef("urn:test:service"), URIRef("urn:test:offer")
    sem.require(not (service, None, None) in g and not (offer, None, None) in g,
                "Synthetic identifiers already exist")
    channels = {c for c in g.objects(DOC, SC.availableService / SC.availableChannel)
                if (c, SC.serviceLocation, None) in g}
    channel = sorted(channels)[0]
    catalog = sorted(parent for root in g.objects(DOC, SC.hasOfferCatalog)
                     for parent, _ in sem.offer_leaves(g, root))[0]
    listing = sorted(sem.service_lists(g))[0]
    g.add((DOC, SC.availableService, service))
    g.add((DOC, SC.makesOffer, offer))
    g.add((service, RDF.type, SC.Service))
    g.add((service, RDF.type, SC.MedicalProcedure))
    g.add((service, SC.name, Literal("Synthetic test only")))
    g.add((service, SC.provider, DOC))
    g.add((service, SC.availableChannel, channel))
    g.add((channel, SC.providesService, service))
    g.add((service, SC.offers, offer))
    g.add((offer, RDF.type, SC.Offer))
    g.add((offer, SC.itemOffered, service))
    g.add((offer, SC.offeredBy, DOC))
    append_item(g, listing, service)
    append_item(g, catalog, offer)
    return service, offer


def swap(g):
    """Keep membership and counts fixed while breaking reciprocal links."""
    offers = sorted(g.objects(DOC, SC.makesOffer))
    left = offers[0]
    one = g.value(left, SC.itemOffered, any=False)
    right = next(o for o in offers if g.value(o, SC.itemOffered, any=False) != one)
    two = g.value(right, SC.itemOffered, any=False)
    g.set((left, SC.itemOffered, two))
    g.set((right, SC.itemOffered, one))
    return left, right


def compare(previous, candidate):
    policies = [sem.turtle(root, "shapes.ttl") for root in (previous, candidate)]
    data = sem.data_union(candidate, sem.turtle(candidate, "graph.ttl"))
    for case, mutation, expected in [
        ("Control", None, True),
        ("Coherent growth", grow, True),
        ("Swapped offer targets", swap, False),
    ]:
        graph = Graph()
        graph += data
        if mutation:
            mutation(graph)
        sem.check_catalogs(graph)
        print(f"{case}: {len(set(graph.objects(DOC, SC.availableService)))} availableService, "
              f"{len(set(graph.objects(DOC, SC.makesOffer)))} makesOffer", flush=True)
        for label, policy in zip(("previous", "candidate"), policies):
            ok, report, details = sem.shape_result(graph, policy)
            sem.require(isinstance(report, Graph), str(details)[:500])
            reasons = sorted(str(c).split("#")[-1] for c in report.objects(
                None, SH.sourceConstraintComponent))
            print(f"  {label}: conforms={ok} {', '.join(reasons)}", flush=True)
            if label == "candidate" or mutation is None:
                sem.require(ok == expected, f"{case}, {label}: {details[:1000]}")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("previous", type=Path)
    parser.add_argument("candidate", type=Path)
    args = parser.parse_args()
    compare(args.previous, args.candidate)
