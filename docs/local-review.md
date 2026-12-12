# Experimental branch candidate · 2026-12-12

The [active graph candidate](https://github.com/medicaldoctor91/doctor-ghezelbaash/commit/09351355d19ce0e18438e0f705f250c7fef32fc7) on [the Reader branch](https://github.com/medicaldoctor91/doctor-ghezelbaash/pull/521) builds on `ee325bd7d30fa7d5b0dd0b9931a9c626ee35e775`. That earlier checkpoint has manifest SHA-256 `28ad27d005a72120b234389c3d6186014d617a606445e56f6d9f505726e98574`. This review does not deploy to Cloudflare. The migration notes describe earlier revisions and their measurements.

The [subsequent profile and practice revision](active-graph.md) supersedes its delivery order and adds page-specific data. The previous checkpoint and scientific edition remain available.

## What to review

* The [active graph experiment](active-graph.md) supersedes the earlier two-script layout. The complete graph and all supported profile details share a single active JSON-LD document at the front of the homepage. This improves access to the full graph in partial fetches and pushes visible content later. Review both outcomes. The Reader supports version 3 metadata, preserves the active graph through navigation, and checks the search fingerprint before processing it in secure contexts.
* A missing WebPageElement URL now points to the matching homepage fragment. Native aliases, including the four video IRIs, stay outside Worker routes. The offline routing model covers exact rules in this edition. A new wildcard may match unknown future paths. Examine the route report after adding or moving pages.
* Conditional responses use HTTP dates, precondition precedence and exact If-Range. On a verified cold fetch the Worker reuses the bytes. On a suitable Cache API hit it requests the selected interval and digests that interval only. A full 200 from the cache remains supported. An uncached request can still read a full resource. Measure before making claims about edge CPU or network latency.
* The active validation file uses distinct identifiers for historical shape copies. Historical graph data and evidence stay unchanged. Run the operational shapes separately to avoid enforcing constraints from a retired edition. The physician’s own profiles retain one main subject, unrelated profiles are allowed and the public website does not lock cross-border coverage to a particular country list. The underlying territory assertions have not been edited.
* Checks cover Googlebot access to submitted HTML URLs, conflicts with the physician’s practice and reassignment of registered answers in active markup. These checks are scoped to the site's formats. They do not certify clinical statements or prove crawl behavior.

## Reproduce locally

Use the dependencies in README.md. From the root, run the following. A previous checkout is only needed for comparison.

```sh
python3 tools/validate.py
python3 tools/delivery_metrics.py dist
python3 tools/check_home_fetch.py dist --headers 50000
node --test tests/reader.test.mjs
node tests/range_matrix.mjs
python3 tests/browser_smoke.py dist
python3 tests/reader_mutation.py dist
```

For a comparison with the unchanged starting branch, use `python3 tools/validate.py --compare-visible ../before/dist` and `python3 tests/browser_smoke.py dist --compare ../before/dist`. No upload or build is required. The optional Playwright commands target Chromium. Local browser evidence in the accompanying package uses WebKitGTK with a loopback server and test-only fixtures. Browser, Worker, payload and publication checks address different questions.

The metrics tool never rejects a site on the basis of historic counts or prefix size. Keep the safety checks meaningful if a format changes. An excerpt of the HTML is a diagnostic for this review and cannot serve as an indexing test.

## Before any production change

Follow the release procedure in docs/migration.md. The current Pages Git integration is disabled, and its configured build command still assumes the former generator. Do not run that command on the direct tree. Align compatibility dates in an authorized preview and verify actual status, response headers, compressed digests, redirects, CORS, cache behavior, ranges, conditional requests and preview noindex. Inspect old publish-capable branches separately. Preserve the current production deployment for rollback.

## Try the site locally

With Node 24 run `node tools/preview.mjs` from the extracted project. Open http://127.0.0.1:8173/ on the same computer. The optional first argument is another port. Stop with Ctrl+C. This serves the current payload and invokes the shipped Worker on matching paths with a local ASSETS adapter. For the loopback preview it forces noindex and no-store and omits HSTS and HTTPS upgrading. It does not reproduce edge compression, a shared cache, production headers, analytics or Cloudflare routing exactly. Links to external destinations still point to their real URLs.
