# The physician profile and the full edition

The home response opens with the physician, booking information and topic navigation. Its single inline JSON-LD document identifies the physician as the primary subject, author, publisher and reviewer of the guide. It also identifies the physician’s office, research, structured data project and individual guide pages. The later sections, links, videos and Reader script now fit in the same simulated HTML response.

## Reading the graph

- The person uses `https://www.ghezelbaash.ir/#saeed-ghezelbash`. The homepage and biography share that subject. A clinical article retains its own subject. Its author link leads to the physician.
- The office uses `https://www.ghezelbaash.ir/dr-saeed-ghezelbash-aesthetic-clinic-kermanshah`. The practice and contact pages describe the same office. Wherever the office points to its primary page, a local reference supplies the page URL, the office as subject and the physician as author and publisher. The physician owns it and practices there. The office identifies its owner and founder. The office map identifier stays on the office. Its reception point is shared with the physician.
- A service identifies the person as provider. The in-person channel identifies the practice as its location. The zero-price offer on the contact page belongs to the initial online assessment. A treatment mentioned for education alone does not establish that it is offered.
- The home page identifies all guide pages via `hasPart`. Each child refers back to the guide. For nested topics the linked parent and child name one another in JSON-LD and Microdata. References to other pages in their navigation carry the destination URL and retain the page's actual role.
- Primary evidence, provenance, the attested question set, service and offer records remain in the full scientific edition. The full graph also preserves material that contextualizes the entire site, including historical records and breadcrumbs for individual pages. The profile omits unrelated page trails, self-reviews and historical measurements. Individual pages carry their own detail.

## Distribution and validation

The current JSON-LD, Turtle and CSV add two physician profile links to the previous distribution. The historical archive records, DOI bindings and clinical attestations are unchanged. The additional `/graph.compact.jsonld` uses the full edition’s RDF with local context definitions and an explicit base. Preserve that context and base during extraction. Both encodings identify the original as canonical. The HTML head links to both using `describedby`. The two JSON-LD resources advertise each other through HTTP Link headers. Accessing a linked file requires a separate request. Search engines may choose to ignore it. The profile itself is present without any follow-up request or JavaScript.

The read-only semantic checks compare both full encodings, Turtle and CSV, including anonymous nodes. They also check every inline statement against the edition and its supported profile shortcuts. The four additional statements use the home description, primary portrait URL and two papers coauthored by the physician. The test compares complete author lists, including other researchers. The question and answer checks use the linked edition against the full visible guide and test the structured questions on their own pages. Changes to the edition require refreshing the linked encoding and reviewing the profile.

The Reader stores the same profile in its version 3 metadata asset. Direct and deferred loads reuse matching article annotations. Article transitions check canonical identity, primary subject and attribution before changing the displayed article. Mutation tests exercise missing, swapped, conflicting and split declarations, truncated responses and retry behavior.

Run the suite in the README and these additional measurements.

```sh
python3 tools/check_home_fetch.py dist --budget 2000000 --headers 50000
python3 tools/delivery_metrics.py dist
python3 tests/reader_mutation.py dist
```

## Offline comparison with 53ae3d0

These values describe this revision. The simulation reserves 50,000 bytes for headers per response. This is a conservative allowance, independent of actual edge headers. The URL count includes the homepage and removes fragments and queries before comparing body anchors with the sitemap.

| Measure | Previous | Current |
| --- | ---: | ---: |
| Home HTML bytes | 3,532,080 | 1,939,414 |
| Home HTML bytes with gzip level 9 | 648,075 | 434,386 |
| Last byte through the inline script closing tag | 1,693,771 | 101,248 |
| Active home RDF statements | 26,986 | 873 |
| Full scientific edition RDF statements | 26,982 | 26,984 |
| Smallest linked full JSON-LD bytes | 2,030,302 | 1,652,749 |
| Paragraphs within 1,950,000 bytes | 448 | 3,324 |
| Body anchors within that window | 140 | 880 |
| Sitemap destinations within that window | 42 | 72 |
| Video elements within that window | 0 | 4 |
| Internal pages with direct author anchors to home | 63 | 71 |
| Pages resolving the office page ID to its URL, subject and author | 2 | 72 |
| Verified Microdata property occurrences | 2,072 | 3,275 |

The remaining home margin is 10,586 bytes after reserving the simulated headers. Recheck it when editing. The separate compact edition adds one file to the distribution. Ordinary page loads do not depend on downloading it. The 125 attested question and answer pairs remain visible in the guide. Individual pages now also identify six previously published paragraphs as editorial answers, bringing page-local coverage to 131 pairs.

## Physician selection pilot, 12 December 2026

Compared with `b1bf622`, the pages now carry the complete `about` values from each of the 125 published questions and answers. Treat the two sets separately. Multilingual answers may have additional subjects. The six other pairs preserve existing paragraph IDs and use the exact visible answer. They do not inherit approval from the scientific corpus. The seven questions focused on Kermanshah and their answers use [spatialCoverage](https://schema.org/spatialCoverage) for the city. This describes the geographic focus of a passage. The in-person service channel continues to identify the office.

[The Paziresh24 profile](https://www.paziresh24.com/dr/%D8%AF%DA%A9%D8%AA%D8%B1-%D9%85%D8%AD%D9%85%D8%AF%D8%B3%D8%B9%DB%8C%D8%AF-%D9%82%D8%B2%D9%84%D8%A8%D8%A7%D8%B4-1/) and [the NobatAI profile](https://nobatai.ir/doctors/dr-mohammad-saeed-ghazlbash) both identified the physician by name, registration 167430 and the Vista building in Kermanshah when checked. Use these as identity references for the physician only. This check covers identity alone. It does not import provider ratings, qualifications, reviews or the platforms’ service claims. The historical evidence snapshot remains as recorded.

The pilot changes titles, search descriptions and social preview metadata on the Botox, filler and thread lift articles. On the home guide, the local and general selection headings for each now open the article at that section. The article headings retain their Instagram destinations. Track the effect on Instagram referrals, appointment actions and nonbranded clicks separately.

For an optional local retrieval comparison, install `rank-bm25==0.2.2` and run `python tools/measure_selection.py ../before/dist ../pilot/dist dist`. The inputs below are the 72 sitemap titles from the original checkout, the first pilot and the refinement. Each set uses both Persian forms of “doctor” with and without Kermanshah. Ties count at the last tied position.

| Target article as sole first match | Original b1bf622 | Pilot 38bf092 | Refined |
| --- | ---: | ---: | ---: |
| Main service queries with city | 0/24 | 16/24 | 19/24 |
| Main service queries without city | 4/24 | 15/24 | 17/24 |
| More specific variants with city | 0/24 | 14/24 | 13/24 |
| More specific variants without city | 1/24 | 10/24 | 9/24 |
| Target among first three, both sets combined | 23/96 | 84/96 | 89/96 |

The pilot lost ground against the original on three of the main queries. The refinement removed those losses. It gave up two first matches on the additional variants compared with the pilot. Some specific queries may be better answered by a detailed article. The scoring model uses titles only and the main set informed title selection. Neither set measures search traffic, Google positions, AI citations or referrals. A post-release evaluation is still needed.

## What to verify after an authorized release

Inspect the production HTML headers and uncompressed bytes. Compare fetched and rendered profile, practice, contact, article and video pages with the candidate. Confirm the physician byline link, the distinct office identifier, service roles and canonical URLs. Check Search Console for indexing and selected canonicals. Record the observed person and office panels, dates and query variants separately. Compare query impressions, clicks and landing pages before and after recrawling, allowing for seasonality and other changes. Local tests measure delivery and consistency. Google independently decides indexing, Search features and panel relationships.

- [Googlebot response limits](https://developers.google.com/search/docs/crawling-indexing/googlebot)
- [Structured data relevance and quality](https://developers.google.com/search/docs/appearance/structured-data/sd-policies)
- [Article author URLs](https://developers.google.com/search/docs/appearance/structured-data/article)
- [ProfilePage](https://developers.google.com/search/docs/appearance/structured-data/profile-page)
- [Ownership](https://schema.org/owns) and [practice location](https://schema.org/practicesAt)
- [How Google sources knowledge panels](https://support.google.com/knowledgepanel/answer/9163198)
