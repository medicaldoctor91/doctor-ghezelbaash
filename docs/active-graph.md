# Single active homepage graph · local experiment

This revision makes the complete graph available in the initial HTML response. The first script in the head is an inline JSON-LD document. The stylesheet, portrait, canonical, robots directives, verification metadata, discovery links, desktop font and low-priority deferred Reader preload appear before it. No JavaScript execution, separate fetch or user action is needed to retrieve the graph. The deferred Reader still runs at the end of the article.

## Semantics and editing

The homepage ProfilePage appears first in the graph. Its main entity is the physician. The practice retains its own identity. The graph uses an inline Schema.org vocabulary, explicit base, and the existing namespaces. Relative references use that base. Keep the published graph, Turtle, CSV and release bindings mutually consistent. The homepage includes three kinds of direct references already supported by the edition and the previous compact profile.

* The physician’s short description matches the homepage description.
* The direct portrait URL is the content URL of the physician’s primary image.
* Two paper mentions link to scholarly articles attributed to the physician and recorded as research outputs.

The offline RDF check removes only supported page additions before comparing the entire graph, including blank nodes. A changed edition, a missing scientific statement or an unsubstantiated addition fails the comparison. The active graph is in the website layer. The archival dataset, identifiers, attestation and DOI bindings have not been reissued.

The same document travels in the version 3 Reader metadata resource, in the scripts array as an object. It restores active markup on return from an article. The direct HTML carries no second profile script or inactive graph. The runtime can still consume earlier Reader formats. Keep the active documents consistent when editing either representation. Refresh asset filenames, inbound references, SRI and integrity measurements as described in the README.

## What to check

Run the usual validation and browser commands in the README. These extra checks target this layout. The simulated header allowance is adjustable. It is unrelated to a measured Cloudflare header size.

```sh
python3 tools/check_home_fetch.py dist --budget 2000000 --headers 50000
python3 tools/delivery_metrics.py dist
python3 tests/reader_mutation.py dist
```

The first tool examines a partial UTF-8 response, requires one complete active document in the head, checks canonical and indexability metadata, detects duplicate JSON keys and compares the graph against Turtle. It fails if the closing script tag is cut off. It is an optional test of this particular layout. Node counts, historical digests and past filenames do not govern future edits.

## Search and performance tradeoffs

Google documents a 2 MB uncompressed fetch limit including response headers for HTML. The budget in the command above models 2,000,000 bytes. Local delivery of the script is testable. Parsing, indexing and rich results in Search require separate observations.

The earlier compact layout placed essentially the entire visible guide before the large graph. This experiment gives the graph priority. The first heading arrives much later. A partial fetch may omit most of the article and its HTML links. The sitemap and individual page URLs remain available. References inside JSON-LD do not replace ordinary navigable links. Monitor first paint and the discovery of linked pages when testing the layout.

The full graph describes the wider site. It includes trails for other pages, research and dataset material. The checked breadcrumb relationships refer to their own canonical URLs. Local consistency does not establish eligibility for rich results on the homepage. In a separately authorized online test, check that Google recognizes the physician ProfilePage, that other pages’ breadcrumbs do not produce misleading results, and that the inline context and complex property values are accepted. Inspect the fetched and rendered HTML and compare the profile, crawlable links, coverage and mobile paint with the prior candidate. The local preview deliberately returns noindex.

* [Googlebot fetch limits](https://developers.google.com/search/docs/crawling-indexing/googlebot)
* [HTTP response header accounting](https://developers.google.com/search/blog/2026/03/crawler-blog-post)
* [General structured data policies](https://developers.google.com/search/docs/appearance/structured-data/sd-policies)
* [ProfilePage guidelines](https://developers.google.com/search/docs/appearance/structured-data/profile-page)
* [JSON-LD in HTML](https://www.w3.org/TR/json-ld11/#embedding-json-ld-in-html-documents)
