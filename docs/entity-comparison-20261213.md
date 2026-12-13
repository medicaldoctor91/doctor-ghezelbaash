# Entity benefit comparison and production gate · 13 December 2026

## Decision and scope

This is a preview correction, not production promotion. The operator requires the experiment to be stronger in every relevant technical dimension benefiting the Dr Saeed Ghezelbaash entity. An aggregate win, passing tests, additional schema statements, or an unmeasured expectation of better rankings cannot satisfy that requirement. Equal, improved, regressed and unmeasured dimensions remain separate. The production gate remains closed while the transfer-size and transport limitations below remain.

The comparison uses the actual deployed bytes and their Git provenance:

| Baseline | Identity |
| --- | --- |
| Production Git | `514411ea70f5c0530be53ae7deb0f8d281f05a3f` |
| Imported production payload | `12eeae102e7668550f5928b9a4dee3d35d6f224f` |
| Production deployment | `9d6b775e-136e-43d8-9602-669be0464d83` |
| Production manifest SHA-256 | `e17975cdbfa072339b0efd7feb968c8fff62a4fecefa276d0b3a62a9b702668c` |
| Experimental Git before correction | `4759540bd1df1327a4c98e1ce52e6694aa022c97` |
| Experimental deployment before correction | `9466a0b7-bdc4-42bf-bb0f-6058fcac614f` |
| Experimental manifest before correction | `9af8f8b35d21a9a102c70e4b386d5913220af1eef406a0976df8410b47ca10c5` |

At the first full live comparison, all 74 HTML files and 14 selected public machine files on each host matched the pinned respective artifact after transport decoding: 176 successful reads, 88 exact bindings per host. That is an artifact/source binding, not a claim that every Internet route or third-party citation was independently validated.

## Entity representation and retrieval

Production's full graph contains 26,982 RDF triples; the experimental full graph contains all of those plus two existing directory `sameAs` relations. There is no lost full-graph triple. These are source comparisons, not independent verification of every biographical claim. Named entity identifiers, physician/practice separation, clinical statements, scientific provenance, archived editions and licensing scope are preserved.

The compact active homepage representation omitted the definitions of eleven identifiers referenced by its retained entities: DOI, PMID and PMCID for two authored publications, and five clinic directory identifiers. The correction restores those exact eleven `PropertyValue` nodes from the existing full edition. It adds 53 supported triples to the active homepage graph, from 1,118 to 1,171, without adding a new claim to the full graph. The active profile, separately fetched guide metadata and their content-addressed references are kept consistent. A regression invariant compares the physician's identifiers, the reciprocally associated practice's identifiers, and identifiers of physician-authored papers with the full edition; it does not freeze a historical node count.

The corrected homepage is 1,916,354 bytes before transfer encoding, compared with production's 3,709,574 bytes. Production's active profile is near the beginning, but an additional inactive `application/json` full-graph block consumes much of the early document and the Reader script reference starts at byte 3,709,398. The corrected document, including all authored body text and the Reader reference, fits within a conservative 2,000,000-byte project budget with 50,000 bytes reserved for headers. That reserve is a project policy, not a separately asserted Google header limit. The official [Googlebot documentation](https://developers.google.com/search/docs/crawling-indexing/googlebot) currently describes a 2MB uncompressed-file limit for ordinary supported files. Moving the complete document into that window improves access eligibility; it does not prove a ranking gain.

The whole 74-page body text remains identical to production, both in source extraction and in CSS-rendered Chromium checks at desktop and mobile widths with disclosures opened. The comparison also retains matching language, direction, canonical, H1, hreflang and image attributes. Six titles and selected metadata/internal links already differ in the experiment; this is not a claim that every HTML attribute is unchanged. All 498 candidate internal fragment references resolve in the payload, compared with 475 production references.

Four semantic video entity paths returned 404 on production and JSON-LD with status 200 on the experiment. Their actual HTML watch pages were already available in both. The correction improves entity-IRI dereferencing, not four previously missing watch pages.

## Reader correction and evidence

See [Reader attribution and location boundaries](reader-boundaries-20261213.md) for exact executables, the independent comparison, the original expectation mismatches, and the [fresh Codex finding](https://github.com/medicaldoctor91/doctor-ghezelbaash/pull/521#discussion_r4903253770). The work corrects false practice attribution for prospective clinic establishment, workshops, media licensing and explicit foreign physician locations while preserving the distinction between a patient's origin and the physician's practice location. No clinical page or licensing grant is authored by a query rule.

The unchanged original 801-case expectations yield 438 raw passes on production, 752 on the initial experiment and 796 on the corrected Reader. Exact-fragment cases are a subset of that corpus, not an additional denominator. Development replays of independent boundary cases are reported as replays after disclosed failures, not unseen accuracy. One production-winning raw expected-route case now returns a source-supported, more specific authored migraine section; its original raw mismatch remains visible. Fixed fixtures are not evidence of universal Persian intent coverage, external search ranking or conversion.

## Transport and operational boundaries

The exact custom preview hostname is `encoding-lab-20261213.ghezelbaash.ir`. Its authoritative Accept-Encoding capture and Range cache-bypass rules are part of the tested system. A branch `pages.dev` hostname does not receive those zone rules, and copying `dist` to production does not automatically migrate them. [HTTP platform limitations](http-platform-limitations.md) documents the observed platform behavior and the scoped adapter.

The first literal-wire comparison exposed incorrect compressed-response `Content-Digest` values in 15 production checks. The experiment either returns a correct digest for a sealed representation or omits a digest when it cannot attest the transformed bytes. Explicit compressed encoding, byte ranges, conditional handling, safe read CORS and identity exclusion are covered by local and live tests. Six wildcard-only/exclude-br requests still returned 406 despite an available compressed representation. The current code deliberately requires an explicitly named coding on the captured path on the rationale that the downstream Pages path may decode a wildcard response after the application has chosen it. The recovered receipts do not include a positive-wildcard transfer establishing that rationale; existing tests enforce the policy and cannot prove platform necessity. A matched live canary was therefore executed on the same custom hostname. Explicit gzip controls passed on both CSV and Turtle, but both positive-wildcard requests arrived as identity despite `identity;q=0`; the CSV also retained an incorrect gzip digest. Before/after manifests pinned the canary. The validated Worker was restored and all five restoration checks passed. See [the exact canary and its limits](wildcard-wire-canary-20261213.md). This directly establishes the delivery problem for the tested paths, not impossibility across every Cloudflare configuration. Returning forbidden identity is not an acceptable workaround. This availability limitation remains until an actual public-wire solution is demonstrated.

A public default `Python-urllib` read was blocked on the custom preview while equivalent production reads were allowed. A narrowly scoped transform now applies the existing production read-compatibility pattern to GET/HEAD on the exact lab hostname, excluding `/cdn-cgi/`, preserving the original user agent in a separate header. Six unchanged default-urllib reads subsequently returned status 200 with exact expected bytes. No production rule or zone-wide security setting was changed. An early propagation check still failed; the later successful checks are separate receipts.

Preview `noindex, nofollow, noarchive` is intentional. It must remain on the experimental hostname. A production release would need an explicit hostname/configuration migration and public checks of production canonical/indexability/encoding/Range behavior. Successful preview checks alone cannot certify that different environment.

## Remaining performance tradeoff and feasible next work

Before these corrections, all HTML together transferred fewer bytes because of the homepage reduction. Nevertheless, 71 of 74 pages were individually larger than production under the same measured gzip negotiation; two were equal and only the homepage was smaller. Non-home pages increased from 1,566,433 to 1,638,775 observed compressed bytes (+4.62%). The added page-local metadata is not simply duplicated full nodes. Restoring supported homepage identifiers adds 282 bytes under deterministic gzip level 9, and the corrected lazy search engine also adds bytes relative to the initial experiment while remaining substantially below production's total first-query payload.

Four isolated compaction prototypes examined optional HTML syntax, relative JSON-LD identifiers with an explicit base, their combination and key ordering. None removed the 71 per-page gzip regressions. The best combined candidate saved about 0.63% across all HTML gzip bytes; optional-syntax removal introduced DOM differences and slightly increased aggregate Brotli size. These prototypes were not integrated. The next meaningful optimization would require a deliberate page-local graph projection or a proven delivery change, preserving all clinically and semantically relevant relationships and then checking rendered behavior and exact RDF equivalence. Deleting useful attribution to satisfy a byte threshold is not a demonstrated improvement.

A balanced controlled mobile comparison executed 54 native HTTP navigations: three pages, three versions and six repetitions per case, with 4× CPU slowdown, 1.6 Mbit/s download and 150 ms emulated latency. Homepage LCP medians were 1,746 ms production, 1,118 ms initial experiment and 1,032 ms corrected payload. Cold query-to-result-DOM medians improved against production on all three pages (corrected 686/682/702 ms versus 1,057/1,100/1,161 ms), but were about 35–46 ms slower than the initial experiment. Warm query-to-DOM medians were 13.55/7.35/6.80 ms versus production 8.65/4.70/4.40 ms. These small warm-query differences and overlapping timing ranges do not establish a material conversion loss; they also do not justify an all-dimensions improvement claim. CLS was equal in the measured scenarios. There were no scenario errors or source mutations. Raw measurements and final live results are retained in the accompanying release audit; these are controlled observations, not field INP, field LCP, or a Lighthouse score. Field Core Web Vitals, indexed-state changes, rankings, AI citations and conversion lift remain unmeasured. Ahrefs project APIs returned `Insufficient plan`; the public PageSpeed API returned a zero-quota error. These access results do not establish missing traffic, failed performance, or a ranking loss.

## Release review requirements

1. Keep `dist/` as the authored payload. Inspect sealing before writing derived hashes; do not run the retired generator.
2. Bind the tested local tree to the remote commit, the Pages deployment and the public manifest. Keep automatic production deployment disabled and this PR in draft.
3. Run source/schema/integrity tests and the relevant native-browser comparisons on the final integrated payload. Report the tests actually executed and retain failures and raw oracle mismatches.
4. Request Codex review against the final remote head, reproduce material findings, correct them, and recheck affected live behavior.
5. Verify all final public page bytes, the repaired active identifiers, Reader boundaries, transport cases and default-client reads. Re-read the production deployment identity and scoped rule state.
6. Do not promote to production while known regressions remain or the operator's all-dimensions requirement is unsupported. A later decision to accept a measured tradeoff would change that requirement and must come from the operator.
