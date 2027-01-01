# Saeed Ghezelbash · سعید قزلباش

The files served by the site live in **`dist/`**. Edit them directly. The repository also contains inspection tools, regression tests and historical evidence. There is no site build step. Only `dist/` goes to Cloudflare Pages.

Review the [physician profile and practice review](docs/active-graph.md) for the inline profile, linked edition, Reader format, fetch limits and search tradeoffs.

The [13 December strengthening review](docs/strengthening-20261213.md) records the current homepage parsing fix, restored Dataset/profile coverage, deferred search delivery, conditional CORS, native compression, measured tradeoffs and inherited limitations. It supersedes earlier implementation descriptions where they differ.

The [continuation review](docs/continuation-20261213.md) records the recovered remaining fixes, two additional independently reproduced defects, final local validation and a fresh balanced search-latency comparison. It also distinguishes the unresolved ingress limitation from the corrected application behavior.

## Check a checkout

Use Python 3.12 and Node 24 as in CI. From the repository root run

```sh
python3 -m venv .venv
. .venv/bin/activate
python -m pip install -r requirements.txt
python tools/validate.py
python tools/check_home_fetch.py dist --headers 4096
python -m pip install playwright==1.62.0
python -m playwright install --with-deps --only-shell chromium
python tests/browser_smoke.py dist
```

The browser test intercepts requests and serves the checked-out bytes locally. The Worker suite executes the shipped module with a local ASSETS adapter. Neither can certify deployed edge behavior.

## Make a direct edit

1. Read [the editing rules](AGENTS.md). Save a separate checkout of the previous reviewed revision for comparison. Leave the original working copy intact.
2. Edit related representations directly. For a page change inspect canonical URLs, sitemap, language, active JSON-LD, links and Reader entries. For a graph edit reconcile the page-specific profile, full and compact JSON-LD editions, Turtle, CSV, service catalogs, provenance, evidence and relevant dataset metadata. Keep the scientific edition independent of the website review date in `release-provenance.json`.
3. For a renamed asset, update all references, its fingerprint and SRI. For a route or policy edit, check `_routes.json`, `_redirects`, `_headers` and the Worker registry together. Only register assets that use that runtime. The manifest has runtime identity to avoid a checksum cycle.
4. Inspect pending measurements with `python tools/seal.py dist`. Exit code 1 indicates stale or invalid data. After reviewing changes, run `python tools/seal.py dist --write` to update measured sizes, digests, registry entries and manifest membership. It does not create pages, infer claims or repair broken routes. Review the resulting Git diff.
5. Run the checks above. For changes preserving the same HTML routes and visible text, use `python tools/validate.py --compare-visible ../before/dist` and `python tests/browser_smoke.py dist --compare ../before/dist`. For an intentional route change use `python tools/quality.py dist --previous ../before/dist` and review added, removed and changed content. Browser checks sample critical flows. A comparison also checks the CSS-rendered text of shared HTML routes at mobile and desktop widths with disclosures open. Assess any other affected interactive states explicitly.

## What the checks establish

| Check | Purpose |
| --- | --- |
| verify_dist, seal, check_dist_dependencies | Payload membership and sizes, catalog checksums, fixed and runtime identities, local resources, SRI, hashed assets and Worker policy |
| pages, evidence | Languages, canonicals, sitemap, structured claims, text and anchor links, clinical passage and evidence links, author and review scope, archive bindings |
| relationships, microdata | Check practice ownership and location, distinct person and office identities, and the page-specific Microdata values against the active JSON-LD |
| semantic | RDF equivalence across both complete JSON-LD files, Turtle and CSV. Verify the inline homepage subset, supported profile links, service catalogs and SHACL with DCAT, VoID and provenance |
| worker.test.mjs, browser_smoke.py | HTTP behavior, preview indexing, video ranges, caching, mobile and desktop search, navigation and metadata restoration |
| quality | Descriptive metrics, byte offsets and optional differences. The byte window is a diagnostic, not proof of crawler behavior or a ranking claim. |
| compare_shapes | Controlled, in-memory comparison of two policies. Only used to assess this migration. |
| reader.test.mjs | Unit probe of the current ranking functions via `node --test tests/reader.test.mjs`. Replace this adapter if the internal API changes. Browser behavior remains the acceptance test. |

The validation tools read the current wire formats. A different serialization or runtime may require adapting a parser along with the edit. The acceptance criterion is the underlying behavior or claim. See [migration evidence and release procedure](docs/migration.md).

## Experimental branch checks

See [the branch review](docs/local-review.md) for the Reader, Worker and policy changes. Run `python3 tools/delivery_metrics.py dist` for crawl and route measurements. The standard validator runs both HTTP matrices. To isolate conditional requests, run `node tests/conditional_matrix.mjs dist`. To compare revisions, run `node tests/conditional_matrix.mjs ../before/dist dist`. The last directory must have zero excluded responses. Other failures fail the check for every directory. Run `python3 tests/reader_mutation.py dist` with Playwright Chromium to check partial HTML, stale search data and valid and invalid metadata variants.

See the [Reader and delivery review](docs/reader-and-delivery.md) for reproducing the two-version search comparison and interpreting compressed response integrity.

## Reviewing structured data changes

Both PR workflows compare the proposed checkout to the base commit. The comparison also runs on unlabelled branches. `python tools/pr_scope.py ../before/dist dist` explains the default selection.

- **Strict** applies when the distribution changes while routes, static text and review cohorts remain stable. Edits to validation inputs alone also exercise this path. The `codex/semantic-` branch prefix and `semantic-upgrade` label explicitly promise stable scope and force strict mode. PR #524 and its stage-zero branch also require identical Git trees for `dist/`, including file modes.
- **Mixed** accommodates changes to HTML inventory, public URLs, static copy or review cohorts. CI still checks shared-page attribution, identity, the current answer maps, fetch budgets, browser behavior and Worker transfers. Review the added and removed routes, content and editorial changes separately. Compare locally with `python tools/check_upgrade.py dist --previous ../before/dist --mixed`.
- **Ordinary** applies when neither the distribution nor the monitored validation inputs have changed. The regular validator and browser tests still run.

To reproduce the strict comparison with an independent pre-edit checkout and the dependencies above, run

```sh
python tools/validate.py --compare-visible ../before/dist --semantic-upgrade
python tools/report_semantics.py ../before/dist dist > /tmp/semantic-diff.json
python tests/browser_smoke.py dist --compare ../before/dist
python tests/reader_paths.py dist
python tests/reader_mutation.py dist
python tests/reader_delivery.py dist --engines chromium --output /tmp/reader-delivery.json
```

### Reading the comparison

The report covers every sitemap page. Use `--inventory` to include current statements or `--summary` for CI totals. JSON-LD is expanded offline, with script-local blank nodes and URDNA2015 normalization per page. The report preserves exact predicate IRIs in N-Quads. Blank node labels may shift when part of a graph changes. For the site's named Microdata scopes it records each distinct subject, property token, value kind and value, including item types and shared `itemref` properties. Totals sum per-page sets. They cannot be added across formats to estimate unique claims. The article observations concern direct properties only. Counts and optional fields have no pass threshold.

The review gate follows 12 named roles, page identity, selected supporting facts, named question/answer links and anonymous author labels. It groups HTTP and HTTPS Schema.org vocabulary terms for comparison only, preserving entity IRIs. The site's compact identity reader must agree with expanded identity fields. A new representation may require updating the compact reader and its paired positive and negative fixtures. A shortened physician name requires the matching localized full name, a recorded short form and the separate documented honorific. No site text changes during validation.

Strict mode also compares the search index, anchors, answer locations, editorial cohorts and static and rendered text. The browser exercises each focused destination and checks its canonical URL and the restored home metadata at both widths. CI runs local Worker transfer and encoding fault scenarios on strict and mixed PRs.

For the reviewed answer consolidation, the raw text diff still shows the affected articles and homepage. Only when comparing a recorded old homepage to the new layout does the strict check account for one adjacent duplicate on the old side. It requires the original answer hash, matching constituent paragraphs in order, question and passage IDs, and each link at its original text offset. The browser also checks the affected pages with offscreen chunks rendered. See [the exact transitions](tests/fixtures/answer-consolidations.json) and [positive and negative examples](tests/test_answer_layout.py). Later baselines retain exact comparison by default.

The Reader path test recomputes the article signature from both DOMs. For each focused page it checks native range boundaries and compares the selected IDs to the intersection of that page’s article and the complete guide in guide order. This catches selecting part of a neighbouring topic even when all expected search destinations remain present. Each search destination must still be in its own selection.

The Reader saves the answer ID and its offset when the reading point is in a multi-paragraph answer. On history restoration Firefox can leave a whole chunk unpainted even with the correct scroll offset. If the target still has zero width and height after layout, the Reader forces a fresh layout of its chunk within one task, preserving the nodes. It skips this step for hidden chunks, focus, fullscreen content or playing media. The delivery test checks both a restored answer and a link to the practice after Back. It verifies dimensions, position and the actual hit target in the original document.

### Physician URL and breadcrumb checks

Run `python tools/page_identity.py dist` to inspect the current sitemap. The same checks run in normal validation, the PR comparison and the focused Reader. An unrelated page does not have to introduce a physician. Where the site defines the physician, the expanded JSON-LD must give that exact subject the homepage URL from the edition. The current plain string is accepted alongside a real link in that physician’s active Microdata scope. An IRI in JSON-LD can carry the link on its own. Parallel text and IRI values, another subject’s link and URL-shaped text in Microdata cannot substitute for this binding.

On shared pages, keep an existing JSON-LD IRI even if Microdata also links the homepage. The `physician_url_retest` list flags changes to the value kind, explicit object form or Microdata presence. Check the full page in Google’s Rich Results Test, including the physician details and breadcrumbs. An object reference and a coerced string can produce identical RDF and different search test results. The offline checks cannot verify that external behavior.

Follow each page’s expanded breadcrumb references through typed list items. Compare destinations by position, allowing the implicit final self-link. Strict mode preserves paths. Mixed mode permits an updated route hierarchy while retaining an existing linked trail. The Reader checks the focused document against its own static page at both widths.

### Documenting a change in attribution

On a shared URL a second format can express an existing, retained fact without another decision. A substantive addition or removal, including loss from one format, needs a matching change to `docs/semantic-changes.json`. Key this JSON object by the exact page URL. Each value must have `before_sha256` and `after_sha256` of the raw HTML and a `decisions` array. See [executable examples](tests/test_semantic_changes.py).

Each decision has `add` and `remove` arrays of exact four-string tuples (format `ld` or `md`, subject, predicate, object). Use one claim per side, including both serializations if relevant. Give the named `reviewer`, a specific `reason` and an HTTP(S) `source`. Include a `quote` from the new page body for additions. Only new or revised records count. Reformatting the file or adding another page leaves existing decisions inactive. Page identity cannot be reassigned this way.

Check the source, rendered visibility, meaning and reviewer's authority manually. A matching record verifies the stated change and text occurrence only. It cannot grant medical approval, verify an external account or bypass the other graph, identity and evidence checks.

### Fetch budget and context provenance

When the base checkout carries a different Schema.org snapshot, the comparison and the full report expand the base HTML with that snapshot in isolation. For older checkouts without a snapshot, both sides use the current pinned context.

Each sitemap page has its own 2,000,000-byte window. Count the uncompressed HTML and [HTTP response headers](https://developers.google.com/search/blog/2026/03/crawler-blog-post) together. The default 4,096-byte header simulation exceeds twice the largest home or office header measured in this review. Repeat the comparison with the actual header size whenever HTML or delivery settings change. Use `python tools/validate.py --semantic-upgrade --compare-visible ../before/dist --headers BYTES` or pass `--headers BYTES` directly to both `tools/check_upgrade.py` and `tools/check_home_fetch.py`. The historical 50,000-byte header simulation remains available. It exceeds the home page budget with the full directory. Each separately linked JSON-LD edition retains its project reserve of at least 50,000 bytes during upgrade checks. These offline checks cannot certify the response delivered at the edge.

[Schema.org JSON-LD context](tools/contexts/schema.org.jsonld) © Schema.org sponsors, distributed unchanged from the [official context](https://schema.org/docs/jsonldcontext.jsonld) under [CC BY-SA 3.0](https://creativecommons.org/licenses/by-sa/3.0/). See [Schema.org terms](https://schema.org/docs/terms.html). The loader checks SHA-256 `65d0c5d17def9b171b7697bb0929eed17aa32f19af539e15302b6c20479b8930` and rejects unknown remote contexts. Review context updates and their measured effects together. No CI job publishes or reseals this distribution.
