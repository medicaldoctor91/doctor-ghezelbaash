# One active graph and an early physician profile

This revision makes the complete graph available in the initial HTML response. The first script in the HTML is a complete inline JSON-LD document immediately following the profile and topic navigation in the main article. These initial sections carry Microdata and functional links including booking, contact, physician selection and out-of-town planning. The stylesheet, portrait, canonical, robots directives, verification metadata, discovery links, desktop font and low-priority deferred Reader preload appear before it. No JavaScript execution, separate fetch or user action is needed to retrieve the graph. The deferred Reader still runs at the end of the article.

## Semantics and editing

The homepage ProfilePage appears first in the graph. Its main entity is the physician. The practice retains its own identity. The graph uses an inline Schema.org vocabulary, explicit base, and the existing namespaces. Relative references use that base. The context identifies URL values and selected provenance and evidence predicates as IRI-valued. A plain string in one of these fields is a reference. Use a JSON-LD processor to compare its meaning with the scientific edition. Do not remove the base or these term definitions when extracting the graph. Keep the published graph, Turtle, CSV and release bindings mutually consistent. The homepage includes three kinds of direct references already supported by the edition and the previous compact profile.

* The physician’s short description matches the homepage description.
* The direct portrait URL is the content URL of the physician’s primary image.
* Two paper mentions link to scholarly articles attributed to the physician and recorded as research outputs.

The offline RDF check removes only supported page additions before comparing the entire graph, including blank nodes. A changed edition, a missing scientific statement or an unsubstantiated addition fails the comparison. The active graph is in the website layer. The archival dataset, identifiers, attestation and DOI bindings have not been reissued.

The same document travels in the version 3 Reader metadata resource, in the scripts array as an object. It restores active markup on return from an article. The direct HTML carries no second profile script or inactive graph. The runtime can still consume earlier Reader formats. Keep the active documents consistent when editing either representation. Refresh asset filenames, inbound references, SRI and integrity measurements as described in the README.

## Page identities

Each published guide page uses the same item identifiers in JSON-LD and Microdata. The physician owns the practice, works at that location and practices there. The practice names the physician as owner and founder. The clinic and contact pages describe the office as their main entity. The profile and biography describe the person. Ownership alone cannot establish an employment relationship.

Questions point to the answers already visible on each page. Authorship and review dates follow the text displayed to readers. Service, provider, offer, channel and media references are checked against the scientific graph. The initial online assessment is the only service assigned a zero price in the contact projection. No external credentials, reviews or rating values were added.

Run `python3 tools/microdata.py dist` to resolve nested scopes, referenced author and date properties, and compare each claim to the same page's JSON-LD. Run `python3 tools/relationships.py dist` to check reciprocal identity links and compare contact details with the edition. Both run during validation.

## Attribution and navigation

The home profile shares the booking contact point with the practice via Microdata itemref. Two visible PubMed links identify papers that include the physician among their authors. Each carries the recorded credit, DOI and publication date. Selected navigation links identify the corresponding pages as parts of the guide. These annotations also travel in the Reader's deferred HTML.

On individual routes the current page retains its own main subject. The doctor's mainEntityOfPage reference points back to the home profile. The biography also keeps its own profile relationship. Each parent or child page reference follows the edition's page hierarchy and carries the destination's URL. The practice page and the contact page link to the same office. The practice labels three photographs and the follow-up section. The contact page identifies the owner, reception number, schedule and provider of the initial online assessment. Its zero price belongs to this online service alone. Video pages distinguish publishing the video from giving a patient testimonial.

The Reader requests whole resources for navigation. It rejects partial responses and checks that the expected Reader controls follow the article in parsed direct and deferred HTML. A browser can silently close an unfinished article. These checks catch truncation in the article even if the structured data was fully received. They do not guarantee that every byte after the controls arrived. Update this check with the Reader if the controls are moved. The range behavior of video downloads is independent of page navigation.

### Measurements against 7945689

These are observations of this revision, not quotas for future releases. The response window below reserves 50,000 bytes of a 2,000,000-byte budget. A destination is a distinct sitemap URL reached by a body anchor after resolving relative URLs and dropping query strings and fragments. The home URL itself is counted.

| Offline measurement | Previous | Current |
| --- | ---: | ---: |
| Uncompressed homepage bytes | 3,596,745 | 3,532,080 |
| Bytes through the closing graph tag | 1,758,436 | 1,693,771 |
| Space left after the graph in the window | 191,564 | 256,229 |
| Body links in the window | 127 | 140 |
| Distinct sitemap destinations in the window | 39 | 42 |
| Physician identified by Microdata on sitemap pages | 65 | 72 |
| Home Microdata items | 10 | 23 |
| Site Microdata properties checked | 1,775 | 2,072 |

The uncompressed gain matters most for a bounded response. Local gzip level 9 saves about 0.3 kB on the homepage. Compressing every HTML and assets file separately increases their aggregate size by about 6 kB, largely because the article pages carry their own relationships. This aggregate is not the transfer for a single visit.

## What to check

Run the usual validation and browser commands in the README. These extra checks target this layout. The simulated header allowance is adjustable. It is unrelated to a measured Cloudflare header size.

```sh
python3 tools/check_home_fetch.py dist --budget 2000000 --headers 50000
python3 tools/delivery_metrics.py dist
python3 tests/reader_mutation.py dist
```

The first tool examines a partial UTF-8 response, requires one complete active document in the initial response, checks canonical and indexability metadata, detects duplicate JSON keys and compares the graph against Turtle. It fails if the closing script tag is cut off. It is an optional test of this particular layout. Node counts, historical digests and past filenames do not govern future edits.

## Search and performance tradeoffs

Google documents a 2 MB uncompressed fetch limit including response headers for HTML. The budget in the command above models 2,000,000 bytes. Local delivery of the script is testable. Parsing, indexing and rich results in Search require separate observations.

The previous branch revision placed the entire graph ahead of the first heading. In this revision the physician, practice, first telephone link and guide navigation arrive before the graph. On initialization the Reader moves the script to the head before resolving article range boundaries. It strips discovery metadata from contextual fragments when an article is expanded. When the user returns home the Reader restores the same single graph and the annotated profile. A partial fetch may omit most of the article and its HTML links. The sitemap and individual page URLs remain available. References inside JSON-LD do not replace ordinary navigable links. Monitor first paint and the discovery of linked pages when testing the layout.

The full graph describes the wider site. It includes trails for other pages, research and dataset material. The checked breadcrumb relationships refer to their own canonical URLs. Local consistency does not establish eligibility for rich results on the homepage. In a separately authorized online test, check that Google recognizes the physician ProfilePage, that other pages’ breadcrumbs do not produce misleading results, and that the inline context and complex property values are accepted. Inspect the fetched and rendered HTML and compare the profile, crawlable links, coverage and mobile paint with the prior candidate. The local preview deliberately returns noindex.

* [Googlebot fetch limits](https://developers.google.com/search/docs/crawling-indexing/googlebot)
* [HTTP response header accounting](https://developers.google.com/search/blog/2026/03/crawler-blog-post)
* [General structured data policies](https://developers.google.com/search/docs/appearance/structured-data/sd-policies)
* [ProfilePage guidelines](https://developers.google.com/search/docs/appearance/structured-data/profile-page)
* [JSON-LD in HTML](https://www.w3.org/TR/json-ld11/#embedding-json-ld-in-html-documents)
