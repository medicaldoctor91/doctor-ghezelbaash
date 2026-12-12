"""Check this single-graph layout against a configurable, offline HTTP byte budget."""
import argparse
import json
from pathlib import Path
import re
from lxml import html
if __package__:
    from .pages import ORIGIN, active_documents, corpus_documents, require, validate_html
    from .semantic import EmbeddedGraph, check_embedded, turtle
else:
    from pages import ORIGIN, active_documents, corpus_documents, require, validate_html
    from semantic import EmbeddedGraph, check_embedded, turtle


def unique(pairs):
    record = dict(pairs)
    require(len(record) == len(pairs), "Duplicate JSON key in active graph")
    return record


def check(root, budget, headers):
    require(budget > headers >= 0, "Choose a positive body budget")
    content = (root / "index.html").read_bytes()
    full = html.document_fromstring(content.decode("utf-8"))
    documents = active_documents(full)
    require(len(documents) == 1 and len(list(corpus_documents(documents))) == 1,
            "Expected one active document carrying the complete dataset")
    chunk = content[:budget - headers]
    # Only a trailing partial UTF-8 character can be lost after full strict decoding.
    prefix = chunk.decode("utf-8", errors="ignore")
    reader = EmbeddedGraph()
    reader.feed(prefix)
    reader.close()
    require(len(reader.documents) == 1, "The fetch window has no closed primary JSON-LD")
    raw = reader.documents[0]
    require(json.loads(raw, object_pairs_hook=unique) == documents[0], "Truncated or different graph")
    data = raw.encode("utf-8")
    start = chunk.index(data)
    closing = re.match(rb"</script\s*>", chunk[start + len(data):], re.I)
    require(closing, "Missing closing tag")
    end = start + len(data) + closing.end()
    doc = html.document_fromstring(prefix)
    if doc.xpath('//body//script[@type="application/ld+json"]'):
        require(doc.xpath('//main/article/h1 | //main/article//h1'), "Missing heading before graph")
        require(doc.xpath('//main/article//*[@itemprop and contains(concat(" ",@itemprop," ")," mainEntity ")]'),
                "Missing profile microdata in fetch window")
        require(doc.xpath('//main/article//a[starts-with(@href,"tel:")]'), "Missing contact in fetch window")
    require(validate_html(doc, ORIGIN + "/"), "No indexable homepage in this window")
    require(active_documents(doc) == documents, "HTML parser did not receive the full graph")
    main = turtle(root, "graph.ttl")
    shortcuts = check_embedded(main, prefix)
    return dict(fetch_budget=budget, reserved_for_headers=headers, home_bytes=len(content),
                script_open_offset=chunk.rindex(b"<", 0, start), json_bytes=len(data),
                through_closing_tag=end, remaining_after_graph=budget-headers-end,
                edition_triples=len(main), homepage_only_triples=len(shortcuts),
                active_triples=len(main)+len(shortcuts),
                links_in_window=len(doc.xpath("//body//a[@href]")),
                total_links=len(full.xpath("//body//a[@href]")))


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("dist", nargs="?", type=Path, default=Path("dist"))
    cli.add_argument("--budget", type=int, default=2_000_000)
    cli.add_argument("--headers", type=int, default=0, help="Simulated HTTP response overhead, in bytes")
    args = cli.parse_args()
    try:
        print(json.dumps(check(args.dist, args.budget, args.headers), indent=2))
    except ValueError as exc:
        cli.error(str(exc))
