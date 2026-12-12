# Saeed Ghezelbash — website and dataset source

This repository contains the authored website for **Saeed Ghezelbash / سعید قزلباش**, its canonical linked data, and the tools that maintain its coordinated Hugging Face, Kaggle and Zenodo distributions.

## Architecture

| Path | Responsibility |
| --- | --- |
| `src/canonical/` | Authored content, complete graph, query corpus, platform templates and central DOI policy |
| `src/lib/` | HTML, search-schema, machine-resource and dataset projections |
| `src/pages/` | Astro routes and discovery endpoints |
| `public/` | Licensed media, fonts, icons and static assets |
| `build/` | Materialize resources, finalize delivery headers and seal output checksums |
| `.github/scripts/` | Package construction, validation and coordinated publication |
| `.github/workflows/` | Explicitly dispatched maintenance and publication entrypoints |
| `tests/` | Source, schema, package, provenance and preservation contracts |

## Local website candidate

The public home is a server-rendered selection from the full authored guide. It links to all 71 independent topics, including the practice, travel guidance, research and video pages. The 500,000-byte limit applies to all of sealed `dist/index.html` in uncompressed UTF-8. The home publishes one active physician ProfilePage. The complete 1,916-entity graph stays at `/graph.jsonld`, linked by type and bound to a SHA-256 digest. The focused pages retain their own structured data.

The full article is compiled before the public selection is substituted. Its signature, extraction ranges, page owners and search records share that source. The Reader loads the fingerprinted article only on request or when restoring an explicitly expanded entry. Search loads its own index. With scripting disabled the same controls lead to the native topic directory. The public home and the expanded reader use distinct state even at the same path.

The reference at `9035e13e` delivered a second, inactive graph script and the entire guide in the home. Its historical parser and frozen source remain testable. Current validation rejects that delivery format because it duplicates machine resources and exceeds the HTML budget. The physician approval receipt applies only to the recorded annotations and evidence. The new public introduction and navigation have no new medical approval or review date.

For a local comparison of this candidate, use Node 22.19.0 and npm 11.19.1 in a clean checkout at the actual commit. Keep the historical archive pin for the build and the source-dependent tests.

```sh
unset RELEASE_PLAN_PATH PREPARE_RESERVED_DOI ENTITY_ENRICHMENT_PREVIEW ENTITY_ENRICHMENT_REVIEWED
export ARCHIVE_SOURCE_COMMIT=eafb138d596a91504ed0af66e2557f52848e36b6
npm ci
npm run build:entity-reviewed
node --test --test-concurrency=1 tests/*.test.mjs
python3 tests/active-home-canonical-projection.test.py dist
python3 tests/validate_canonical_invariants.py dist
python3 tests/reader-browser-regression.py --dist dist
python3 tests/reader-bfcache-regression.py --dist dist
python3 .github/scripts/source_freeze.py check --revision 9035e13ef4ad91a5691bd1b389da0e6b2eb4eafa
```

Browser tests use Playwright and a media-capable Chromium. Set `PLAYWRIGHT_CHROMIUM_EXECUTABLE` if needed. The last command checks the historical application tree. The candidate has its own tree and must be reviewed separately. A local build makes no claim about deployed bytes, CDN behavior, indexing or third-party recognition. Consult the live release provenance and separate publication controls before any future deployment.

## Source checkpoint

Read the selected Dataset/source version, archive packaging version and exact DOI from the approved release plan’s `policy.currentArchive` fields. The protected positioning corpus has its own version, recorded in `positioningCorpusRelease`. The application checkpoint and its separate management/build child are recorded in [source freeze](docs/source-freeze.md); release builds use the exact reviewed management tag and external plan. A default-branch merge is not relabelled as that build source. Earlier frozen and archive refs retain their original contents.

A source tag identifies repository contents. Platform publication and execution receipts establish live availability. See the [coordinated release contract](docs/coordinated-release-plan.md), [historical maintenance and recovery](docs/maintenance-release.md) and [DOI policy](docs/doi-policy.md) for the separate source, collection, snapshot and provider-version roles.

## Separate reserved-edition build

Use the Node version in `.nvmrc`, the committed npm lockfile and the exact reviewed management checkout selected by the real reserved-edition plan:

```sh
npm ci
unset ARCHIVE_SOURCE_COMMIT
export RELEASE_PLAN_PATH=/absolute/path/to/approved-release-plan.json
python3 .github/scripts/release_plan.py --check-checkout
PREPARE_RESERVED_DOI="$(python3 -c 'import json, os; print(json.load(open(os.environ["RELEASE_PLAN_PATH"]))["reservation"]["reservedRecord"])')"
export PREPARE_RESERVED_DOI
npm run build
```

The output is generated under `dist/`; it is not committed. The plan validates the real DOI, C/M lineage, exact source/tool inventory and measured counts. Never inherit a previous archive's source pin into a new reserved edition. After publication, maintenance uses the published edition's reviewed `published-maintenance` plan and its recorded source pin, with preparing mode empty. The old scientific source remains historical provenance. Publication workflows are manual `workflow_dispatch` operations; see the release contract for their ordered validation and recovery.
