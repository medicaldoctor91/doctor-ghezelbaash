"""Check local dataset, archive and evidence links. No claims about live sources."""
import argparse
from collections import Counter
from hashlib import sha256
import json
from pathlib import Path
import re
from urllib.parse import unquote, urlsplit

if __package__:
    from . import strict_json
    from .pages import active_documents, address, collect_nodes, resolve, types
    from .pages import DOCTOR, ORIGIN, as_list, compact, literal, load_page, require, route
else:
    import strict_json
    from pages import active_documents, address, collect_nodes, resolve, types
    from pages import DOCTOR, ORIGIN, as_list, compact, literal, load_page, require, route

SITE = ORIGIN + "/"
GRAPH = SITE + "graph.jsonld"
DATASET = GRAPH + "/dataset"
DCT = "http://purl.org/dc/terms/"
SHA = re.compile("[0-9a-f]{64}")
ONT = SITE + "ontology/"
OA = "http://www.w3.org/ns/oa#"
SC = "https://schema.org/"
ANNOTATION_CLAIMS = {"annotationReviewedAt", "annotationReviewedBy", "annotationApprovalStatus",
                     "annotationReviewConfigSha256", "annotationReviewBasis", "reviewAttestation"}
REVIEW_CLAIMS = ANNOTATION_CLAIMS | {"lastReviewed", "reviewedBy", "reviewedAt", "annotationReviewStatus"}


def index(items, key):
    result = {}
    for item in items:
        ident = item[key]
        require(ident and ident not in result, f"Missing or repeated {key}: {ident}")
        result[ident] = item
    require(result, f"No records with {key}")
    return result


def refs(values):
    return {v["@id"] if isinstance(v, dict) else v for v in as_list(values)}


def check_policy(policy):
    """A snapshot is bound to its own record and revision, independent of site edits."""
    concept, current = policy["concept"], policy["currentArchive"]
    require(policy["canonicalDatasetIri"] == DATASET, "Wrong dataset IRI")
    require(concept["role"] == "general" and current["role"] == "current_exact",
            "Confused collection and exact DOI roles")
    index([concept, current, *policy["historical"]], "doi")
    for item in [concept, current, *policy["historical"]]:
        doi = item["doi"]
        require(re.fullmatch(r"10\.5281/zenodo\.[1-9][0-9]*", doi)
                and item["url"] == "https://doi.org/" + doi
                and ("recordId" not in item or str(item["recordId"]) == doi.split(".")[-1]),
                f"Zenodo record or DOI mismatch: {doi}")
        if "sourceCommitReference" in item or item is current:
            # Resolve only local policy pointers. Never follow a URL or filesystem path.
            ref = item.get("sourceCommitReference", "")
            require(ref.startswith("doi-policy.json#/"), f"Unbound archive revision: {ref}")
            target = policy
            for part in ref.split("#/")[1].split("/"):
                part = part.replace("~1", "/").replace("~0", "~")
                target = target[int(part)] if isinstance(target, list) else target[part]
            revision = item.get("originalScientificSourceCommit", item["sourceCommit"])
            require(target == revision and re.fullmatch("[0-9a-f]{40}|[0-9a-f]{64}", revision),
                    f"Wrong scientific revision: {ref}")
    binding = policy["downloadBindings"]
    record = current["recordId"]
    prefix = f"https://zenodo.org/records/{record}/files/"
    bundle = binding["bundle"]
    leaf = unquote(bundle.removeprefix(prefix))
    require(binding["recordId"] == record and binding["publicPrefix"] == prefix
            and binding["apiPrefix"] == prefix.replace(".org/", ".org/api/")
            and bundle.startswith(prefix) and leaf not in ("", ".", "..")
            and not any(c in leaf for c in "/\\?#"), "Invalid exact archive download binding")


def check_dataset(files, graph, prov):
    policy = files["doi-policy.json"]
    check_policy(policy)
    concept, current = policy["concept"], policy["currentArchive"]
    package, croissant = files["datapackage.json"], files["croissant.json"]
    csv = files["entity-facts.csv-metadata.json"]
    require(files["release-provenance.json"]["doiPolicy"] == policy
            and package["x-doi-policy"] == policy, "Divergent DOI policy copies")
    version = graph[DATASET]["version"]
    edition = package["edition"]
    release = graph[DATASET]["dcat:hasCurrentVersion"]["@id"]
    require(package["id"] == croissant["@id"] == csv[DCT + "isPartOf"]["@id"] == DATASET
            and package["version"] == croissant["version"] == csv["https://schema.org/version"] == version
            and croissant["dct:hasVersion"]["@id"] == csv[DCT + "hasVersion"]["@id"] == release,
            "Inconsistent dataset or release identity")
    require(croissant["creator"]["@id"] == csv[DCT + "creator"]["@id"] == DOCTOR
            and DOCTOR in {c["path"] for c in package["contributors"] if c["role"] == "author"},
            "Inconsistent dataset author")
    doi_urls = {concept["url"], current["url"]}
    for links in [refs(croissant["dct:references"]), refs(csv[DCT + "references"]),
                  {s["path"] for s in package["sources"]}]:
        require(doi_urls <= links, "Missing collection or snapshot DOI reference")
    for nodes in [graph, prov]:
        dataset = nodes[DATASET]
        require(dataset["creator"]["@id"] == dataset["publisher"]["@id"] == DOCTOR
                and dataset["version"] == dataset["dcat:version"] == version
                and dataset["dcat:hasCurrentVersion"]["@id"] == release
                and nodes[release]["version"] == version
                and nodes[release]["dcterms:isVersionOf"]["@id"] == DATASET
                and concept["url"] in refs(dataset["dcterms:relation"]), "Wrong graph dataset identity")
        archive = nodes[current["url"]]
        source = archive["prov:wasDerivedFrom"]["@id"]
        require(archive["identifier"] == current["doi"] and archive["url"] == current["url"]
                and archive["version"] == current["packagingVersion"]
                and archive["about"]["@id"] == DATASET
                and archive["dcterms:isVersionOf"]["@id"] == concept["url"]
                and source == graph[current["url"]]["prov:wasDerivedFrom"]["@id"]
                and source.rstrip("/").split("/")[-1] == current["sourceCommit"],
                "Wrong archive identity or source")
    bindings = [v for v in graph.values() if "dcat:downloadURL" in v
                and current["url"] in refs(v.get("about", []))]
    require(len(bindings) == 1, "Missing or ambiguous exact archive distribution")
    binding = bindings[0]
    require(binding["dcat:downloadURL"]["@id"] == policy["downloadBindings"]["bundle"]
            and binding["about"]["@id"] == current["url"]
            and binding["identifier"] == "DOI:" + current["doi"]
            and binding["dcat:accessURL"]["@id"] == concept["url"]
            and binding["dcat:isDistributionOf"]["@id"] == DATASET, "Wrong graph archive download")
    identifiers = [graph.get(ref.get("@id"), ref) for ref in graph[DATASET]["identifier"]
                   if isinstance(ref, dict)]
    for role, record in [("Zenodo Concept DOI", concept), ("Zenodo Version DOI", current)]:
        require(any(i.get("propertyID") == role and i.get("value") == record["doi"]
                    and i.get("url") == record["url"] for i in identifiers)
                and any(isinstance(i, dict) and i.get("value") == record["doi"]
                        for i in croissant["identifier"]), f"Incorrect {role} identifier")
    for record in policy["historical"]:
        if "entityIri" in record:
            old = graph[record["entityIri"]]
            require(old["version"] == record["version"] and any(
                isinstance(i, dict) and i.get("value") == record["doi"] and i.get("url") == record["url"]
                for i in as_list(old["identifier"])), f"Incorrect historical DOI: {record['doi']}")
    for node in graph.values():
        if {"Person", "PhysiciansOffice"} & set(as_list(node.get("@type"))) or node["@id"] == DATASET:
            require(not any(urlsplit(url).hostname in ("doi.org", "dx.doi.org")
                            for url in refs(node.get("sameAs", []))), f"DOI used as identity: {node['@id']}")
    return {"version": version, "edition": edition}


# Keep the original recorded URL in the evidence snapshot. A published
# retrieval link may use only an independently checked, dated capture of
# that same resource. This does not change any assessment or review status.
CAPTURES = {
    SITE + "evidence-tajrobe-wiki": ("https://tajrobe.wiki/profile/dr-mohammad-saeed-ghazlbash",
                                    "20261020152921"),
}


def check_sources(sources, graph, prov):
    registry = SITE + "external-identity-evidence-registry"
    assessments = set()
    require(CAPTURES.keys() <= sources.keys(), "Missing archived evidence record")
    for ident, item in sources.items():
        url = item["url"]
        if ident in CAPTURES:
            original, stamp = CAPTURES[ident]
            url = f"https://web.archive.org/web/{stamp}/{original}"
            require(item["url"] == original and all(
                ident in edition and edition[ident].get("dcterms:identifier") == original
                and edition[ident].get("archivedAt") == {"@id": url}
                and edition[ident].get("url") == url
                and edition[ident].get("mainEntity") == {"@id": DOCTOR}
                for edition in (graph, prov)), f"Archived evidence mismatch: {ident}")
        require(ident in graph and graph[ident].get("url", "") == url
                and refs(graph[ident].get("supports", [])) == set(item["supports"]) <= graph.keys(),
                f"Evidence URL or supporting links differ: {ident}")
        require(set(item["assessmentIds"]) == {a["id"] for a in item["assessments"]},
                f"Missing evidence assessment: {ident}")
        for assessment in item["assessments"]:
            key = assessment["id"]
            assessments.add(key)
            for nodes in (graph, prov):
                node = nodes[key]
                require(node["isBasedOn"] == ident and refs(node["about"]) == set(assessment["aboutIds"])
                        and ident in assessment["aboutIds"] and node["isPartOf"]["@id"] == registry
                        and node["prov:hadMember"]
                        and {p["propertyID"] for p in node["prov:hadMember"]}
                        == {p["propertyID"] for p in graph[key]["prov:hadMember"]}
                        and all(assessment[prop["propertyID"]] == prop["value"]
                                for prop in node["prov:hadMember"]), f"Assessment mismatch: {key}")
        for obs in item["sourceObservation"]["observations"]:
            if "evidenceIds" in obs:
                require(ident in obs["evidenceIds"] and set(obs["evidenceIds"]) <= sources.keys()
                        and obs["url"] == item["url"] and SHA.fullmatch(obs["sourceHashSha256"])
                        and (obs["observedAt"] != item["observedAt"]
                             or obs["sourceHashSha256"] == item["sourceHashSha256"]),
                        f"Observation mismatch: {ident}")
            else:
                node = graph[obs["id"]]
                require(node["observedOnSource"]["@id"] == ident
                        and node["observationDate"]["@value"] == obs["observedAt"],
                        f"Observation link mismatch: {ident}")
    expected = {key for key, node in prov.items() if "prov:hadMember" in node
                and registry in refs(node.get("isPartOf", []))}
    require(assessments == expected, "Orphaned evidence assessment")


def check_pending_claims(documents, url, pending_ids):
    """Check the meaning of properties on pending excerpts, including aliases.

    Resolve only local contexts and the site's ordinary Schema.org vocabulary.
    This is a restricted predicate projection, not a standalone RDF validator.
    """
    from rdflib import Dataset

    def local(value, context=False):
        if isinstance(value, list):
            return [local(item, context) for item in value]
        if isinstance(value, dict):
            require("@import" not in value, "Unsupported JSON-LD context import")
            return {key: local(item, key == "@context") for key, item in value.items()}
        if context and value is not None:
            require(value in ("https://schema.org", "https://schema.org/",
                              "http://schema.org", "http://schema.org/"),
                    "Unresolved remote context during editorial review")
            return {"@vocab": SC, "schema": SC}
        return value

    pending = set(pending_ids)
    for doc in documents:
        dataset = Dataset(default_union=True)
        dataset.parse(data=json.dumps(local(doc)), format="json-ld", publicID=url)
        for subject, predicate in dataset.subject_predicates():
            if str(subject) in pending:
                term = re.split(r"[/#:]", str(predicate))[-1]
                require(term not in REVIEW_CLAIMS, f"Editorial review claim: {subject}")


def check_public_claims(doc, url, graph, facts, questions, *, pending_ids=()):
    """Cross-check active Schema.org claims only where they overlap known identities.

    The complete graph is checked separately. Supplemental scripts, unrelated
    profiles and new questions do not have to mirror the scientific dataset.
    """
    documents = active_documents(doc)
    if pending_ids:
        check_pending_claims(documents, url, pending_ids)
    nodes, named = collect_nodes(documents, url)

    def links(node, prop):
        return {address(v, url) for key in (prop, "schema:" + prop, SC + prop)
                for v in as_list(node.get(key, [])) if isinstance(v, str)
                or isinstance(v, dict) and "@id" in v}

    doctor = named.get(DOCTOR, {})
    person = graph[DOCTOR]
    practices = refs(person.get("owns", [])) & refs(person.get("practicesAt", []))
    require(not types(doctor) & {"PhysiciansOffice", "Organization", "LocalBusiness"}
            and not practices & (links(doctor, "worksFor") | links(doctor, "affiliation")
                                 | links(doctor, "sameAs")), f"Physician and practice conflict on {url}")
    for practice in practices:
        office = named.get(practice, {})
        require(not types(office) & {"Person", "IndividualPhysician"}
                and DOCTOR not in links(office, "employee") | links(office, "sameAs"),
                f"Practice and physician conflict on {url}")

    for node in nodes:
        ident = node.get("@id")
        if "ProfilePage" in types(node) and ident in graph and "mainEntity" in node:
            if DOCTOR in refs(graph[ident].get("mainEntity", [])):
                require(links(node, "mainEntity") == {DOCTOR}, f"Conflicting profile subject: {ident}")
        if "Question" not in types(node):
            continue
        for ref in as_list(node.get("acceptedAnswer", [])):
            answer = resolve(ref, named)
            aid = answer.get("@id")
            if ident not in questions and aid not in facts:
                continue
            # Inline answers may omit their ID. Match by supported text in that
            # case. A reused identifier must refer to the right answer and author.
            candidates = questions.get(ident, ()) if ident else [facts[aid]]
            matches = [f for f in candidates if (not aid or f["answerId"] == aid)
                       and compact(f["question"]) == compact(node["name"])
                       and compact(f["answer"]) == compact(answer["text"])]
            require(matches, f"Published question and answer conflict: {ident} -> {aid} on {url}")
            require(any((links(node, "url") | links(answer, "url")) <= {f["sourceUrl"], f["htmlUrl"]}
                        and ("author" not in answer or f["physicianId"] in links(answer, "author"))
                        for f in matches), f"Published answer URL or author conflict: {aid} on {url}")
    return named


def editorial_excerpts(named, url, facts, by_location):
    """Project named answers linked to clinical passages outside the fact map."""
    for aid, answer in named.items():
        if "Answer" not in types(answer) or aid in facts:
            continue
        targets = {address(v, url) for v in as_list(answer.get("url", []))}
        if not any(target in by_location for target in targets):
            continue  # Unrelated FAQs do not need a clinical passage.
        text = literal(answer["text"])
        matches = [p for target in targets for p in by_location.get(target, []) if p["text"] == text]
        require(len(targets) == len(matches) == 1 and matches[0]["sourceUrl"] == url,
                f"Expected one exact editorial passage: {aid}")
        passage = matches[0]
        question = resolve(answer["parentItem"], named)
        require("Question" in types(question) and aid in refs(question["acceptedAnswer"])
                and literal(question["name"]) == passage["headingPath"][-1]
                and refs(answer["author"]) == {DOCTOR}, f"Editorial attribution mismatch: {aid}")
        # A page can name a reviewer without the derived Q&A having a review.
        for node in (question, answer):
            props = {re.split(r"[/#:]", k)[-1] for k in node}
            require(not props & REVIEW_CLAIMS, f"Editorial review claim: {aid}")
        status = passage["annotationReviewStatus"]
        require(status == "pending-physician-review" and not passage["relatedAnswerIds"]
                and not passage["matchedEvidenceBindings"]
                and ANNOTATION_CLAIMS.isdisjoint(passage), f"Unexpected editorial passage review: {aid}")
        yield {"questionId": question["@id"], "answerId": aid, "passageId": passage["passageId"],
               "htmlUrl": passage["htmlUrl"], "textHashSha256": sha256(text.encode()).hexdigest(),
               "annotationReviewStatus": status, "answerAuthorId": DOCTOR}


def check_editorial_map(mapping, excerpts):
    require(set(mapping) == {"scope", "passageSource", "inheritsPageReview", "records"}
            and mapping["scope"] == "page-local-editorial-excerpts"
            and mapping["passageSource"] == SITE + "clinical-passages.jsonl"
            and mapping["inheritsPageReview"] is False
            and isinstance(mapping["records"], list), "Invalid editorial scope")
    actual = index(mapping["records"], "answerId") if mapping["records"] else {}
    expected = index(excerpts, "answerId") if excerpts else {}
    require(actual.keys() == expected.keys(), "Editorial answer coverage differs")
    for aid, row in actual.items():
        require(row == expected[aid], f"Editorial mapping or review differs: {aid}")


def html_text(root, graph=None, facts=None, *, passages=None, editorial=None):
    pages = {}
    pending_ids = {row[k] for row in (editorial or {}).get("records", [])
                   for k in ("questionId", "answerId")}
    questions = {}
    by_location, excerpts = {}, []
    for passage in (passages or {}).values():
        by_location.setdefault(passage["htmlUrl"], []).append(passage)
    for fact in (facts or {}).values():
        questions.setdefault(fact["questionId"], []).append(fact)
    for file in root.rglob("*.html"):
        doc = load_page(file)
        url = ORIGIN + route(file.relative_to(root))
        if graph is not None:
            named = check_public_claims(doc, url, graph, facts, questions, pending_ids=pending_ids)
            if editorial is not None:
                excerpts.extend(editorial_excerpts(named, url, facts, by_location))
        for child in doc.xpath("//script|//style|//template"):
            child.drop_tree()
        pages[url] = {
            node.get("id"): compact(node.text_content()) for node in doc.xpath("//*[@id]")}
    if editorial is not None:
        check_editorial_map(editorial, excerpts)
    return pages


def check_anchor(record, pages, text):
    url, anchor = record["sourceUrl"], record["htmlId"]
    require(anchor and record["htmlUrl"] == url + "#" + anchor
            and anchor in pages.get(url, {}) and compact(text)
            and compact(text) in pages[url][anchor], f"Missing anchor or text: {record['htmlUrl']}")


def check_facts(facts, graph, prov, sources, pages, release):
    require(set(facts) == {i for i, n in graph.items() if "Answer" in as_list(n.get("@type"))},
            "Graph and fact-map answers differ")
    for ident, fact in facts.items():
        q, a = graph[fact["questionId"]], graph[ident]
        require(ident in refs(q["acceptedAnswer"]) and q["name"]["@value"] == fact["question"]
                and a["text"]["@value"] == fact["answer"] and fact["physicianId"] == DOCTOR
                and a["url"] == q["url"] and a["url"] in (fact["sourceUrl"], fact["htmlUrl"])
                and fact["release"] == release, f"Question or answer mismatch: {ident}")
        check_anchor(fact, pages, fact["question"])
        require(sha256(fact["answer"].encode()).hexdigest() == fact["answerHashSha256"],
                f"Answer hash mismatch: {ident}")
        entry = prov[fact["passageId"]]
        require(entry["isPartOf"]["@id"] == DATASET
                and entry["prov:specializationOf"]["@id"] == fact["htmlUrl"]
                and all(entry[k] == fact[k] for k in ("questionId", "answerId", "htmlUrl", "sourceUrl",
                    "answerHashSha256", "sourceHashSha256", "passageHashSha256"))
                and all(set(entry[k]) == set(fact[k]) <= graph.keys()
                        for k in ("evidenceIds", "claimEvidenceIds", "entityEvidenceIds")),
                f"Fact provenance mismatch: {ident}")
        require(set(fact["scopedEvidenceIds"]) == {b["sourceId"] for b in fact["evidenceBindings"]},
                f"Inconsistent scoped evidence: {ident}")
        for binding in fact["evidenceBindings"]:
            source = binding["sourceId"]
            require(source in graph and graph[source].get("url")
                    and (source in sources or SITE + "ontology/EvidenceSource" in as_list(graph[source]["@type"]))
                    and binding["supportedText"] and binding["supportedText"] in fact["answer"],
                    f"Invalid source or unsupported span: {ident}")


def check_review(review, facts, prov):
    """Validate local attestation links. The archived config bytes are external."""
    config = review["approvedConfig"]
    digest = config["sha256"]
    receipts = [n for n in prov.values() if n.get(ONT + "approvedConfigSha256") == digest
                and ONT + "approvedAnnotationCount" in n]
    require(SHA.fullmatch(digest) and len(receipts) == 1, "Missing or ambiguous review receipt")
    receipt = receipts[0]
    require(receipt[SC + "reviewedBy"]["@id"] == review["reviewerId"] == DOCTOR
            and receipt[SC + "dateCreated"]["@value"] == review["reviewedAt"]
            and receipt[ONT + "reviewAttestationType"] == review["attestationType"]
            and receipt[ONT + "approvedConfigSourceCommit"] == config["sourceCommit"]
            and receipt[ONT + "approvedConfigGitBlobSha1"] == config["gitBlobSha1"],
            "Wrong review attribution or config provenance")
    answers, evidence = Counter(), Counter()
    fields = ("scope", "supportNote", "verificationBasis", "sourceSection", "checkedAt",
              "evidenceKind", "supportRelation")
    for n in prov.values():
        if receipt["@id"] not in refs(n.get(ONT + "reviewAttestation", [])):
            continue
        target = n[OA + "hasTarget"]
        answer = target.get(OA + "hasSource", target)["@id"]
        require(n[ONT + "approvedConfigSha256"] == digest and n[SC + "reviewedBy"]["@id"] == DOCTOR
                and n.get(SC + "lastReviewed", {}).get("@value") == review["reviewedAt"]
                and n[ONT + "answerHashSha256"] == facts[answer]["answerHashSha256"]
                and n[ONT + "annotationApprovalStatus"] == review["approvalStatus"]
                and n[ONT + "annotationReviewStatus"] == review["reviewStatus"],
                f"Inconsistent review annotation: {answer}")
        if OA + "hasSource" in target:
            span = target[OA + "hasSelector"][OA + "exact"]
            amended = n.get(ONT + "supportNoteReviewedAt", {}).get("@value")
            evidence[answer, n[OA + "hasBody"]["@id"], span, amended,
                     *(n.get(ONT + f) for f in fields)] += 1
        else:
            answers[answer] += 1
    expected = Counter()
    for key, fact in facts.items():
        if fact.get("annotationApprovalStatus") != "physician-approved":
            continue
        require(fact.get("annotationReviewConfigSha256") == digest
                and fact.get("annotationReviewedBy") == DOCTOR
                and fact.get("annotationReviewedAt") == review["reviewedAt"]
                and fact.get("annotationReviewStatus") == review["reviewStatus"]
                and answers[key] == 1, f"Invalid answer approval: {key}")
        for binding in fact["evidenceBindings"]:
            require(binding["reviewConfigSha256"] == digest and binding["reviewedBy"] == DOCTOR
                    and binding.get("reviewedAt") == review["reviewedAt"]
                    and binding["reviewStatus"] == review["reviewStatus"],
                    f"Wrong evidence reviewer: {key}")
            expected[key, binding["sourceId"], binding["supportedText"], binding.get("supportNoteReviewedAt"),
                     *(binding.get(f) for f in fields)] += 1
    require(set(answers) == {i for i, f in facts.items()
                             if f.get("annotationApprovalStatus") == "physician-approved"}
            and len(answers) == receipt[ONT + "approvedAnnotationCount"] == config["answerCount"]
            and evidence == expected and sum(evidence.values()) == config["evidenceBindingCount"]
            == receipt[ONT + "approvedEvidenceBindingCount"], "Approval scope or evidence differs")


def check_source_credit(row, graph):
    """Use authorship of the source document, independently of speech or annotation review."""
    url = row["sourceUrl"]
    subject = SITE + "webpage" if url == SITE else url + "#webpage"
    page = graph.get(subject, {})
    # Crediting the page cannot be used to ascribe a patient's words to its author.
    if "mediaCue" in row:
        require({"author", "authorId", "speaker", "speakerId", "transcriptAuthorId"}.isdisjoint(row),
                f"Unsupported speech attribution: {row['htmlUrl']}")
    require(page.get("url") == url and subject in row["entityIds"]
            and DOCTOR in row["entityIds"], f"Missing passage source page: {url}")
    for role, key in (("author", "sourceAuthorId"), ("publisher", "sourcePublisherId")):
        require(row.get(key) == DOCTOR and refs(page.get(role, [])) == {DOCTOR},
                f"Wrong source {role} on {row['htmlUrl']}")
    require(row.get("reviewedBy") == sorted(refs(page.get("reviewedBy", []))),
            f"Passage reviewer differs from page: {row['htmlUrl']}")


def check_passages(passages, facts, graph, pages, release):
    edges = set()
    for key, row in passages.items():
        require(row["datasetId"] == DATASET and all(row[k] == v for k, v in release.items())
                and all(set(row[k]) <= graph.keys() for k in ("entityIds", "evidenceIds",
                        "clinicalConceptIds", "contextConceptIds")), f"Invalid passage links: {key}")
        check_anchor(row, pages, row["text"])
        check_source_credit(row, graph)
        # Hash the documented source scope, independent of key order in the JSONL.
        payload = {k: row[k] for k in ("htmlUrl", "language", "headingPath", "text")}
        encoded = json.dumps(payload, ensure_ascii=False, separators=(",", ":")).encode()
        require(sha256(row["text"].encode()).hexdigest() == row["textHashSha256"]
                and sha256(encoded).hexdigest() == row["sourceHashSha256"], f"Passage hash mismatch: {key}")
        edges.update((key, answer) for answer in row["relatedAnswerIds"])
        if row.get("annotationReviewStatus") == "derived-from-physician-reviewed-answer":
            require(row["relatedAnswerIds"] and row["annotationReviewedBy"] == DOCTOR
                    and all(row["annotationReviewConfigSha256"] == facts[a]["annotationReviewConfigSha256"]
                            for a in row["relatedAnswerIds"]), f"Wrong passage review reference: {key}")
        for binding in row["matchedEvidenceBindings"]:
            answer = binding["answerId"]
            require(binding.get("sourceId") and answer in row["relatedAnswerIds"]
                    and binding["supportedText"] in row["text"]
                    and any(all(k == "answerId" or b.get(k) == v for k, v in binding.items())
                            for b in facts[answer]["evidenceBindings"]), f"Misattributed passage evidence: {key}")
    expected = {(key, answer) for answer, fact in facts.items() for key in fact["relatedPassageIds"]}
    require(edges == expected, "Broken reciprocal passage and answer links")


def validate_dist(root):
    def read(name):
        return strict_json.loads((root / name).read_text(encoding="utf-8"))

    files = {name: read(name) for name in ("doi-policy.json", "release-provenance.json",
            "datapackage.json", "croissant.json", "entity-facts.csv-metadata.json")}
    graph, prov = (index(read(name)["@graph"], "@id") for name in ("graph.jsonld", "provenance.jsonld"))
    release = check_dataset(files, graph, prov)
    snapshot, mapping = read("evidence-snapshot.json"), read("fact-map.json")
    require(snapshot["subject"] == mapping["canonicalEntity"] == DOCTOR
            and mapping["sourceOfTruth"] == GRAPH and mapping["release"] == release
            and snapshot["edition"] == release["edition"], "Evidence subject or release mismatch")
    sources = index(snapshot["evidence"], "id")
    facts = index(mapping["records"], "answerId")
    check_sources(sources, graph, prov)
    with (root / "clinical-passages.jsonl").open(encoding="utf-8") as stream:
        passages = index(map(strict_json.loads, stream), "passageId")
    editorial = read("editorial-answer-map.json")
    pages = html_text(root, graph, facts, passages=passages, editorial=editorial)
    check_facts(facts, graph, prov, sources, pages, release)
    check_review(mapping["physicianReview"], facts, prov)
    check_passages(passages, facts, graph, pages, release)
    print(f"PASS: dataset and archive links, {len(sources)} evidence records, "
          f"{len(facts)} fact-map answers, {len(editorial['records'])} pending editorial excerpts "
          f"and {len(passages)} clinical passages (offline).")


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("dist", type=Path)
    try:
        validate_dist(cli.parse_args().dist)
    except (OSError, ValueError, KeyError, TypeError, IndexError) as error:
        raise SystemExit(f"FAIL: {error}") from error
