# Reader attribution and location boundaries · 13 December 2026

This review compares the delivered production Reader, the experimental Reader shared by `fd1189a6` and `4759540`, the prepared `a38bcc1` Reader, and a corrected candidate. All edits are in the shipped JavaScript and its content-addressed references. No page copy, medical assertion, service offer, scientific graph, search record, Worker, or HTTP policy is changed by this Reader patch.

## Why this change is needed

The prepared Reader improves access to existing physician documentation and clinical explanations, but an independent 62-query comparison found a new false promotion: a question about choosing an Iraqi city in which to establish the searcher's own clinic returned this physician's clinic as its first answer. Two additional queries about professional workshops and image attribution were caught by overly broad practice-ownership logic. In particular, matching the substring `کار` inside `کارگاه` treated teaching as clinical responsibility.

The correction distinguishes prospective business establishment from ownership of this existing practice, recognizes professional workshop requests, and bounds the clinical-responsibility action token. A familiar honorific before the physician's surname no longer makes a documented biography request look like an unknown person. Explicit office-responsibility questions retain their existing destination.

License requests resolve the source of the requested images, icons or posters before looking for ownership terms. A physician name mentioned alongside another named website or institution does not make that source the clinic's property. The exact existing `#media-license-title` disclosure remains the destination; complete videos do not inherit its image license. These are search links to an authored disclosure, not new licensing grants.

### Independent Codex finding

[Codex found a P2 issue on `4759540`](https://github.com/medicaldoctor91/doctor-ghezelbaash/pull/521#discussion_r4903253770): `آدرس دکتر در لندن`, `آدرس پزشک در پاریس`, and `شماره تماس دکتر در بوستون` all returned the Kermanshah contact page. All three were reproduced against the current experimental Reader and the intermediate repaired candidate.

Address and telephone lookups now parse an explicit spatial clause even when the query says “physician” without “office.” The decision does not depend on adding those cities to a list. First-person residence/origin clauses remain separate from a physician's location; local Kermanshah and existing landmark addresses, communication channels, and clinical doctor-selection questions remain supported. A second foreign practice clause is not removed along with the patient's origin.

### Colloquial spatial follow-up

A separate root-review fixture froze 12 further spatial queries before execution. The first run passed 9/12: colloquial `تو` and `توی` in physician addresses still promoted this practice for London, Paris and Boston. The spatial-clause parser and first-person residence parser now recognize those prepositions in the same bounded contexts as `در`. No global word substitution or additional city list is used. The three failures are repaired, all six positive local/channel/origin controls remain successful, and the final result is 12/12. The committed regression group includes all twelve cases.

This follow-up preserves every ordered href in the original 801, the 129 focused cases and the 77 older controls. These are fresh API replays on the final executable, not a newly unseen estimate.

## Exact reviewed executables

- Optional engine: `guide-search-engine.b541da44e2d8.js`, SHA-256 `b541da44e2d844cfaa1c72dba0ad69551c926253b23122910d2a869aacbc9cee`.
- Initial Reader: `reader.8b235f12d9bd.js`, SHA-256 `8b235f12d9bda6838c56a109f4b6b68f94c0f68b8b65986431461a0d02122d7d`.

The initial Reader program changes only its engine URL and SRI. The 72 referring HTML files change only the Reader URL and SRI. Integration must preserve the target branch's current graph, guide-data references, Worker and policy; transplanting an old complete HTML file would be incorrect. The root release records its own final manifest after integrating the separate semantic and HTTP work.

## Fresh comparative results

The unchanged original 801-query expectations were executed again. The 171 fragment cases are a subset of the 463 Reader queries, not an extra denominator.

| Original raw criterion | Production | Current experimental | Prepared `a38bcc1` | Corrected Reader |
| --- | ---: | ---: | ---: | ---: |
| Reader first page | 328/463 | 458/463 | 461/463 | 461/463 |
| Positive practice first destination | 45/268 | 224/268 | 265/268 | 265/268 |
| Forbidden practice controls avoided | 65/70 | 70/70 | 70/70 | 70/70 |
| Total original raw criteria | 438/801 | 752/801 | 796/801 | 796/801 |
| Exact-fragment subset | 53/171 | 170/171 | 170/171 | 170/171 |

Fresh Chromium desktop UI runs executed the original 801 plus the independently frozen 62 queries for production/current/prepared versions. The 62 were also executed at mobile width. All mobile/desktop results for those cases agreed exactly. The current/prepared 801 ordered result lists also matched their respective authenticated pure API runs. The corrected Reader preserves every ordered result href in all 801 prepared-candidate queries.

### Production-relative raw loss

There is exactly one first-page raw loss against production across the original 801, and none in the 62-query comparison:

`دنبال اطلاعات بوتاکس برای درمان میگرن مزمن هستم`

Production returned `/therapeutic-botox-indications#therapeutic-botox-specialty-boundaries`; the experiment returns `/botox-contraindications-and-precautions#migraine-botox-candidacy`. Inspection of both actual authored sections shows that the latter directly covers chronic migraine diagnosis, candidacy, differences from cosmetic injection, individual response, risks and the documented service. The former is a broad specialty-boundary overview. This is a relevant specific destination, so the implementation was not forced back to the broad route to improve the raw score. The original raw failure is retained.

The other four original expected-route mismatches and the exact source-supported alternatives remain documented in `remaining-fixes-20261213.md`. No page-wide exception was added and no raw oracle was silently revised.

### New boundary checks

The 62-query set was frozen before first candidate execution. Raw passes were 37 production, 40 current experimental, and 47 prepared candidate. After the failures were disclosed and repaired, the development replay is 54/62 with no passing-case losses against any of those three versions. This final replay is not an unseen accuracy estimate. Eight inherited misses remain and are recorded individually in the external audit evidence.

A further 40 contrastive checks were frozen before their first execution after the initial repair. The first run was 37/40; plural image wording and a passive physician-responsibility phrase were repaired. Final disclosed replay is 40/40. The 27-case Codex location set, also frozen before the first location-patch execution, improved from 18/27 to 27/27. It includes 13 foreign-location controls, 12 local/origin/channel cases and two clinical doctor-selection cases.

The older independent sets were re-executed as 77 combined controls: 76/77 strict, with the same inherited standalone-license-path versus exact in-page disclosure mismatch. This was not relabelled as a new defect or silently counted as a raw pass.

## Native HTTP and verification boundaries

The preceding `afe1445536f0` executable revision was run over the repository's actual local HTTP Worker preview without response interception, with CSP and SRI enabled. At widths 390 and 1366, each of 129 focused queries produced the same ordered links as its reviewed pure API output. Raw intended-destination results are 121/129 at each width, preserving the eight known misses. No JavaScript or request failures occurred. A one-character query caused no search-engine/data transfer. The license result opened its actual disclosure, exposed the license and attribution visibly, and returned through browser history without replacing the document.

The final `b541da44e2d8` executable was then checked through the same native HTTP harness on the twelve colloquial spatial cases plus the actual license-navigation case at both widths. The source receipt binds the exact final executable bytes; all thirteen destinations and UI/pure comparisons pass at each width. The inherited 129-case output remains byte-equivalent at the ordered-href level in the fresh pure replay.

The shipped Reader regression suite passes 29/29 test groups. Source preservation and the complete validator are recorded separately in the accompanying execution receipts. These checks do not establish public Cloudflare delivery, public TLS, field conversion, search rankings or universal intent coverage. The final integrated release requires its own live checks and Codex review.

## Delivery cost

Deterministic local gzip level 9 measurements:

| Bytes | Production | Current experimental | Prepared `a38bcc1` | Corrected Reader |
| --- | ---: | ---: | ---: | ---: |
| Initial Reader | 22,331 | 21,572 | 21,578 | 21,574 |
| Optional engine | included in Reader | 16,253 | 18,828 | 19,301 |
| Search data | 97,156 | 42,843 | 42,843 | 42,843 |
| Total through first query | 119,487 | 80,668 | 83,249 | 83,718 |

The corrected total is 29.93% below production and 3.78% above the current experiment. The engine adds 473 gzip bytes relative to the prepared candidate, and 3,048 relative to the current experimental engine. Initial Reader bytes remain below production. These are exact compression measurements, not live transfer, execution-time, field INP or conversion measurements. There is no claim that every dimension improved.
