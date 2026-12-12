"""Optional title retrieval experiment on a checkout. Install rank-bm25==0.2.2.

The corpus consists solely of this site's sitemap pages. The result is a
lexical diagnostic, independent of Reader logic and of external engine rankings.
"""
import argparse
from collections import Counter
import itertools
from pathlib import Path
import re
from urllib.parse import urlsplit
from xml.etree import ElementTree

from lxml import html
from rank_bm25 import BM25Okapi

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


def measure(root):
    sitemap = ElementTree.parse(root / "sitemap.xml")
    titles = {}
    for entry in sitemap.iterfind(".//{http://www.sitemaps.org/schemas/sitemap/0.9}loc"):
        slug = urlsplit(entry.text).path.strip("/") or "index"
        page = html.fromstring((root / (slug + ".html")).read_text(encoding="utf-8"))
        titles[slug] = tokens(page.findtext("head/title"))
    index = BM25Okapi(list(titles.values()))
    print(root, len(titles), "titles")
    for label, queries in (("primary", TERMS), ("variants", VARIANTS)):
        evaluate(index, titles, label, queries)


def evaluate(index, titles, label, queries):
    for suffix in ("", " در کرمانشاه"):
        positions = Counter()
        for slug, terms in queries.items():
            for role, term in itertools.product(("بهترین دکتر", "بهترین پزشک"), terms):
                query = role + " " + term + suffix
                scores = dict(zip(titles, index.get_scores(tokens(query))))
                # Conservatively count all ties ahead of the target.
                position = sum(int(s >= scores[slug]) for s in scores.values())
                positions[position] += 1
        print(label, "local" if suffix else "no city", "unique first", positions[1],
              "of", positions.total(), "first three", sum(positions[p] for p in (1, 2, 3)))


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("dist", type=Path, nargs="+")
    for path in cli.parse_args().dist:
        measure(path)
