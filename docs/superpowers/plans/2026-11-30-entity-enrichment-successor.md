# Entity–Intent–Evidence successor candidate

Run after building a reviewed baseline: `npm run enrich:entity -- dist entity-enrichment-candidate`.
Run isolated unit tests: `node --test tests/entity-intent-enrichment.test.mjs`.

The successor projection preserves frozen baseline artifacts and original Query Matrix fields. It uses the existing canonical graph, Fact Map and clinical passages; binds taxonomy to exact answer hashes; distinguishes scoped evidence from broad context; and maps otherwise unmapped answers through their exact canonical questions. Explicitly scoped FDA and PubMed evidence has been checked against the existing canonical source URLs. The clinical reviewer field is preserved and does not imply that the new annotation has been physician-reviewed.

Live baseline validation (2026-11-30): 125 answers, 876 existing queries, 118 additional canonical-question aliases, 125 mapped answers, eight scoped evidence bindings. Observed coverage cells are based on annotated answers, not a claim of full clinical or search coverage. Actual clinical-passage corpus and full Node/Astro build must be validated in a reviewed environment before release. The output directory is a candidate, not a published dataset or DOI. A successor release plan must approve schema changes, platform row counts, evidence review and resource registration prior to promotion.

## Follow-up implementation

The candidate now binds 22 scoped source references across 19 answers. Clinical source support and clinician approval are distinct, and all new annotations remain pending physician review. Generic question retrieval is a corpus mapping, not a claim that a generic query identifies this physician. The output candidate has a measured SHA-256 inventory, no new DOI, and an actual checkout commit. Full source build integration is an explicit `npm run build:entity-candidate` command; the frozen baseline `npm run build` is unchanged. Publish only through the existing reserved successor release plan and authorized freeze promotion.

## Final review gates

The isolated candidate is not the canonical production projection. The full build must use the exact historical archive source pin read from the verified live release-provenance (not the website commit), and its candidate outputs must match the sealed live baseline. The answer content hash is recomputed, invalid evidence-node types rejected, and candidate annotations cannot confer clinician approval. The coverage matrix also exposes unused dimensions. All historical publication records and source-freeze enforcement remain intact. Pending: clinical approval, integration into canonical graph/provenance and registered production distributions, successor release plan and DOI reservation, reviewed source-freeze promotion, complete release validation, and coordinated publication. No clinical or publication approval is implied by passing candidate tests.

## Authority attribution and RDF projection

Verified public IRIMC identity/location and two PubMed coauthorship records are linked only to the matching spans in the three existing multilingual identity answers. General medical sources remain clinical-content evidence, not evidence of the physician's competence. Canonical evidenceIds and graphNodeIds are unchanged; candidateEvidenceIds and scopedEvidenceIds hold proposed links. All 125 canonical author relationships are derived from the existing Answer nodes; no attribution of the new annotations to the physician is manufactured. The candidate extends the existing provenance.jsonld with 31 scoped Web Annotation evidence selectors and 125 hash-bound intent annotations, and validates their RDF representation without expanding the active homepage graph. The new metadata is not a claim of Google ranking or endorsement. Candidate publication is blocked until clinical/semantic review and the existing release plan are complete.

## Maximum physician-centric canonical closure

The source transformation now closes all 125 existing Answer.author inverse relations via the existing authoredWork vocabulary, all 150 explicit Answer.about inverse relations via subjectOf (20 physician, 130 clinical topics), and three missing knowsAbout references. The canonical graph node inventory and actual medical service/offer inventory are unchanged. The 278-edge additive change is verified with reconstruction, negative tests and idempotence; existing article and profile guards retain their legacy scope. This is a real canonical source change, not a secondary authority entity. The historical archive remains unchanged; the new graph must not be published as its exact immutable snapshot.

## Integrated distribution verification

The exact normal website materializer now has an explicit unpublished integrated-preview mode. Fact Map, text retrieval, OA provenance and clinical passages are generated together before DCAT/Croissant/catalog checksums and final sealing, with coverage/report in the existing Fact Map. The platform-only query exporter derives all 994 rows from that same Fact Map. Schema evolution for the three existing viewer tables uses an explicit allowlist and lossless JSON serialization, preserving omitted vs null values. The publication packager rejects the preview and requires a reviewed successor and approved release plan; no historical DOI binding has been changed. Final release activation and actual clinical review are still separate gates; no external provider publication is performed by this PR.

## Selected 1.4.0 successor version

The requested target is 1.4.0 (archive packaging 1.4.0+zenodo.1). The npm package and lockfile root version are now aligned with this development target. The published dataset and DOI policy retain their actual 1.3.6/24354791 binding until the real reservation receipt is available. `docs/release-1.4.0-target.json` explicitly distinguishes the unreserved development target from an approved external release plan. Reserve through the existing reviewed-tag bootstrap workflow, preserving its durable-intent and single-POST guarantees. No synthetic DOI is permitted.

## Website-first correction (1.3.6 maintenance)

The subsequent user instruction prioritizes validated website delivery before platform alignment and the new archive reservation. Package and lockfile are restored to 1.3.6 without dependency changes; the 1.4.0 target remains separately recorded. Existing exact DOI bytes remain immutable. OA SpecificResource targets and TextQuoteSelectors receive deterministic, collision-checked IRIs derived from their evidence annotation IDs, satisfying the existing SHACL IRI requirement without weakening shape constraints or broadening claim support. New unit and RDF regression checks enforce this contract. No deployment or archive mutation is implied by this source change.
