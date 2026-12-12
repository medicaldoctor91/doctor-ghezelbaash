# Reader and delivery review · 2026-12-12

The comparison starts at [702e838](https://github.com/medicaldoctor91/doctor-ghezelbaash/commit/702e838c11e0710b0f2eeebc60d16d471cc4b018). The first candidate [2cc80bd](https://github.com/medicaldoctor91/doctor-ghezelbaash/commit/2cc80bd52a0b4d7ddb51eadffa8ec3c2f4ba97fd) preceded the final registration, video and service fixes. The final distribution for this review has manifest SHA-256 `dff47108b0f0c92d2b71d627fa9680b08ccc3f9ab7643834e336c95edeaefce1`.

## Search quality

The Reader uses existing headings. An explicit search for a brand, clinician, geographic area, complication, video or registration number can select a more specific existing destination. Other searches retain the lexical scoring threshold. All 1,109 search titles, parent paths, aliases and destinations are unchanged. Only the unused summary field was removed. Results can move, appear or drop out of the first 16. The displayed article copy is unchanged.

Use two local distributions with the dependencies in the README. The optional experiments below exercise the actual search box, with the current test cases applied to both versions.

```sh
python tests/measure_reader.py ../before/dist dist --misses
python tests/measure_reader.py ../before/dist dist --mobile
```

| Query set | Criterion at rank one | Before | First candidate | Final |
| --- | --- | ---: | ---: | ---: |
| Existing page labels | Page ignoring fragment | 232/292 | 288/292 | 288/292 |
| Development | Accepted path and fragment | 19/70 | 70/70 | 70/70 |
| Follow-up | Accepted path and fragment | 10/36 | 33/36 | 35/36 |
| Extended | Accepted path and fragment | 12/35 | 35/35 | 35/35 |
| Acceptance | Accepted path and fragment | 12/30 | 24/30 | 30/30 |

Chromium 158 produced the same counts at 390 and 1,366 CSS pixels. No previous rank-one hit was lost under the stated criteria. The last 30 queries were held apart from development until the first candidate. The final six fixes used those failures, so only 24/30 is an independent result on this set. These are authored diagnostic queries. They do not measure real traffic, medical quality, external ranking or citation frequency.

Four of the original queries still miss their labelled page. The lip versus jaw filler comparison has no match. The others surface a natural-result principle, thread candidacy or a brow-lift comparison. One follow-up query about Iranian versus imported Botox leads to a relevant alternative section outside the accepted list. We kept the original labels.

## Performance and visible text

With the indexing change and data reduction alone, the order, labels and URLs of all 4,648 rows across 304 queries matched the baseline. The index now shares repeated fields within each build and tokenizes normalized strings directly. At gzip level 9 the deferred search file fell from 97,158 to 75,938 bytes. The initial Reader script grew from 24,896 to 29,432 compressed bytes. The two together take 16,684 fewer compressed bytes when search is used. Visitors who skip search incur the larger script.

For «پزشک بوتاکس» the median input-to-first-result DOM time fell from 436.85 to 243.45 ms. Eight fresh contexts per version used local files, Chromium 158, 390 × 844, device scale 3, 4× CPU slowdown, and alternating balanced order. A MutationObserver measured the first visible list update. All 16 result links and labels matched in each run. These timings depend on this machine and measure neither paint time nor field Core Web Vitals.

All 74 HTML files matched after substituting just the three hashed asset names and the Reader SRI. The browser comparison checks both widths with disclosures open. The homepage remains 1,940,220 bytes with 9,780 bytes left under the local two-million-byte diagnostic after a 50,000-byte header allowance. The full RDF edition retains 26,984 triples. The profile retains 873. All 72 sitemap pages passed physician and office checks.

## Evidence and resource discovery

The new editorial answer map binds 25 page-local excerpts to exact passages, source URLs and text hashes. Their annotation status remains pending. They are separate from the 125 attested records. No review or DOI scope was extended. The existing 31 scoped evidence bindings cover 22 records. The remaining 103 received no speculative links. The updated linkset and retrieval guide identify the compact graph, integrity manifest and separate editorial map. The DOI policy points to its catalog description.

## HTTP verification and remaining release work

The Worker verifies the stored asset and pins identity transfers and byte ranges against transformation. It hashes only the returned range. For full responses eligible for downstream compression, it omits the identity Content-Digest and uses a separate weak ETag. The omission sacrifices per-message digest coverage for those responses. Use the reviewed manifest digest above to authenticate the manifest before comparing decoded file hashes for this revision.

The local two-origin run covered the two JSON-LD graphs, CSV, answers, passages, provenance and manifest. Each was served as identity, gzip, Brotli, Zstandard and a byte range in both revisions. A local HTTP server applied compression after the Worker. All 21 compressed baseline messages carried mismatching digests. The candidate sent none on those messages. Every decoded resource and the 14 candidate identity or range digests matched. Cross-origin Chromium could read identity ETag and Content-Digest for all six data files, up from two.

Pages automatic preview deployments were disabled at review time. Test the exact artifact on a separate authorized noindex preview before release. Check raw bytes before decoding, decoded manifest matches, compression negotiation, CORS, warm and cold caches, conditionals, range responses and redirects. A local simulation cannot verify downstream Cloudflare behavior.

## Follow-up review of Persian practice searches and byte ranges

Baseline [700eb41](https://github.com/medicaldoctor91/doctor-ghezelbaash/commit/700eb4104ec6cb37f5ee61581557bb9fc26c8d00). The reviewed follow-up manifest has SHA-256 `17e519941df438ab8037e2dc89ccd7ef7c41658965ef7619123546face67edf8`. The previous measurements above describe the earlier comparison.

### Why these changes

* A query naming a different doctor could still reach this practice by matching half its words. The Reader now checks names and local context before accepting a partial match. It recognizes spacing in قزل‌باش and uses the site's registered identifiers for reverse lookups. Explicit clinical warning queries retain priority over practice routing.
* The Reader can route Persian requests for appointments, contact details, opening hours, practice ownership, research and visit preparation to existing headings. A reception desk alone is insufficient evidence of a practice. Unknown names and unusual phrasing can still lead to missed results. Search results can appear, disappear or move. Titles, article copy, the search data file, profile and full graph stayed unchanged.
* With a compressible request, the old Worker could evaluate If-None-Match against a negotiated ETag, then switch to an excluded identity ETag when answering a Range request. The Worker checks the identity validator before requesting a cached slice and before slicing locally. If a range would violate the exclusion and the full variant passes the preconditions, it sends that full variant. This can cost additional bytes. It checks cached ETag, encoding, length and range metadata before reuse. Full cache hits still rely on previously verified bytes.

### Reproduce locally

Use a separate checkout of 700eb41 at ../before, the README dependencies, Node 24 and Chromium. The two measurement scripts accept an optional --chromium path.

```sh
python tools/validate.py --compare-visible ../before/dist
python tools/check_home_fetch.py dist --headers 50000
python tests/browser_smoke.py dist --compare ../before/dist
python tests/reader_mutation.py dist
python tests/measure_reader.py ../before/dist dist --misses
python tests/measure_reader.py ../before/dist dist --mobile --misses
python tests/measure_practice.py ../before/dist dist
node tests/conditional_matrix.mjs ../before/dist dist
```

### Reader measurements

Chromium 158 on local files. The practice test compares the pathname of the first visible result and checks that the entire lists agree at 390 and 1,366 CSS pixels. The original section checks also require the correct fragment. All questions are synthetic. The table separates development examples from the last evaluation. The negative rows count forbidden first destinations, where fewer is better.

| Set | Questions | Baseline | Follow-up |
| --- | ---: | ---: | ---: |
| Existing pages | 292 | 288 | 288 |
| Existing sections | 171 | 170 | 170 |
| Development rounds 1–3 | 139 | 47 | 122 |
| Round 4 | 41 | 3 | 41 |
| Round 4 topical controls | 7 | 7 | 7 |
| Round 5 | 36 | 0 | 29 |
| Earlier negative controls | 50 | 3 | 0 |
| Last evaluation | 45 | 3 | 23 |
| Last negative controls | 20 | 1 | 0 |

Earlier sets informed development. The first attempts on rounds 4 and 5 scored 16/41 and 5/36 respectively. Of the last 48 positive prompts, three normalized duplicates were removed before testing. The remaining 45 yielded 20 gains, zero lost correct results, 19 empty lists and three other first destinations. On first use of the 20 last negative controls, the candidate corrected one wrong-doctor match but introduced one wrong match for university reception. Removing the standalone reception cue fixed that case. No positive result changed. The last negative score therefore includes a targeted repair. Keep new independent evaluations separate from these now-known tests.

The original 463 queries kept their full result lists at both widths. Across all 74 HTML files the only edits are the Reader URL and SHA-384 integrity value, including the preload. The initial Reader grew from 29,432 to 34,552 bytes at gzip level 9. The added 5,120 bytes also affect visitors who never open search. These measurements do not establish patient behavior, external ranking, search referrals or field performance.

### Delivery measurements

The additional matrix uses a synthetic 36-byte resource. For each version it exercises 50,400 combinations of cache, method, coding, range and validators. The baseline returned 144 excluded partial responses and 72 excluded unsatisfiable-range responses. The follow-up returned zero such responses with no other matrix failures.

A separate local workerd run on seven actual files produced 35 conflicts in 126 targeted requests before and zero after, per compatibility date (2026-08-09 and 2026-08-31). With the source files removed after filling the cache, 300 requests covering 96 cacheable resources passed per date. Four deliberately inconsistent cache entries per date were rejected and refetched. The integrity manifest obtains its identity at runtime and bypasses this cache.

The local tests cannot verify CDN negotiation or compression after the Worker. A separate noindex preview of the exact checked bytes remains a release check. No deployment or build settings are part of this change.
