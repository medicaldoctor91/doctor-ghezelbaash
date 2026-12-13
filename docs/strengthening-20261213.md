# Experimental distribution strengthening · 2026-12-13

This change repairs the experimentally observed Google homepage parsing failure, restores supported profile and Dataset coverage, reduces initially loaded Reader code, improves supported contact search, and makes conditional CORS and CSV/NDJSON compression work in an isolated Pages preview. It is based on `6706e9625fac4f26b667f42fe1fae74e36e4d71f`. It is not a production deployment or a claim that every metric improves.

## Reviewed payload

- Integrity manifest SHA256: `608fb606e300590eac4e55c2bacaf51322d1a75d1fcf82b212aee0866a1a8fc7`.
- Homepage SHA256: `05f63d2ab8816f57794b6836e5c1456f7584caa471199abdd8816f0310079fea`.
- Worker SHA256: `23d8f51a4c473e05fbda068370d2717d05489a88ae00796d76ebb04940159af8`.
- Reader SHA256: `7e6b6945c34bab59fc86d061862ca7a186b2eacfc2dceedff7bd74bdf8f486f8`.
- Lazy engine SHA256: `d9a6a3327c71fc7aa55be2b8f209726618648ab4208b2872d095db45ebf42007`.

These are bindings for this reviewed revision, not immutable development constraints. Future edits must refresh measurements and exercise the relevant acceptance checks.

## Homepage semantics

Google's parser rejected implicit context mappings and recursively expanded object references. Explicit IRI mappings, IRI-coerced backlinks and nested first declarations preserve all 873 previous JSON-LD triples. The enriched profile adds 231 scientifically supported triples, bringing the active graph to 1,104. Physician identifiers increase from 6 to 25, alternate names from 6 to 19, and sameAs links from 12 to 25. The separately identified office retains its own identity and ownership relationships.

The Dataset card now includes all 19 locally downloadable distributions supported by the scientific edition. Four external landing-page distributions do not have direct download URLs and were not invented as downloads. The independent scientific edition remains 26,984 triples. Graph, compact graph, Turtle, CSV, clinical passages, answers, provenance, fact map, evidence snapshot, DOI policy, release provenance and editorial answer map remain byte-identical to the previous experimental revision.

Controlled Google tests showed that the valid JSON-LD still failed when combined with the old homepage Microdata. Redundant Microdata was therefore removed only from the homepage, together with 60 metadata-only elements made invalid by attribute removal. Other page Microdata remains. All 115 unique previous homepage Microdata claims remain represented: 88 exact IRI matches, 21 unqualified literals and six matching lexical values with language/datatype qualification. This coverage check is not raw RDF isomorphism between the two syntaxes. Negative tests reject missing identity links, lost IRI coercion, false office attribution and missing contact claims.

The complete final HTML passed Google's Code test with 15 valid detected items and no invalid/unparsable items: one ProfilePage, one Dataset, two Article, seven Image Metadata, two Local Business and two Organization results. Noncritical warnings remain. These counts describe the tool's detections, not numbers of real organizations or a ranking score. The final deployed URL is checked separately and its receipt belongs with the release report.

Homepage size falls from 1,940,220 to 1,932,937 bytes. The diagnostic body allowance of 1,950,000 bytes leaves 17,063 bytes, up from 9,780. The 50,000-byte header reserve remains an assumption. More growth requires another fetch-window review.

## Reader behavior and delivery

Ranking/rendering is deferred to a same-origin script protected by SHA384 SRI and the existing CSP. Search data and the engine load concurrently when a sufficient query is entered. No eval, blob script or weakened CSP was added. Retry uses a fresh request URL while preserving the same integrity requirement; a late completion cannot reopen a cancelled search.

An independent failure review found that relying on the lazy engine to validate the search manifest also broke historical-fragment navigation when that engine failed. Manifest validation is now independent: normal topic and fragment navigation continues even if search engine delivery fails. Search itself reports the failure and supports retry.

The homepage structural change was rebased through native DOM Range checks: 94 ranges across 71 scoped pages preserve their approved fragments. No numerical boundary changed; source signatures and deferred representations did. Metadata, guide HTML, search data, asset names, inbound references, SRI and the sealed manifest were updated together. The standard validator now checks the pinned engine relationship read-only.

### Search evidence

The existing matrix has 801 unique queries: 463 Reader queries and 338 practice queries. The 171 section-scored queries are a subset of the 463 and must not be added to that denominator. Desktop and mobile repeat the same queries. Exact final runtime results agree across both widths.

| Criterion | Production | Previous experimental | Strengthened |
| --- | ---: | ---: | ---: |
| Expected Reader first page | 328/463 | 458/463 | 458/463 |
| Expected Reader first section | 53/171 | 170/171 | 170/171 |
| Expected practice first destination | 45/268 | 222/268 | 223/268 |
| Forbidden practice first destination | 5/70 | 0/70 | 0/70 |

There are no new oracle losses relative to the previous experimental version. The previously documented migraine case remains a raw oracle loss relative to production; the alternative result is clinically relevant, and the raw score is retained. The first independent holdout became a development set after its failures informed changes. A second frozen set, evaluated after rule freeze, yields 1/12, 6/12 and 10/12 positive hits respectively, with 1/8, 0/8 and 0/8 forbidden hits. Two conversational contact phrasings still return no result. These authored fixtures are not a representative sample of real patient searches and do not establish conversion gains.

### Measured cost and timing

Deterministic gzip9 initial Reader bytes: production 22,331; previous experimental 34,552; strengthened 22,705. The revised initial transfer is 34.29% smaller than the previous experimental Reader and 374 bytes (1.67%) larger than production. Initial Reader plus engine plus search data totals 112,372 bytes, versus 110,490 and 119,487 respectively: +1.70% against the previous experimental total, -5.95% against production.

Controlled Chromium measurements use a 390×844 viewport, 4× CPU slowdown, 1.6 Mbit/s download, 150 ms latency, identical local gzip9 servers and fresh contexts in balanced order. Six repetitions per version and route produced 54 successful page navigations; 18 separate contexts measured search. These are laboratory observations, excluding the CDN, Worker CPU and field traffic.

| Median measurement, milliseconds | Production | Previous experimental | Strengthened |
| --- | ---: | ---: | ---: |
| Homepage LCP | 1,674 | 932 | 924 |
| Botox LCP | 814 | 786 | 786 |
| Contact LCP | 528 | 522 | 516 |
| Homepage load event | 4,439 | 3,083 | 2,951 |
| First search: input to visible result DOM | 1,016 | 759 | 870 |
| Repeat search: input to visible result DOM | 7.6 | 11.6 | 10.7 |

Small timing differences overlap observed run variation. The approximately 111 ms first-query cost relative to the prior experimental version is an explicit consequence of deferred delivery. It is not hidden by reporting only page-load gains. No search engine/data transfer occurs before a sufficient query.

## Worker changes and limits

CSV and NDJSON use native workerd gzip/Brotli for eligible full responses. The verified internal cache stores identity bytes. Coded responses use separate weak variant ETags; ranges retain identity, correct strong validators and digest semantics. A 304 does not relabel an already cached body with a different coding. Null/missing original encoding never causes forced compression based only on the rewritten Accept-Encoding header.

Bounded CORS preflight is available only for registered resources already published with wildcard read access. GET/HEAD and the listed conditional/range headers are allowed; credentials, Authorization and write methods are not granted. Preflight does not fetch or hash a large body.

Real preview comparisons establish compression and conditional browser access. Brotli transfer was 7.82% smaller for CSV and 21.36% smaller for clinical JSONL than production. Gzip was 0.62% and 2.82% larger. JSONL payloads were identical; CSV differs by 497 bytes inherited from the earlier experimental revision. Billed CPU was not measured.

The inherited H-01 limitation remains: actual Pages ingress can collapse distinct Accept-Encoding inputs into indistinguishable Worker-visible values, including q exclusions. Independent probes confirmed this. Thus a parser-only change cannot recover the missing distinction. Actual `*;q=0` and forbidden-identity range cases still fail their ideal negotiation semantics. No speculative rejection rule was added that would break ordinary ambiguous requests.

Default Python User-Agent requests can receive Pages error 1010 on both old and new previews while descriptive application UAs succeed. Production behaved differently in the comparison. No account-wide security policy was changed.

## Executed validation

- `tools/validate.py --compare-visible ../before/dist --expected-manifest-sha256 ...`: 126 Python tests, 26 Worker tests, 17 Reader tests, 1,512 Range combinations and 50,400 conditional combinations passed; no payload bytes changed.
- Official Nu validator: all 74 HTML files, zero messages.
- Browser smoke: critical navigation, search, contact, profile and history flows passed; rendered static text matched the prior experimental version on all 74 pages at two widths.
- Reader delivery: Chromium, Firefox and WebKit normal flows, plus Chromium network failure, SRI tampering, cancellation and timeout/retry; 10 cases passed.
- Reader mutation: 34 cases passed. Focused/expanded/return navigation passed on 71 routes; stale source-signature transitions were rejected while preserving the primary page.
- Native workerd: 310 wire checks over two compatibility dates and six identity-cache checks passed. The isolated live Worker preview had 83 successful target checks and eight separately reported inherited-negotiation observations, plus real cross-origin browser tests.
- Exact final 801-query comparison at two widths completed. Runtime review independently verified adversarial delayed, failed and reordered requests.

The Chromium workflow now runs metadata mutation checks on this branch and lazy delivery/SRI/retry checks. Browser binaries can be supplied with `--chromium`; otherwise the new command-line tools use Playwright's installed Chromium. Hosted CI and final preview receipts are reported separately from local execution.

## Reproduce the affected checks

Follow the Python, Node and Playwright setup in the repository README. From this checkout:

```sh
python tools/validate.py --compare-visible ../before/dist
python tools/check_home_fetch.py dist --headers 50000
python tests/browser_smoke.py dist --compare ../before/dist
python tests/reader_mutation.py dist
python tests/reader_delivery.py dist --engines chromium --output /tmp/reader-delivery.json
python tests/measure_reader_latency.py --dist production=/absolute/production/dist --dist previous_experimental=/absolute/before/dist --dist strengthened=/absolute/current/dist --output /tmp/search-performance.json
```

Run multi-engine delivery after installing Firefox/WebKit and their runtime libraries. Native workerd tests additionally require Miniflare; set `MINIFLARE_MODULE` to its installed entry point and run `node tests/worker_wire.mjs dist /tmp/worker-wire.json`. This does not substitute for testing the deployed ingress.

Review final deployment receipts and production identity before any later release decision. Production publication, custom-domain changes and merge are separate actions. Ranking, traffic, bookings and revenue have not been measured by this change.
