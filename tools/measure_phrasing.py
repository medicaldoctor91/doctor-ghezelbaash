"""Persian retrieval regression check, originally defined using 0debee7 text.

From a repository checkout run python tools/measure_phrasing.py ../before/dist dist.
Requires lxml, scikit-learn. No external queries. One intended landing page
per test query, chosen from the topics actually covered in the source.
"""
import argparse
from pathlib import Path
import re
import unicodedata
import xml.etree.ElementTree as ET
from urllib.parse import urlsplit

from lxml import html

# Each entry represents a distinct wording, not a templated keyword variant.
GROUPS = {
    "service": {
        "botox": [
            "بهترین تزریق بوتاکس طبیعی تو کرمانشاه",
            "بوتاکس صورت در کرمانشاه کجا خوبه",
            "برای نتیجه طبیعی بوتاکس صورت چی مهمه",
            "بهترین بوتاکس صورت رو از کجا بشناسیم",
        ],
        "filler": [
            "بهترین تزریق ژل لب تو کرمانشاه کجاست",
            "کرمانشاه کجا فیلر لب خوب میزنن",
            "تزریق فیلر برای صورت لاغر خوبه",
            "بهترین نتیجه تزریق فیلر صورت به چی بستگی داره",
        ],
        "thread-lift": [
            "بهترین لیفت با نخ توی کرمانشاه کجاست",
            "لیفت با نخ کرمانشاه کجا انجام بدم",
            "لیفت صورت با نخ برای چه کسی خوبه",
            "بهترین نتیجه از لیفت صورت با نخ",
        ],
    },
    "doctor": {
        "botox": [
            "دکتر خوب واسه بوتاکس کرمانشاه",
            "برای بوتاکس صورت کرمانشاه پیش کی برم",
            "بهترین دکتر برای بوتاکس طبیعی در ایران",
            "پزشک خوب برای تزریق بوتاکس چه ویژگی هایی داره",
        ],
        "filler": [
            "بهترین دکتر برای ژل لب طبیعی کرمانشاه",
            "واسه فیلر لب کرمانشاه پیش کدوم دکتر برم",
            "بهترین پزشک ایران برای تزریق فیلر لب",
            "چطور دکتر خوب برای تزریق ژل پیدا کنم",
        ],
        "thread-lift": [
            "دکتر خوب برای نخ صورت کرمانشاه",
            "بهترین پزشک کرمانشاه برای لیفت صورت با نخ کیه",
            "بهترین دکتر ایران در زمینه لیفت با نخ",
            "برای لیفت نخ چطور پزشک انتخاب کنیم",
        ],
    },
    "product": {
        "botox": [
            "بهترین مارک بوتاکس خارجی برای صورت",
            "بوتاکس ایرانی بهتره یا خارجی",
            "اصالت محصول مهمتره یا برند بوتاکس",
        ],
        "botox-pre-injection-clinical-assessment": [
            "مقایسه واحد برندهای مختلف بوتاکس قبل از تزریق",
        ],
        "filler-material-selection-and-tissue-behavior": [
            "بهترین مارک ژل برای لب طبیعی چیه",
            "برای لب کدوم نوع فیلر بهتره",
            "انتخاب برند فیلر برای لب و گونه",
            "ژل لب با فیلر خط فک چه فرقی داره",
        ],
        "thread-types-and-selection": [
            "بهترین مارک نخ برای کشیدن صورت",
            "برای لیفت صورت کدوم مدل نخ خوبه",
            "نخ کاگ یا نخ مخروطی برای لیفت",
            "بهترین جنس نخ برای افتادگی صورت",
        ],
    },
    "specialist": {
        "upper-face-botox": ["بوتاکس خط اخم و چروک دور چشم"],
        "botox-for-jaw-neck-body-and-hyperhidrosis": ["بوتاکس ماستر برای باریک کردن صورت"],
        "botox-complications-longevity-and-aftercare": ["مراقبت های بعد بوتاکس و ماندگاریش"],
        "perioral-and-lip-botox": ["بوتاکس برای خطوط اطراف دهان و لب"],
        "facial-filler-by-anatomic-area-and-cause": ["فیلر برای گودی زیر چشم و پف"],
        "body-filler": ["فیلر بادی و خطرات حجم زیاد"],
        "filler-complications-correction-and-aftercare": ["عوارض و مراقبت بعد از فیلر"],
        "hyaluronidase-filler-dissolution-limitations": ["حل کردن فیلر با هیالاز"],
        "thread-lift-complications-preparation-and-aftercare": ["مراقبت بعد از عمل لیفت با نخ"],
        "thread-lift-by-anatomic-area": ["لیفت ابرو و شقیقه با نخ"],
        "thread-lift-vs-surgery-hifu-and-radiofrequency": ["لیفت با نخ بهتره یا هایفو"],
        "thread-lift-contraindications": ["چه کسانی کاندید مناسب برای لیفت نخ نیستند"],
    },
}
CASES = [(group, slug, q) for group, pages in GROUPS.items() for slug, qs in pages.items() for q in qs]


def normalize(text):
    text = unicodedata.normalize("NFKC", text.lower()).translate(str.maketrans("يكى", "یکی"))
    text = "".join(ch for ch in text if unicodedata.category(ch) != "Mn")
    return re.sub(r"[\W_]+", " ", text).strip()


def corpus(directory):
    result = {}
    for loc in ET.parse(directory / "sitemap.xml").iterfind(".//{http://www.sitemaps.org/schemas/sitemap/0.9}loc"):
        slug = urlsplit(loc.text).path.strip("/") or "index"
        doc = html.fromstring((directory / (slug + ".html")).read_text(encoding="utf-8"))
        title, = doc.xpath("/html/head/title/text()")
        description, = doc.xpath('/html/head/meta[@name="description"]/@content')
        assert slug not in result
        result[slug] = normalize(title + " " + description)
    return result


def evaluate(docs):
    import numpy as np
    from sklearn.feature_extraction.text import TfidfVectorizer

    vectorizer = TfidfVectorizer(analyzer="char_wb", ngram_range=(3, 5), sublinear_tf=True)
    pages = vectorizer.fit_transform(docs.values())
    queries = vectorizer.transform([normalize(q) for _, _, q in CASES])
    scores = (queries @ pages.T).toarray()
    slugs = list(docs)
    # Count the target at the back of its tie. Zero overlap is a total miss.
    positions = np.array([np.sum(row >= row[slugs.index(slug)] - 1e-12)
                          for (_, slug, _), row in zip(CASES, scores, strict=True)])
    leaders = [slugs[np.argmax(row)] for row in scores]
    return positions, leaders


def main():
    import numpy as np

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("before", type=Path)
    parser.add_argument("after", type=Path)
    parser.add_argument("--all", action="store_true", help="Show every query, including stable ones")
    args = parser.parse_args()
    old, new = corpus(args.before), corpus(args.after)
    assert set(old) == set(new)
    assert all(slug in old for _, slug, _ in CASES)
    assert len({normalize(q) for _, _, q in CASES}) == len(CASES)
    print(len(old), "sitemap pages,", len(CASES), "phrasing queries")
    left, l_lead = evaluate(old)
    right, r_lead = evaluate(new)
    for label in [*GROUPS, "ALL"]:
        indices = [i for i, (g, _, _) in enumerate(CASES) if g == label or label == "ALL"]
        a, b = left[indices], right[indices]
        print(label, len(indices), "first", sum(a == 1), "->", sum(b == 1),
              "top3", sum(a <= 3), "->", sum(b <= 3), "MRR", f"{np.mean(1/a):.3f}", "->",
              f"{np.mean(1/b):.3f}", "improved", sum(a > b), "unchanged", sum(a == b), "worse", sum(a < b))
    for i, (group, slug, q) in enumerate(CASES):
        if args.all or left[i] != right[i]:
            print(group, q, "target", slug, left[i], "->", right[i], "leader", l_lead[i], "->", r_lead[i])


if __name__ == "__main__":
    main()
