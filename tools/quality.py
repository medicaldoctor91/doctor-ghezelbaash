"""Descriptive metrics for reviewers. No release counts or scores are required."""
import argparse
from collections import Counter
from hashlib import sha256
import json
from pathlib import Path
import re


if __package__:
    from .pages import load_page, text_view
else:
    from pages import load_page, text_view


def snapshot(root):
    return {str(p.relative_to(root)): sha256(p.read_bytes()).hexdigest()
            for p in sorted(root.rglob("*")) if p.is_file()}


def diff(old, new):
    left, right = snapshot(old), snapshot(new)
    common = left.keys() & right.keys()
    changed = sorted(k for k in common if left[k] != right[k])
    altered_text = [k for k in changed if k.endswith(".html")
                    and text_view(load_page(old / k)) != text_view(load_page(new / k))]
    return dict(identical=len(common) - len(changed), changed=changed,
                added=sorted(right.keys() - left.keys()), removed=sorted(left.keys() - right.keys()),
                changed_static_text=altered_text)


def measure(root):
    files = [f for f in root.rglob("*") if f.is_file()]
    pages = [f for f in files if f.suffix == ".html"]
    home = (root / "index.html").read_bytes()
    scripts = list(re.finditer(rb"<script\b[^>]*>.*?</script\s*>", home, re.S | re.I))
    active = [m.end() for m in scripts if re.search(rb'application/ld\+json', m[0].split(b'>', 1)[0], re.I)]
    nodes = json.loads((root / "graph.jsonld").read_bytes())["@graph"]
    types = Counter(t for obj in nodes for t in (
        obj["@type"] if isinstance(obj.get("@type"), list) else [obj.get("@type")]))
    person = next(n for n in nodes if n.get("@id") == "https://www.ghezelbaash.ir/#saeed-ghezelbash")
    def count(field):
        value = person.get(field, [])
        return len(value) if isinstance(value, list) else 1
    return dict(files=len(files), bytes=sum(f.stat().st_size for f in files), html=len(pages),
                home_bytes=len(home), active_home_jsonld_end_offsets=active,
                active_home_scripts_complete_in_first_2000000_bytes=sum(pos <= 2_000_000 for pos in active),
                graph_nodes=len(nodes), distinct_graph_ids=len({n.get("@id") for n in nodes if n.get("@id")}),
                types={t: types[t] for t in ("Service", "Offer", "VideoObject", "Question", "Answer")},
                physician={k: count(k) for k in ("availableService", "makesOffer", "hasCredential",
                                               "hasCertification", "skills", "knowsAbout", "subjectOf")},
                manifest_sha256=sha256((root / "integrity-manifest.json").read_bytes()).hexdigest())


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("dist", nargs="?", default=Path("dist"), type=Path)
    parser.add_argument("--previous", type=Path)
    args = parser.parse_args()
    result = {"metrics": measure(args.dist)}
    if args.previous:
        result.update(previous=measure(args.previous), differences=diff(args.previous, args.dist))
    print(json.dumps(result, indent=2, ensure_ascii=False))
