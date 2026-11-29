# Entity–Intent–Evidence successor candidate

Run after building a reviewed baseline: `npm run enrich:entity -- dist entity-enrichment-candidate`.
Run isolated unit tests: `node --test tests/entity-intent-enrichment.test.mjs`.

The successor projection preserves frozen baseline artifacts and original Query Matrix fields. It uses the existing canonical graph, Fact Map and clinical passages; binds taxonomy to exact answer hashes; distinguishes scoped evidence from broad context; and maps otherwise unmapped answers through their exact canonical questions. Explicitly scoped FDA and PubMed evidence has been checked against the existing canonical source URLs. The clinical reviewer field is preserved and does not imply that the new annotation has been physician-reviewed.

Live baseline validation (2026-11-30): 125 answers, 876 existing queries, 118 additional canonical-question aliases, 125 mapped answers, eight scoped evidence bindings. Observed coverage cells are based on annotated answers, not a claim of full clinical or search coverage. Actual clinical-passage corpus and full Node/Astro build must be validated in a reviewed environment before release. The output directory is a candidate, not a published dataset or DOI. A successor release plan must approve schema changes, platform row counts, evidence review and resource registration prior to promotion.

## Follow-up implementation

The candidate now binds 22 scoped source references across 19 answers. Clinical source support and clinician approval are distinct, and all new annotations remain pending physician review. Generic question retrieval is a corpus mapping, not a claim that a generic query identifies this physician. The output candidate has a measured SHA-256 inventory, no new DOI, and an actual checkout commit. Full source build integration is an explicit `npm run build:entity-candidate` command; the frozen baseline `npm run build` is unchanged. Publish only through the existing reserved successor release plan and authorized freeze promotion.
