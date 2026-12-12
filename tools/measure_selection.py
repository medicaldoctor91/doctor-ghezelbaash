"""Optional Persian retrieval experiment on a checkout. Install rank-bm25==0.2.2.

The corpus consists solely of this site's sitemap pages. The result is a
lexical diagnostic, independent of Reader logic and of external engine rankings.
"""
import argparse
import itertools
from pathlib import Path
import re
from urllib.parse import urlsplit
from xml.etree import ElementTree

from lxml import html

TERMS = {
    "botox": ["بوتاکس", "تزریق بوتاکس", "بوتاکس صورت", "تزریق بوتاکس صورت"],
    "filler": ["فیلر", "تزریق فیلر", "فیلر لب", "تزریق فیلر صورت"],
    "thread-lift": ["لیفت نخ", "لیفت با نخ", "لیفت صورت با نخ", "لیفت با نخ صورت"],
}


# Separate service variants for checking how changes generalize. More specific
# pages can be appropriate for these queries, so report these separately.
VARIANTS = {
    "botox": ["بوتاکس پیشانی", "بوتاکس خط اخم", "بوتاکس دور چشم", "تزریق بوتاکس پیشانی"],
    "filler": ["ژل لب", "تزریق ژل لب", "فیلر گونه", "فیلر صورت"],
    "thread-lift": ["لیفت گونه با نخ", "لیفت با نخ کلاژن ساز", "نخ لیفت صورت", "لیفت نخ صورت"],
}


def tokens(text):
    return re.findall("[آ-غف-ی]+", text.translate(str.maketrans("يك", "یک")))


# A named product, material or thread type is a different intent from finding
# someone to perform the procedure. Unqualified lip queries can be ambiguous.
SERVICES = {
    "botox": [*TERMS["botox"], "بوتاکس پیشانی", "بوتاکس خط اخم"],
    "filler": ["فیلر", "تزریق فیلر", "فیلر لب", "تزریق فیلر لب", "ژل لب", "تزریق ژل لب", "فیلر صورت"],
    "thread-lift": [*TERMS["thread-lift"], "لیفت نخ صورت"],
}
PRODUCTS = {
    "botox": ["برند بوتاکس", "مارک بوتاکس", "نوع بوتاکس", "بوتاکس ایرانی", "بوتاکس خارجی"],
    "filler-material-selection-and-tissue-behavior": [
        "برند فیلر لب", "برند ژل لب", "مارک ژل لب", "نوع فیلر لب", "نوع ژل لب", "برند فیلر"],
    "thread-types-and-selection": [
        "نوع نخ لیفت", "نخ لیفت", "مارک نخ لیفت", "برند نخ لیفت صورت", "نخ برای لیفت صورت"],
}


def cases():
    for group, terms, roles in (
        ("primary", TERMS, ("بهترین دکتر", "بهترین پزشک")),
        ("variants", VARIANTS, ("بهترین دکتر", "بهترین پزشک")),
        ("service", SERVICES, ("بهترین",)),
        ("product", PRODUCTS, ("بهترین",)),
        ("doctor", TERMS, ("دکتر", "پزشک")),
        ("doctor-variants", VARIANTS, ("دکتر", "پزشک")),
    ):
        for suffix in ("",) if group == "product" else ("", " در کرمانشاه"):
            for slug, choices in terms.items():
                for role, term in itertools.product(roles, choices):
                    yield group, bool(suffix), slug, role + " " + term + suffix


def measure(root, with_description):
    from rank_bm25 import BM25Okapi

    sitemap = ElementTree.parse(root / "sitemap.xml")
    docs = {}
    for entry in sitemap.iterfind(".//{http://www.sitemaps.org/schemas/sitemap/0.9}loc"):
        slug = urlsplit(entry.text).path.strip("/") or "index"
        page = html.fromstring((root / (slug + ".html")).read_text(encoding="utf-8"))
        title, = page.xpath("/html/head/title/text()")
        description, = page.xpath('/html/head/meta[@name="description"]/@content')
        if slug in docs:
            raise ValueError(f"Duplicate sitemap slug {slug}")
        docs[slug] = tokens(title + " " + description if with_description else title)
    index = BM25Okapi(list(docs.values()))
    positions = {}
    for case in cases():
        _, _, slug, query = case
        scores = dict(zip(docs, index.get_scores(tokens(query)), strict=True))
        # Conservatively count all ties ahead of the target.
        positions[case] = sum(int(s >= scores[slug]) for s in scores.values())
    return set(docs), positions


def report(root, positions, baseline, details):
    print(root)
    for group, local in dict.fromkeys(case[:2] for case in positions):
        rows = [c for c in positions if c[:2] == (group, local)]
        worse = [c for c in rows if positions[c] > baseline[c]]
        print(group, "local" if local else "no city",
              "unique first", sum(positions[c] == 1 for c in rows), "of", len(rows),
              "first three", sum(positions[c] <= 3 for c in rows), "worse than baseline", len(worse))
        if details:
            for c in rows:
                print(c[-1], c[-2], baseline[c], "->", positions[c])


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("dist", type=Path, nargs="+", help="First directory supplies the baseline")
    cli.add_argument("--with-description", action="store_true", help="Include the search description")
    cli.add_argument("--details", action="store_true", help="Print every query, target and position")
    args = cli.parse_args()
    pages, original = measure(args.dist[0], args.with_description)
    print(len(pages), "titles", "with descriptions" if args.with_description else "only")
    report(args.dist[0], original, original, args.details)
    for path in args.dist[1:]:
        corpus, results = measure(path, args.with_description)
        if corpus != pages:
            raise ValueError(f"Different sitemap inventory in {path}")
        report(path, results, original, args.details)
