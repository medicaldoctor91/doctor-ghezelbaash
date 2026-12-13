# Remaining experimental-distribution fixes — 13 December 2026

This historical local review starts from experimental commit `567f2eea65e70939239832d23acbe5931c49e245` and describes recovered integrated commit `8fe7d7c`. It edits the published `dist/` directly. Its payload is bound to manifest SHA-256 `fc8afef92dde1b78b882a0acd7ad9e9159e8355bbf36a5201deb2a3a21b403e2`; this identifies the recovered review, not the subsequent release. The [continuation review](continuation-20261213.md) records additional corrections, current bindings and fresh measurements. Production publication remains a separate action.

## Reader: smaller transfer with preserved information

Schema 2 factors repeated routes, anchors and parent labels into dictionaries. Independent Python decoding and the delivered JavaScript recover every field of all 1,109 records and 1,349 anchors from the preceding search file. Identity mappings and source signature are unchanged. Fragment navigation validates its own routing data without requiring the optional ranking engine. Invalid dictionaries, out-of-range references, traversal, duplicate identities and malformed languages are rejected.

The initial Reader also has shorter source comments. A non-comment-code equality control isolates that saving; it is a transfer-size change, not an algorithmic speed claim.

| gzip level 9, bytes | Production snapshot | Earlier experiment `6706` | Previous experiment `567` | Revised |
| --- | ---: | ---: | ---: | ---: |
| Initial Reader | 22,331 | 34,552 | 22,705 | 21,574 |
| Optional engine | — | — | 13,724 | 15,594 |
| Search data | 97,156 | 75,938 | 75,943 | 42,843 |
| Total through first search | 119,487 | 110,490 | 112,372 | 80,011 |

Conversational contact and initial remote-screening queries now distinguish a patient's origin or residence from a claimed practice location. Travel destinations, the existing Vista landmark, title clauses and relevant consultation context are handled explicitly. Requests about unrelated specialties/institutions or a foreign office do not receive a generic practice boost through the fallback score. A regression introduced during development, interpreting “take a photo before the visit” as “book a visit,” was caught by the full corpus and corrected by binding booking verbs to appointment nouns and preserving specific preparation/follow-up priority.

The existing 801-query matrix ran against the revised bytes at both viewports. There were no new oracle losses against either experimental baseline: Reader 458/463, section 170/171 (a subset of Reader), practice-positive 224/268, and forbidden practice promotions 0/70. These scores are coverage measurements, not a claim that every language formulation succeeds. Baseline results were reused only after their source-byte and manifest bindings matched the intended revisions.

H1–H4 development replays pass all 60 positive and 40 negative test entries. Their first-pass results remain separate evidence. H3 and H4 each initially found five positive misses and also unwanted promotions; once those cases informed the rules, their replays ceased to be an independent final holdout. They must not be presented as unseen-query accuracy.

One inherited production-to-experiment oracle loss remains recorded for the chronic-migraine query. The fixture accepts two general pages but omits the specific `migraine-botox-candidacy` section reached by the experiment. Independent comparison found the landing section directly relevant and its published paragraphs unchanged in both versions. Neither the fixture nor clinical claims were modified to erase the raw score.

## Controlled Reader timing

Eight repetitions per revision used fresh Chromium contexts, real local HTTP gzip, release CSP/SRI, 4× CPU slowdown, 1.6 Mbps download and 150 ms latency. A balanced crossover schedule avoids consistently giving one revision the first position. No search/engine request occurred before the query. All 32 runs completed without page errors.

| Median input event to visible result DOM, ms | Production | `6706` | `567` | Revised |
| --- | ---: | ---: | ---: | ---: |
| First query | 1,016.90 | 758.25 | 822.95 | 617.65 |
| Repeat query | 7.90 | 10.20 | 10.15 | 11.40 |

The first query is 39.26% faster than production and 24.95% faster than the immediate experimental baseline in this lab. The repeat query costs an additional 3.50 ms versus production and 1.25 ms versus `567`. This observed tradeoff is retained. These are DOM-observation timings for two defined queries, not paint, INP, field Core Web Vitals or universal latency guarantees.

A separate balanced six-run page comparison used the same network/CPU conditions. All 54 navigations completed without JavaScript errors or viewport overflow. Median observed LCP values were:

| Route | Production, ms | `567`, ms | Revised, ms |
| --- | ---: | ---: | ---: |
| Home | 1,674 | 940 | 956 |
| Botox | 726 | 740 | 752 |
| Practice contact | 528 | 520 | 516 |

Home LCP is substantially lower than production, while the small differences against `567` overlap the observed run ranges. The Botox median is higher than production and is retained in the report. CLS is unchanged across revisions (approximately 0.014 on home and zero on the two focused routes). No universal page-speed win is claimed.

## Profile delivery and homepage

Creator references retain typed entity objects instead of being interpreted as URI-shaped names. The active homepage graph preserves all 1,104 preceding RDF statements, removes none and adds 14 supported image/logo/url statements derived from existing assets. Named image entities, reciprocal physician/practice ownership, multilingual names and the 19 supported direct downloads remain available. Twelve scientific/evidence files remain byte-identical to `567`.

Conservative HTML serialization reduces the homepage from 1,932,937 to 1,914,091 bytes despite the profile enrichment. Chromium and Firefox native DOM comparisons verified unchanged non-profile nodes, exact text and comments, namespaces, attribute values/order, child order and all 94 Reader ranges across 71 scopes. The guide source signature remains `22f547b8e334040155791dc33352c319677a39bcba9273d2ac3f0d94e6b6e073`; no content-range rebase is needed. The guide's profile document equals the final inline profile.

The diagnostic 2,000,000-byte fetch allowance with 50,000 bytes reserved for headers leaves a body margin of 35,909 bytes, up from 17,063. The allowance is a declared diagnostic assumption, not proof of every crawler's fetch policy. Nu 26.12.12 reports zero messages for the final pinned homepage.

Google's full-HTML Code test detected 15 valid items. The Dataset and all seven Image Metadata items had no optional warnings, and each LocalBusiness retained only the missing optional priceRange warning. Optional article/image/coauthor/date and duplicate multilingual organization-name warnings were not hidden by inventing facts, timestamps or prices. At the recovered handoff, the final integrated deployed-URL test was prepared but had not run. Its execution and exact source binding belong to the final release receipt; Code parsing alone does not establish a successful URL fetch. Preview noindex is intentional and neither test establishes production indexing, rankings or a knowledge panel.

## Encoded public data and conditional requests

Three existing CSV/NDJSON resources have six reproducible gzip/Brotli derivatives, adding 4,441,183 bytes to the deployment artifact. Source bytes are unchanged. Both the seal and runtime bind compressed bytes to their source SHA, compressed SHA and length. A cold derivative is verified before use. The Worker selects an available representation before evaluating validators, emits the digest of the actual encoded message, and keeps encoded cache objects separate from source objects. Missing or corrupt derivatives fall back to a verified source with native encoding and distinct validators; precomputed length/digest are not attached to a different body.

Range requests use identity bytes; an encoded weak validator cannot authorize an identity slice. GET, HEAD, 304 and 412 behavior and both compatibility dates were exercised in real workerd. Read-only cross-origin checks use the site's real CSP/CORS policies. An inherited enrichment-route gap discovered on the intermediate preview was repaired: its exact-path header exposure now includes the same byte validators as the other compiled public data resources. Credentials, Authorization and write permissions are not granted.

Fresh production-to-intermediate-preview measurements gave the following raw encoded lengths:

| Resource | Encoding | Production bytes | Revised bytes | Change |
| --- | --- | ---: | ---: | ---: |
| CSV | gzip | 1,410,359 | 1,406,627 | −0.265% |
| CSV | Brotli | 1,508,482 | 1,128,778 | −25.171% |
| Clinical JSONL | gzip | 1,113,421 | 1,109,576 | −0.345% |
| Clinical JSONL | Brotli | 1,219,356 | 764,689 | −37.287% |

The clinical source is identical across production and experiment. The CSV source has an inherited 497-byte difference, so the live table alone is not a controlled compression experiment. Separate same-source workerd comparisons confirm compression savings. Production's four observed encoded Content-Digest values matched decoded identity bytes, whereas the revised values matched actual compressed message bytes. See [encoded delivery](encoded-delivery.md) for the distinction. Billed Cloudflare CPU has not been measured.

## Verification and remaining boundaries

The final integrated read-only gate passes: 142 Python tests, 30 Worker tests, 22 Reader tests, 1,512 Range combinations, 50,400 conditional-request combinations, semantic/SHACL checks over a 36,050-triple union, all 74 HTML routes and local reference/SRI/fingerprint/Worker-policy checks. Browser smoke tests pass at desktop and mobile widths; expanded visible text for all 74 pages matches `567`. The payload was unchanged throughout validation.

The dependency checker initially still expected schema-1 record objects. Its narrow adapter now decodes schema 2 before checking every record and anchor target. Positive controls and missing-target, bad-index and unsupported-schema controls establish that the updated checker still rejects invalid data. The original failing log is retained; no product rule was weakened to conceal a regression.

Native runtime evidence additionally includes 358 wire checks on two compatibility dates, 18 cache checks and 48 fault/fallback requests with two corrupt-cache repair controls. The intermediate live preview recorded 62/64 ordinary checks before the enrichment exposure fix, six separately reported H01 failures and four fresh production samples. The two exposure failures remain historical evidence. The final integrated preview had not been deployed at the recovered handoff, so its exact binding and corrected enrichment checks must be established in the final release receipt.

H01 remains unresolved: Cloudflare ingress maps some distinguishable original Accept-Encoding inputs to the same application-visible state. Isolated Pages, a direct Worker and an upgraded direct Worker reproduced the ambiguity; an independent hosted client confirmed it. Rejecting every missing original-encoding value would reject valid ordinary requests. Changing the parser, Vary or compatibility date cannot recover information absent from the observed request. A trusted, hostname-scoped capture before normalization is a prepared but unverified architecture experiment requiring zone/hostname configuration outside this code-branch change.

Default Python-urllib preview blocking and the ambient-light-sensor compatibility warning are also described, with the observed platform policy and current standards status, in [HTTP platform limitations](http-platform-limitations.md). Production protections were not changed to suppress diagnostics. The result is a materially improved experimental candidate with explicit coverage and tradeoffs, not proof of absence of all defects or superiority on every conceivable metric.
