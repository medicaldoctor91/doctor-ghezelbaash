"""Measure the home profile, linked edition and navigation inside a simulated fetch."""
import argparse
import json
from pathlib import Path
import re
from urllib.parse import urljoin, urlsplit
from lxml import html
if __package__:
    from .pages import ORIGIN, active_documents, check_schema, require, sitemap, validate_html
    from .semantic import EmbeddedGraph, check_delivery, turtle
else:
    from pages import ORIGIN, active_documents, check_schema, require, sitemap, validate_html
    from semantic import EmbeddedGraph, check_delivery, turtle


def unique(pairs):
    record = dict(pairs)
    require(len(record) == len(pairs), "Duplicate JSON key in active graph")
    return record


def check(root, budget, headers):
    require(budget > headers >= 0, "Choose a positive body budget")
    content = (root / "index.html").read_bytes()
    full = html.document_fromstring(content.decode("utf-8"))
    documents = active_documents(full)
    require(len(documents) == 1, "Expected one active profile document in this layout")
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
        require(doc.xpath('//main/article//a[starts-with(@href,"tel:")]'), "Missing contact in fetch window")
    require(validate_html(doc, ORIGIN + "/"), "No indexable homepage in this window")
    require(active_documents(doc) == documents, "HTML parser did not receive the full graph")
    main = turtle(root, "graph.ttl")
    active, shortcuts = check_delivery(root, main, prefix)
    public = sitemap(root)
    # The profile's identity, visible name and registration must survive the
    # fetch; requiring a second markup format does not establish those facts.
    check_schema(doc, ORIGIN + "/", public)
    destinations = {urlsplit(urljoin(ORIGIN + "/", href))._replace(query="", fragment="").geturl()
                    for href in doc.xpath("//body//a/@href")}
    # Exact Pages aliases also return the primary edition directly. Every
    # such URL has its own independent body budget, including the canonical.
    canonical_bytes = (root / "graph.jsonld").stat().st_size
    require(canonical_bytes <= budget - headers, "Incomplete canonical JSON-LD in its own response")
    linked = root / "graph.compact.jsonld"
    if linked.is_file():
        require(len(content) <= budget - headers, "Incomplete home HTML in the simulated response")
        require(linked.stat().st_size <= budget - headers, "Incomplete linked edition in its own response")
        require(doc.xpath('//script[@src]') and doc.xpath('//main/article'), "Missing Reader or article")
    return dict(fetch_budget=budget, reserved_for_headers=headers, home_bytes=len(content),
                script_open_offset=chunk.rindex(b"<", 0, start), json_bytes=len(data),
                through_closing_tag=end, remaining_after_graph=budget-headers-end,
                edition_triples=len(main), homepage_only_triples=len(shortcuts),
                active_triples=active, body_margin=budget-headers-len(content),
                canonical_edition_bytes=canonical_bytes,
                canonical_margin=budget-headers-canonical_bytes,
                linked_edition_bytes=linked.stat().st_size if linked.is_file() else None,
                sitemap_destinations=len(public & destinations), sitemap_pages=len(public),
                paragraphs_in_window=len(doc.xpath("//body//p")), videos_in_window=len(doc.xpath("//video")),
                links_in_window=len(doc.xpath("//body//a[@href]")),
                total_links=len(full.xpath("//body//a[@href]")))


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("dist", nargs="?", type=Path, default=Path("dist"))
    cli.add_argument("--budget", type=int, default=2_000_000)
    cli.add_argument("--headers", type=int, default=4096, help="Simulated HTTP response overhead, in bytes")
    args = cli.parse_args()
    try:
        print(json.dumps(check(args.dist, args.budget, args.headers), indent=2))
    except ValueError as exc:
        cli.error(str(exc))
