# Remaining Reader fixes, 13 December 2026

This change starts from experimental commit `fd1189a6b46cea08c06a14a125f7b2df4bf8bd86`. It changes search intent recognition and the corresponding executable bindings in `dist/`. Every destination is an existing authored search record. Clinical copy, search records, identity data, the Worker and HTTP policy are unchanged.

## What changed and why

The remaining misses clustered around the requested object of a question. A procedure name could displace a question about the physician's publications, education, registration, personal responsibility, or how to contact the practice. Conversational descriptions of clinical subjects also failed to reach existing explanations. The deferred engine now recognizes those bounded requests before the generic procedure/provider shortcut, while retaining name, institution, city and subject guards.

The additions cover physician document requests, ownership and responsibility, first-visit preparation, follow-up after returning home, historical patient origins, official social contact, and descriptive clinical language. Examples include eyelid descent after Botox, preserved natural facial movement, sweating, the distance between the upper lip and nose, hand rejuvenation, and the distinction between submental fat and loose skin. The PDO/PCL comparison uses the existing material-properties section; the established PDO/PLLA/PCL three-way query retains its more focused FAQ. These are retrieval changes, not new diagnoses, services, publication-topic claims or medical recommendations.

### P07: access versus a clinical revision decision

The old test expected the revision-decision section for:

> مشاوره اولیه آنلاین درباره هزینه اصلاح فیلر از کجا بگیرم

The question asks where to obtain initial online screening. The existing [contact page](../dist/saeed-ghezelbash-clinic-contact-and-location.html) supports that access and separately explains that a final treatment or revision decision is not made from photographs. The test now expects this exact contact route. The prior strict failure remains in the historical evidence; it was not retroactively relabeled.

This is a narrow priority change. Explicit clinical warning routes still run first. A general post-treatment symptom guard prevents access wording from promoting initial screening when the query describes pain, fever, color change, swelling or other listed symptom contexts. The established clinical dispatch or lexical fallback remains responsible for those queries. Revision decisions without explicit initial-access intent retain their existing section. Related controls cover visual symptoms, revision education, unrelated consultation subjects, other physicians and foreign offices. See [the shipped Reader tests](../tests/reader.test.mjs).

## Original metrics and exact source adjudications

The original 801-query matrix and its expectations were retained. Counts below are first-result criteria; the 171 fragment cases are a subset of the Reader cases, not additional observations.

| Check | Baseline raw | Final raw | Final with exact source adjudications |
| --- | ---: | ---: | ---: |
| Reader queries | 458/463 | 461/463 | 463/463 |
| Positive practice queries | 224/268 | 265/268 | 268/268 |
| Forbidden practice-promotion controls | 70/70 | 70/70 | 70/70 |
| Total original matrix | 752/801 | 796/801 | 801/801 |
| Exact-fragment subset | 170/171 | 170/171 | 171/171 |

There are no original passing-case losses in these final page or fragment checks. Four of the original 49 misses already had valid, more specific authored destinations. They are not claimed as newly fixed defects. The fifth raw mismatch below required a real retrieval repair: the license query previously returned no result, and now opens the existing exact disclosure. The original standalone-path expectation remains visible in the raw score.

These alternatives are accepted only for the recorded query and exact destination, not for every result on the same page:

| Recorded query | Exact source-supported destination |
| --- | --- |
| لیفت صورت با نخ برای چه کسی خوبه | `/thread-lift-contraindications#ideal-thread-lift-candidate` |
| بوتاکس ایرانی در مقایسه با محصول خارجی چه فرقی داره | `/aesthetic-treatment-selection#iranian-vs-imported-botox-clinical-selection` |
| دنبال اطلاعات بوتاکس برای درمان میگرن مزمن هستم | `/botox-contraindications-and-precautions#migraine-botox-candidacy` |
| از شهر دیگه برای گرفتن نظر دوم میام. چه اطلاعاتی از تزریق‌های قبلیم قبل سفر لازم دارید؟ | `/aesthetic-treatment-failure-from-diagnostic-error#revision-intake-information` |
| برای بازنشر عکسای کلینیک اجازه لازم دارم؟ | `/dr-saeed-ghezelbash-aesthetic-clinic-kermanshah#media-license-title` |

### Licensing scope and navigation

The [existing disclosure](../dist/dr-saeed-ghezelbash-aesthetic-clinic-kermanshah.html#media-license-title) identifies clinic interior/reception images, site icons and four video posters, with CC BY 4.0 and the required attribution. It does not grant a blanket license to complete videos. The shortcut therefore requires an image, poster or icon subject; a video poster remains eligible, while a film/video-only request does not receive this image-license intent.

The native browser check follows the actual search result at both widths, verifies that `details#media-license` is open, checks the visible license link and attribution, and returns home through browser history without a document reload. An exact anchor is required: reaching the clinic page alone does not establish a successful licensing result.

## Independent checks and development history

A separate reviewer froze 52 contrastive queries before seeing the first candidate, with fixture SHA-256 `3cb0ee27842412001a54bff1d68270178107ac0528c615fac85719426f66ca5e`. Baseline passed 28/52. The first independent candidate passed **37/52** and introduced a real false promotion from generic university-choice advice to the physician biography. That receipt is preserved. After disclosure, a development replay reached 50/52 but exposed a regression for an explicit physician study-history noun phrase. The final disclosed replay is **51/52 strict**, with the one remaining raw mismatch being the exact licensed-image disclosure versus `/media-license`. The separately source-adjudicated result is 52/52.

A further 15-case set was frozen before its first candidate run. Its baseline was 13/15, first candidate run 14/15, and final disclosed replay 15/15. Ten cases test forbidden practice promotion, not universal semantic correctness. Some unrelated general questions can still receive a weak clinical lexical fallback, as they did at baseline; these tests do not certify useful answers to every off-topic query.

Focused review then confirmed two additional candidate-v4 regressions outside those fixtures: full-video requests incorrectly received the image-license route, and three post-treatment symptom queries were promoted to initial online contact. Candidate-v5 fixes both boundaries. The original observations and the paired photo/poster, nonacute-access and acute-symptom controls remain preserved; the final disclosed scope controls pass 10/10. These replays are not represented as fresh unseen accuracy estimates.

The final candidate also passes the unchanged original 30-case check and the original 43 browser queries at each width. No original fixture was expanded into a page-wide exception to obtain those results.

## Final local verification and preservation

The final executable is `guide-search-engine.b94a741ebf66.js`, SHA-256 `b94a741ebf66fd4539b9aa154931be5fe967b2f425e3a9a6bf7bef46ef37e016`. Its Reader binding is `reader.8195df82e541.js`, SHA-256 `8195df82e541ba87c60d95f54eb55030bacde23c5fc7519d8c481ba0614fa290`. The integrity-manifest SHA-256 is `f14408fd05df8e858cdfcc02bf50f1dc8dd837aeea890820648aa8f2d8f2180d`.

Executed against those bytes:

- `node --test tests/reader.test.mjs`: 27/27 test groups pass.
- `tools/validate.py --compare-visible BASELINE/dist`: pass, no payload mutation and no changed static text.
- `tests/browser_smoke.py dist --compare BASELINE/dist --chromium /tmp/chromium`: desktop/mobile critical flows and rendered text of all 74 shared HTML routes pass with disclosures open.
- Native Chromium on actual local Worker-preview HTTP: 32/32 targeted queries at each of 390 and 1366 pixels, exact returned executable bytes, CSP and SRI enabled, no response interception, successful disclosure navigation, no JavaScript exceptions or failed requests.
- `tools/check_home_fetch.py dist --headers 50000`: pass. The 1,914,091-byte homepage leaves 35,909 bytes in the simulated 2,000,000-byte fetch after the header reservation.
- Engine/runtime fingerprints, SRI and manifest measurements are coherent. The seal was inspected before refreshing its stale manifest measurements.

Byte comparison confirms that 72 HTML files change only the Reader URL/SRI. All 74 HTML files are otherwise byte-identical after those bindings are normalized. The Reader program itself is identical except for the deferred engine binding. All three guide JSON files and the twelve checked scientific/release artifacts are byte-identical. The complete directory comparison permits no other changed payload, including `_worker.js`, `_headers` and `_routes.json`.

### Size cost

Measurements use gzip level 9 with deterministic mtime and Brotli 1.2.1, quality 11, text mode. They are local compression measurements, not live transfer or latency measurements.

| Asset | Baseline raw → final raw | Baseline gzip → final gzip | Baseline Brotli → final Brotli |
| --- | ---: | ---: | ---: |
| Deferred search engine | 51,009 → 61,551 | 16,253 → 18,828 | 14,021 → 16,196 |
| Initial Reader | 79,817 → 79,817 | 21,572 → 21,578 | 18,775 → 18,811 |

The engine adds 2,575 gzip bytes or 2,175 Brotli bytes when search is requested. The existing one-character input gate still prevents the search data and engine transfer. This change makes no new latency-improvement claim.

## HTTP and publication boundary

This Reader patch does not repair the `pages.dev` ingress distinctions already documented in [HTTP platform observations](http-platform-limitations.md). In those captured requests, relevant original `Accept-Encoding` values were lost before the Worker received them, so its parser could not reconstruct the distinction. The existing exact-host capture adapter is unchanged; caller-supplied headers are not substituted as trusted input.

These results certify the stated local source, search, rendering and native-HTTP checks. They do not certify a new public deployment, Cloudflare configuration, public TLS, or a Codex review. Those require separately recorded execution against the published commit and exact delivered manifest.

Companion evidence retains all historical and final candidate receipts under the Reader, independent-oracle and root-control sections of the dated verification archive, including the original raw scores, the source adjudication, the first independent 52-case run, the v4 scope regressions and their v5 replays.
