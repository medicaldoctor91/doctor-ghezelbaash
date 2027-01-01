"""Check published HTML and Reader projections offline, without a generator.

The optional text comparison is conservative: it compares static body text
(including disclosure content) and UI labels, not CSS or JavaScript rendering.
"""
import argparse
import json
import re
from collections import Counter
from copy import deepcopy
from fnmatch import fnmatchcase
from pathlib import Path
from urllib.parse import quote, unquote, urljoin, urlsplit

from lxml import etree, html

if __package__:
    from . import answer_layout, strict_json
    from .search_projection import decode_search
else:
    import answer_layout, strict_json
    from search_projection import decode_search

ORIGIN = "https://www.ghezelbaash.ir"
DOCTOR = ORIGIN + "/#saeed-ghezelbash"
DATASET = ORIGIN + "/graph.jsonld/dataset"
# Structural check for the common BCP 47 form, not a registry lookup.
LANG = re.compile(r"[A-Za-z]{2,8}(?:-[A-Za-z0-9]{1,8})*")
SITEMAP = "{http://www.sitemaps.org/schemas/sitemap/0.9}"


def require(condition, message):
    if not condition:
        raise ValueError(message)


def as_list(value):
    return value if isinstance(value, list) else [value]


def literal(text):
    if isinstance(text, dict):
        text = text.get("@value")
    require(isinstance(text, str), "expected a text or JSON-LD string literal")
    return text


def compact(text):
    return re.sub(r"\s+", "", literal(text))


def route(path):
    if path.name == "index.html":
        return "/" if path.parent == Path(".") else f"/{path.parent.as_posix()}/"
    return "/" + path.with_suffix("").as_posix()


def load_page(path):
    return html.document_fromstring(path.read_text(encoding="utf-8"))


def text_view(doc):
    """Collect static UI text, excluding embedded machine data and code."""
    body = doc.find("body")
    require(body is not None, "missing body")
    labels = body.xpath(".//@alt | .//@aria-label | .//@placeholder | .//@title | .//button/@value")
    text = body.xpath(".//text()[not(ancestor::script or ancestor::style or ancestor::template)]")
    return "".join(text), list(labels)


def validate_html(doc, url):
    lang = doc.get("lang", "")
    require(LANG.fullmatch(lang), f"invalid or absent html lang: {lang!r}")
    if lang.split("-")[0].lower() in {"fa", "ar", "ckb"}:
        require(doc.get("dir") == "rtl", f"expected RTL for {lang}")
    titles = doc.xpath("/html/head/title")
    require(len(titles) == 1 and titles[0].text_content().strip(), "missing or duplicate title")
    require(doc.xpath("//h1[normalize-space()]"), "missing page heading")
    require(not doc.xpath('//img[not(@alt) and not(@role="presentation" or @role="none")]'),
            "image missing alt attribute")
    viewport = doc.xpath('//head/meta[@name="viewport"]/@content')
    require(any(re.search(r"width\s*=\s*device-width", v, re.I) for v in viewport),
            "missing responsive viewport")
    ids = doc.xpath("//@id")
    require(len(ids) == len(set(ids)), "duplicate HTML id")
    robots = " ".join(m.get("content", "") for m in doc.xpath("//head/meta[@name]")
                      if m.get("name").casefold() in {"robots", "googlebot"}).lower()
    # A directive value such as max-image-preview:none still allows indexing.
    directives = re.split(r"[,\s]+", re.sub(r"\s*:\s*", ":", robots))
    indexable = not {"noindex", "none"}.intersection(directives)
    canonical = doc.xpath('//head/link[@rel="canonical"]')
    if indexable:
        require([c.get("href") for c in canonical] == [url], f"expected unique canonical {url}")
        for other in doc.xpath('//head/meta[@property="og:url" or @name="twitter:url"]/@content'):
            require(other == url, f"social URL {other} conflicts with canonical")
    return indexable


def check_breadcrumb(node, url, public, by_id=None):
    entries = node["itemListElement"]
    require(len(entries) >= 2, "breadcrumb needs at least two items")
    for i, ref in enumerate(entries, 1):
        entry = resolve(ref, by_id or {})
        require(entry["position"] == i and compact(entry["name"]), "incorrect breadcrumb order or label")
        item = entry.get("item", url if i == len(entries) else None)
        href = address(item, url)
        require(href in public, f"breadcrumb target outside sitemap: {href}")
    require(href == url, "breadcrumb ends on another page")


def resolve(ref, by_id):
    if isinstance(ref, str):
        ref = {"@id": ref}
    require(isinstance(ref, dict), f"expected a JSON-LD node: {ref!r}")
    return by_id.get(ref.get("@id"), ref)


def verify_registration(person, by_id):
    """Tie the number to the physician's council identifier, not a label spelling."""
    registrations = set()
    for ref in as_list(person.get("identifier", [])):
        if not isinstance(ref, dict):
            continue
        item = resolve(ref, by_id)
        labels = " ".join(str(item.get(k, "")) for k in ("propertyID", "name", "@id", "url"))
        key = re.sub(r"[\W_]", "", labels.casefold()).replace("ك", "ک").replace("ي", "ی")
        if any(tag in key for tag in ("irimc", "iranmedicalcouncil", "iranianmedicalcouncil",
                                      "medicalcouncilofiran", "نظامپزشکی")):
            for value in as_list(item.get("value", [])):
                raw = value.get("@value") if isinstance(value, dict) else value
                digits = compact(str(raw))
                registrations.add(str(int(digits)) if digits.isdecimal() else digits)
    require(registrations == {"167430"}, "physician registration mismatch")


def types(node):
    return {re.sub(r"^https?://schema\.org/|^schema:", "", t) for t in as_list(node.get("@type", []))}


def active_documents(doc):
    scripts = doc.xpath("//script[@type and not(@src or ancestor::template or ancestor::noscript)]")
    return [strict_json.loads(s.text or "") for s in scripts
            if s.get("type").split(";", 1)[0].strip().lower() == "application/ld+json"]


def check_uri_mappings(value, *, terms=None):
    """Guard the implicit term mappings rejected by the crawler-facing parser."""
    if isinstance(value, list):
        for item in value:
            check_uri_mappings(item, terms=terms)
    elif isinstance(value, dict):
        for context in as_list(value.get('@context', [])):
            if isinstance(context, dict):
                for term, definition in context.items():
                    if terms is not None and term not in terms:
                        continue
                    if isinstance(definition, dict) and definition.get('@type') == '@id':
                        require(isinstance(definition.get('@id'), str),
                                f"Implicit URI context mapping {term}")
        for item in value.values():
            check_uri_mappings(item, terms=terms)


def resource_list(group):
    """Read a finite JSON-LD set alongside explicit references. Preserve all members."""
    result = []
    for item in as_list(group):
        if not isinstance(item, dict) or "@set" not in item:
            result.append(item)
            continue
        entries = item["@set"]
        require(set(item) == {"@set"} and isinstance(entries, list) and entries
                and all(isinstance(v, str) and v for v in entries)
                and len(entries) == len(set(entries)), "Invalid set of named resources")
        result.extend(entries)
    return result


def image_dimensions(graph):
    """Resolve scoped px terms back to their original anonymous quantities.

    Each term is scoped to one axis of one ImageObject in one script. The
    serialized number must agree with its quantitative value. Both forms
    still go through the independent JSON-LD processor.
    """
    if not isinstance(graph, list):
        return graph
    measures, nodes = {}, []
    for entry in graph:
        key = entry.get("@id") if isinstance(entry, dict) else None
        if not isinstance(key, str) or not key.startswith("_:measure"):
            nodes.append(entry)
            continue
        number = entry.get("value")
        require(key not in measures and type(number) is int and number > 0
                and entry == {"@id": key, "@type": "QuantitativeValue", "unitText": "px", "value": number},
                "Invalid image dimension record")
        measures[key] = {k: v for k, v in entry.items() if k != "@id"}
    if not measures:
        return graph

    def resolve(node):
        if isinstance(node, list):
            return [resolve(item) for item in node]
        if not isinstance(node, dict):
            return node
        node = {k: resolve(v) if k != "@context" else v for k, v in node.items()}
        ctx = node.get("@context")
        if (node.get("@type") != "ImageObject" or not isinstance(ctx, dict)
                or not {"width", "height"}.intersection(ctx)):
            return node
        copy = {**node, "@context": ctx.copy()}
        for axis in ("width", "height"):
            spec = ctx.get(axis)
            term = node.get(axis)
            local = spec.get("@context") if isinstance(spec, dict) else None
            require(isinstance(term, str) and isinstance(local, dict) and set(local) == {term}
                    and spec == {"@id": "http://schema.org/" + axis, "@type": "@vocab", "@context": local},
                    f"Invalid image dimension mapping for {axis}")
            key = local[term]
            require(isinstance(key, str) and re.fullmatch(r"_:measure[0-9]+" + axis, key)
                    and key in measures and term == str(measures[key]["value"]) + " px",
                    f"Image dimension mismatch for {axis}")
            copy[axis] = measures.pop(key)
            del copy["@context"][axis]
        return copy

    nodes = resolve(nodes)
    require(not measures, "Orphan image dimensions")
    return nodes


def _resource_terms(value):
    """Resolve local JSON-LD vocabulary labels used as references in compact views.

    Accept only explicit Schema.org properties and local names for absolute site
    IRIs. Full expansion and edge checks still run against the original script.
    Never turn an ordinary string, an implicit term or a literal into a resource.
    """
    for key in ("makesOffer", "availableService", "subjectOf", "areaServed"):
        group = value.get(key)
        if any(isinstance(v, dict) and "@set" in v for v in as_list(group)):
            value = {**value, key: resource_list(group)}
    context = value.get("@context")
    if not isinstance(context, dict):
        return value
    properties = {key for key, spec in context.items()
                  if isinstance(spec, dict) and spec.get("@type") == "@vocab"}
    if not properties:
        return value
    explicit_roles = {"author", "publisher", "reviewedBy", "provider", "offeredBy",
                      "creator", "owner", "founder", "instructor", "hasCredential", "identifier"}
    require(properties.isdisjoint(explicit_roles), "Keep primary identities and credits explicit")

    def named(item):
        if isinstance(item, dict):
            require(set(item) == {"@id"}, "Expected an explicit resource reference")
            return item
        target = context.get(item) if isinstance(item, str) else None
        require(isinstance(target, str) and target.startswith(ORIGIN + "/")
                and item and not item.startswith("@") and ":" not in item
                and not any(c.isspace() for c in target), "Invalid local resource label")
        return {"@id": target}

    result = value.copy()
    for key in properties:
        require(re.fullmatch("[a-z][a-zA-Z]*", key) and key in value
                and context[key] in (
                    {"@id": "http://schema.org/" + key, "@type": "@vocab"},
                    {"@id": "http://schema.org/" + key, "@type": "@vocab", "@container": "@set"}),
                f"Invalid resource property {key}")
        obj = value[key]
        result[key] = [named(v) for v in obj] if isinstance(obj, list) else named(obj)
    return result


def collect_nodes(documents, url):
    """Merge named nodes from compact Schema.org projections without fetching contexts.

    This is a structural check, not a general JSON-LD processor. It accepts inline
    and referenced entities, lists, graph wrappers and supplemental scripts.
    """
    named, anonymous = {}, []

    def visit(value, base, terms=None, field=None):
        if isinstance(value, list):
            return [visit(v, base, terms, field) for v in value]
        if not isinstance(value, dict):
            # Resolve only properties with an explicit matching Schema.org
            # definition. Preserve IRI strings as strings for the separate
            # check against recursive expansion of nested objects.
            if terms and isinstance(value, str) and field in terms:
                definition = terms[field]
                if definition == {"@id": "https://schema.org/" + field, "@type": "@id"}:
                    return urljoin(base, value)
                if field == "name" and definition == {"@id": "https://schema.org/name", "@language": "fa"}:
                    return {"@value": value, "@language": "fa"}
            return value
        for context in as_list(value.get("@context", [])):
            if not isinstance(context, dict):
                terms = None
                continue
            if context.get("@base"):
                base = urljoin(base, context["@base"])
            terms = {**(terms or {}), **context}
        if "@graph" in value:
            visit(image_dimensions(value["@graph"]), base, terms)
        value = _resource_terms(value)
        ident = value.get("@id")
        node = {k: visit(v, base, terms, k) for k, v in value.items()
                if k not in {"@id", "@context", "@graph"}}
        # Keep the local name language when a Reader fixture flattens a
        # nested profile. Explicit value objects above retain their own tags.
        if value.get("@context") == {"name": {"@id": "https://schema.org/name", "@language": "fa"}}:
            node["@context"] = value["@context"]
        if ident is None:
            if "@type" in node:
                anonymous.append(node)
            return node
        ident = urljoin(base, ident)
        if node:
            target = named.setdefault(ident, {"@id": ident})
            for key, item in node.items():
                if key not in target or target[key] == item:
                    target[key] = item
                else:
                    # Additional declarations must not overwrite a conflicting claim.
                    current = as_list(target[key])
                    target[key] = current + [v for v in as_list(item) if v not in current]
        return {"@id": ident}

    for document in documents:
        for data in as_list(document):
            require(isinstance(data, dict) and data.get("@context"), "missing JSON-LD context")
            visit(data, url)
    return list(named.values()) + anonymous, named


def address(value, base):
    if isinstance(value, dict):
        value = value.get("@id")
    require(isinstance(value, str), "missing or invalid URL")
    return urljoin(base, value)


def corpus_documents(documents):
    """Identify an inline scientific corpus, not merely its Dataset description.

    RDF equivalence of the entire document is checked in semantic.py. Only nodes
    inside a document containing the guide's Q&A can describe other pages of the
    distributed guide. A small Dataset card must not bypass the linked edition's
    full question/answer validation.
    """
    for document in documents:
        if isinstance(document, dict) and "@graph" in document and document.get("@context"):
            _, named = collect_nodes([document], ORIGIN + "/")
            if ("Dataset" in types(named.get(DATASET, {})) and
                    any(types(node) & {"Question", "Answer"} for node in named.values())):
                yield document, named


def check_schema(doc, url, public, metrics=None, *, source=None):
    documents = active_documents(doc) if source is None else source
    nodes, by_id = collect_nodes(documents, url)
    pages = [n for n in nodes if any(t.endswith("Page") for t in types(n))
             and any(address(v, url) == url for v in as_list(n.get("url", n.get("@id", []))))]
    homepage = url == ORIGIN + "/"
    guide = bool(doc.xpath('//meta[@name="guide-reader-resource"]'))
    if guide or homepage or any("MedicalWebPage" in types(n) for n in nodes):
        require(pages, "missing active JSON-LD page for canonical URL")
    if homepage:
        require(any("ProfilePage" in types(n) for n in pages), "missing homepage profile")
    embedded = list(corpus_documents(documents)) if homepage else []
    require(len(embedded) <= 1, "duplicate homepage dataset")
    corpus = embedded[0][1] if embedded else {}
    owners, page_urls = {}, set()
    for node in corpus.values():
        if not any(t.endswith("Page") for t in types(node)) or "url" not in node:
            continue
        for target in as_list(node["url"]):
            owner = address(target, url)
            page_urls.add(owner)
            for trail in as_list(node.get("breadcrumb", [])):
                if isinstance(trail, dict) and "@id" in trail:
                    owners.setdefault(trail["@id"], set()).add(owner)
    profiles = {p["@id"] for p in pages if p.get("@id") and "ProfilePage" in types(p)}
    # Exclude script/style/template and explicitly hidden content from support for claims.
    text = compact("".join(doc.xpath(
        "//body//text()[not(ancestor::script or ancestor::style or ancestor::template or ancestor::*[@hidden])]"
    )))
    for page in pages:
        medical = "MedicalWebPage" in types(page)
        profile = "ProfilePage" in types(page)
        if not (guide or medical or profile):
            continue
        languages = [literal(lang) for lang in as_list(page.get("inLanguage", []))]
        if medical or profile or languages:
            require(doc.get("lang").lower() in [x.lower() for x in languages],
                    "JSON-LD language differs from HTML")
        entities = [resolve(e, by_id) for e in as_list(page.get("mainEntity", []))]
        if medical or profile or entities:
            require(entities and all(types(e) for e in entities), "unresolved main entity")
        if homepage and profile:
            require({e.get("@id") for e in entities} == {DOCTOR}, "homepage profile identity mismatch")
            person = entities[0]
            require(types(person) & {"Person", "IndividualPhysician"} and
                    any(compact(n) and compact(n) in text for n in as_list(person.get("name", []))),
                    "profile name absent from page")
            verify_registration(person, by_id)
        # A search, category or utility page need not make clinical authorship claims.
        # Published medical pages must attribute both writing and review to the physician.
        roles = [role for role in ("author", "reviewedBy") if medical or (guide and role in page)]
        for role in roles:
            people = [resolve(p, by_id) for p in as_list(page.get(role, []))]
            require(any(p.get("@id") == DOCTOR for p in people), f"incorrect physician {role}")
            if medical and role == "reviewedBy":
                # The present medical edition attests only the physician. An
                # extra reviewer needs separate evidence before publication.
                for prefix in ("schema:", "https://schema.org/", "http://schema.org/"):
                    people.extend(resolve(p, by_id) for p in as_list(page.get(prefix + role, [])))
                require(all(p.get("@id") == DOCTOR for p in people), "unsupported physician reviewedBy")
        if roles:
            physician = by_id.get(DOCTOR, {})
            require(types(physician) & {"Person", "IndividualPhysician"}, "invalid physician type")
            verify_registration(physician, by_id)
    questions = 0
    for n in nodes:
        if "BreadcrumbList" in types(n):
            for owner in owners.get(n.get("@id"), {url}):
                check_breadcrumb(n, owner, public, by_id)
        if "Question" in types(n):
            target = urlsplit(address(n.get("url", url), url))
            source = target._replace(fragment="").geturl()
            if source == url:
                questions += 1
            else:
                # This homepage also contains the guide itself. Only an explicit
                # membership in the guide can point at a different article.
                question = corpus.get(n.get("@id"), {})
                parents = {address(item, url) for item in as_list(question.get("isPartOf", []))}
                require(source in public and source in page_urls and profiles & parents,
                        "question points to a different page")
                if metrics is not None:
                    metrics["corpus_questions"] += 1
            if target.fragment:
                section = doc.get_element_by_id(unquote(target.fragment), None)
                require(section is not None, f"missing question anchor {target.fragment}")
                require(compact(n["name"]) in compact(section.text_content()),
                        f"question label differs at {target.fragment}")
            require(compact(n["name"]) and compact(n["name"]) in text, "question absent from visible body")
            answers = as_list(n.get("acceptedAnswer", []))
            require(answers, "question has no answer")
            for ref in answers:
                answer = resolve(ref, by_id)
                require("Answer" in types(answer) and compact(answer["text"]) and compact(answer["text"]) in text,
                        f"answer absent from visible body: {answer.get('@id')}")
    return questions


def local_json(root, href):
    target = urlsplit(urljoin(ORIGIN + "/", href))
    require(target.scheme + "://" + target.netloc == ORIGIN, f"nonlocal Reader resource: {href}")
    path = (root / unquote(target.path).lstrip("/")).resolve()
    require(path.is_relative_to(root.resolve()), f"resource escapes dist: {href}")
    return strict_json.loads(path.read_text(encoding="utf-8"))


def check_search(search, ids):
    if search.get("schemaVersion") == 2:
        search = decode_search(search)
    require(search["records"] and search["anchors"], "empty Reader search")
    for key, href in search["anchors"].items():
        require(key in ids["/"], f"unknown Reader anchor {key}")
        target = urlsplit(urljoin(ORIGIN + "/", href))
        dest = unquote(target.path)
        require(target.scheme + "://" + target.netloc == ORIGIN and dest in ids and
                (not target.fragment or unquote(target.fragment) in ids[dest]), f"invalid Reader destination {href}")
    seen = set()
    for rec in search["records"]:
        key = rec["id"]
        require(key not in seen and search["anchors"].get(key) == rec["href"], f"search route mismatch: {key}")
        seen.add(key)
        el = ids["/"][key]
        scope = el.getparent() if el.tag in {"video", "span"} else el
        require(compact(rec["text"]) and compact(rec["text"]) in compact(scope.text_content()),
                f"stale Reader search text: {key}")
    return len(seen)


def script_document(record):
    """Read either a JSON document or the original string representation."""
    return record["document"] if "document" in record else strict_json.loads(record["text"])


def projection(documents):
    """Compare static claims regardless of script partitions, order or HTML ids.

    Preserve distinct contexts and all node properties. Array order within
    an individual property remains significant for this conservative check.
    """
    def key(value):
        return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"))

    def contexts(obj):
        if isinstance(obj, dict):
            if "@context" in obj:
                yield key(obj["@context"])
            for v in obj.values():
                yield from contexts(v)
        elif isinstance(obj, list):
            for v in obj:
                yield from contexts(v)

    nodes, _ = collect_nodes(documents, ORIGIN + "/")
    return set(contexts(documents)), sorted(key(n) for n in nodes)


def check_reader_metadata(home, meta):
    # Runtime compatibility is tested separately by Reader navigation tests.
    active = active_documents(home)
    restored = [script_document(s) for s in meta["scripts"]]
    if meta.get("schemaVersion") == 3:
        require("canonicalGraph" not in meta, "v3 Reader graph must be active")
        inert = (strict_json.loads(s.text) for s in home.xpath("//script[@type]")
                 if s.get("type").partition(";")[0].strip().lower() == "application/json"
                 and s.text and '"@graph"' in s.text)
        require(not any(corpus_documents(inert)), "duplicate inert Reader dataset")
        direct, deferred = (list(corpus_documents(x)) for x in (active, restored))
        if direct or deferred:
            require(len(direct) == len(deferred) == 1 and
                    (direct[0][0] == deferred[0][0] or
                     projection([direct[0][0]]) == projection([deferred[0][0]])),
                    "missing, duplicate or stale Reader dataset")
        else:
            # Compact profiles may describe a Dataset without embedding its
            # scientific corpus. Require the home identity in
            # both paths before comparing all claims, including supplements.
            for documents in (active, restored):
                nodes, _ = collect_nodes(documents, ORIGIN + "/")
                profiles = [node for node in nodes if "ProfilePage" in types(node)
                            and any(address(u, ORIGIN + "/") == ORIGIN + "/"
                                    for u in as_list(node.get("url", [])))]
                require(profiles and all({address(x, ORIGIN + "/")
                        for x in as_list(node.get("mainEntity", []))} == {DOCTOR} for node in profiles),
                        "missing or conflicting Reader home subject")
    else:
        graph = script_document(meta["canonicalGraph"])
        require(any(strict_json.loads(s.text) == graph for s in home.xpath('//script[@type="application/json"]')),
                "stale Reader graph metadata")
    require(projection(restored) == projection(active), "stale Reader active JSON-LD")


def article_content(doc):
    articles = doc.xpath('//article[contains(concat(" ",normalize-space(@class)," "), " medical-guide ")]')
    if not articles:
        articles = doc.xpath("//article[not(ancestor::article)]")
    require(articles, "missing Reader article content")
    # Inline discovery data lives separately in the deferred Reader. Compare it
    # with check_reader_metadata, and compare the article exactly as snapshot()
    # sees it after lifting the JSON-LD into the head.
    result = []
    for article in articles:
        article = deepcopy(article)
        for block in article.xpath('.//script[@type="application/ld+json"]'):
            block.drop_tree()
        result.append((article.text_content(), article.xpath(".//@id"),
                       [(element.tag, [element.get(k) for k in ("itemscope", "itemtype", "itemid",
                                                                 "itemprop", "itemref", "content", "href", "lang", "dir")])
                        for element in article.xpath('. | .//*[@itemscope or @itemprop or @itemref or @href]')]))
    return result


def check_reader_signatures(home, guide, reader, metadata, search):
    # During a cold start the runtime also checks the meta inside guide.html.
    signature = guide.get("sourceSignature")
    require(isinstance(signature, str) and re.fullmatch(r"[0-9a-f]{64}", signature)
            and signature == metadata.get("sourceSignature") == search.get("sourceSignature"),
            "Inconsistent Reader resource signatures")
    for doc in (home, reader):
        require(doc.xpath('//head/meta[@name="guide-source-signature"]/@content') == [signature],
                "Stale or missing Reader document signature")


def check_reader(root, home, ids):
    def resource(name):
        urls = home.xpath(f'//meta[@name="{name}"]/@content')
        require(len(set(urls)) == 1, f"missing or conflicting {name}")
        return local_json(root, urls[0])

    guide = resource("guide-reader-resource")
    reader = html.document_fromstring(guide["html"])
    require(article_content(reader) == article_content(home), "Reader article or anchors differ from homepage")
    metadata = local_json(root, guide["metadataPath"])
    search = resource("guide-search-resource")
    check_reader_signatures(home, guide, reader, metadata, search)
    check_reader_metadata(home, metadata)
    return check_search(search, ids)


def sitemap(root):
    xml = etree.parse(str(root / "sitemap.xml"), etree.XMLParser(resolve_entities=False, no_network=True))
    entries = xml.findall(f"{SITEMAP}url")
    require(all(len(e.findall(f"{SITEMAP}loc")) == 1 for e in entries), "expected one loc per sitemap URL")
    locs = [e.findtext(f"{SITEMAP}loc") for e in entries]
    require(locs and len(set(locs)) == len(entries), "empty or duplicate sitemap URLs")
    require(ORIGIN + "/" in locs, "homepage missing from sitemap")
    return set(locs)


def check_crawl(text, public, agent="googlebot"):
    """Check local robots rules for the submitted URLs. Does not model edge overrides.

    Match product groups before falling back to *. Combine repeated groups,
    prefer the longest matching rule and allow on ties. Only * and a final $
    have special path meaning (RFC 9309, Google Search robots specification).
    """
    def normalized(path):
        # Compare UTF-8 octets, retaining escapes for reserved characters.
        def escape(m):
            c = chr(int(m[1], 16))
            return c if c.isascii() and (c.isalnum() or c in "-._~") else m[0].upper()

        return re.sub(r"%([0-9a-fA-F]{2})", escape, quote(path, safe="/%:?&=;+$,@!*'()[]"))

    groups, agents, in_rules = {}, set(), False
    for line in text.lstrip("\ufeff").splitlines():
        name, sep, value = line.partition("#")[0].partition(":")
        key, value = name.strip().casefold(), value.strip()
        if key == "user-agent" and value:
            if in_rules:
                agents, in_rules = set(), False
            agents.add(value.casefold())
            groups.setdefault(value.casefold(), [])
        elif sep and key in ("allow", "disallow") and agents:
            in_rules = True
            if not value.startswith("/"):
                continue
            path = normalized(value)
            # fnmatch's ? and [ are literal in REP.
            pattern = path.removesuffix("$").replace("[", "[[]").replace("?", "[?]")
            if not path.endswith("$"):
                pattern += "*"
            for token in agents:
                groups[token].append((len(path), key == "allow", pattern))
    rules = groups.get(agent.casefold(), groups.get("*", []))
    for url in sorted(public):
        u = urlsplit(url)
        target = normalized((u.path or "/") + ("?" + u.query if u.query else ""))
        matches = ((score, allow) for score, allow, pattern in rules if fnmatchcase(target, pattern))
        require(max(matches, default=(0, True))[1], f"robots.txt blocks {agent} on sitemap URL {url}")


def check_fragments(links, ids):
    """Check ordinary same-origin HTML links, excluding text directives and non-HTML targets."""
    count = 0
    for source, href in links:
        target = urlsplit(urljoin(ORIGIN + source, href))
        path = unquote(target.path)
        if target.netloc != urlsplit(ORIGIN).netloc or path not in ids:
            continue
        fragment = unquote(target.fragment.split(":~:", 1)[0])
        if fragment and fragment.casefold() != "top":
            require(fragment in ids[path], f"{source}: missing anchor for {href}")
            count += 1
    return count


def validate(root, compare_visible=None):
    public = sitemap(root)
    robots = root / "robots.txt"
    if robots.is_file():
        check_crawl(robots.read_bytes()[:500 * 1024].decode("utf-8-sig", "replace"), public)
    home = None
    files = {p.relative_to(root) for p in root.rglob("*.html")}
    if compare_visible:
        require(files == {p.relative_to(compare_visible) for p in compare_visible.rglob("*.html")},
                "HTML inventory changed vs comparison directory")
        repairs = answer_layout.comparisons(compare_visible, root)
    ids, indexed, links = {}, set(), []
    titles, descriptions = Counter(), Counter()
    metrics = Counter()
    questions = 0
    for path in sorted(files):
        try:
            doc = load_page(root / path)
            key = route(path)
            url = ORIGIN + key
            require(key not in ids, f"duplicate clean route {key}")
            ids[key] = {e.get("id"): e for e in doc.xpath("//*[@id]")}
            if key == "/":
                home = doc
            if validate_html(doc, url):
                indexed.add(url)
                titles[doc.xpath("string(//head/title)").strip()] += 1
                descriptions[doc.xpath('string(//head/meta[@name="description"]/@content)').strip()] += 1
            links.extend((key, href) for href in doc.xpath('//a[contains(@href,"#")]/@href'))
            if doc.xpath('//meta[@name="guide-reader-resource"]'):
                require(url in public, "Reader page missing from sitemap")
            questions += check_schema(doc, url, public, metrics)
            if compare_visible:
                before, labels = text_view(load_page(compare_visible / path))
                expected = answer_layout.expected_text(before, repairs.get(path.as_posix(), ()))
                require(text_view(doc) == (expected, labels), "static UI text changed")
        except (ValueError, KeyError, TypeError, AttributeError, IndexError, etree.Error) as exc:
            raise ValueError(f"{path}: {exc}") from exc
    require(public <= indexed, f"missing or non-indexable sitemap pages: {public - indexed}")
    require(home is not None, "missing homepage")
    records = check_reader(root, home, ids)
    # Keep verifying every distributed question and its visible answer against
    # the complete guide, even though its profile no longer repeats the corpus.
    linked_profile = home.xpath('//head/link[@rel="describedby" and @href="/graph.compact.jsonld"]')
    if linked_profile or not list(corpus_documents(active_documents(home))):
        source = strict_json.loads((root / "graph.compact.jsonld").read_bytes())
        require(list(corpus_documents([source])), "missing linked scientific edition")
        check_schema(home, ORIGIN + "/", public, metrics, source=[source])
    return dict(html=len(files), sitemap=len(public), questions=questions, search_records=records,
                corpus_questions=metrics["corpus_questions"],
                internal_fragments=check_fragments(links, ids), duplicate_titles=sum(n > 1 for n in titles.values()),
                missing_descriptions=descriptions[""],
                duplicate_descriptions=sum(n > 1 for desc, n in descriptions.items() if desc),
                compared_html=len(files) if compare_visible else 0)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("dist", type=Path)
    parser.add_argument("--compare-visible", type=Path)
    args = parser.parse_args()
    try:
        print(json.dumps(validate(args.dist, args.compare_visible)))
    except (OSError, ValueError, KeyError, TypeError, AttributeError, IndexError, etree.Error) as error:
        parser.exit(1, f"Page validation failed: {error}\n")
