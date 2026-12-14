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
python tools/check_home_fetch.py dist --headers 50000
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

## Markup-only pull requests

For a structured data upgrade that preserves the current routes, visible copy and editorial scope, use a branch starting with `codex/semantic-` or the `semantic-upgrade` PR label. Both workflows compare against the PR base commit. The initial `codex/stage0-semantic-validation` PR also requires an unchanged distribution. Content and migration work keeps the ordinary checks and its own review requirements.

Run the following from the repository root with a separate pre-edit distribution and the browser dependencies described above.

```sh
python tools/validate.py --compare-visible ../before/dist --semantic-upgrade
python tests/browser_smoke.py dist --compare ../before/dist
python tests/reader_paths.py dist
python tests/reader_mutation.py dist
python tests/reader_delivery.py dist --engines chromium --output /tmp/reader-delivery.json
```

The upgrade compares active question and answer IDs in both formats, their review cohorts, page identities, existing named roles per format, search records and anchors. It preserves existing roles without requiring every new property to be repeated. The role adapter reads the site's compact keys and named references. Prove an equivalent new representation with a positive and a conflicting fixture before changing that adapter. The review maps describe existing attestations and pending text. A successful check grants no new medical approval.

Each sitemap document and both complete JSON-LD files get a separate 2,000,000-byte window with a project reserve of at least 50,000 bytes. For larger observed header costs, rerun both `tools/check_upgrade.py dist --previous ../before/dist --headers BYTES` and `tools/check_home_fetch.py dist --headers BYTES` with Python and the measured allowance. This offline budget cannot certify the response delivered at the edge.

The browser suite exercises each focused destination from home and checks the committed route, canonical link and restored home metadata at both widths. CI also runs local Worker transfer and encoding fault scenarios on markup-only PRs. No validation job publishes or reseals the checked-out distribution.
