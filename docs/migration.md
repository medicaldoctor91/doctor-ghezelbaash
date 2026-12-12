# Direct distribution migration · 2026-12-12

## Review trail

- [Prior repository](https://github.com/medicaldoctor91/doctor-ghezelbaash/tree/514411ea70f5c0530be53ae7deb0f8d281f05a3f) retains the generator, archived workflows, scientific tooling and prior tests. Its application build was pinned to `9035e13ef4ad91a5691bd1b389da0e6b2eb4eafa`.
- [Exact import](https://github.com/medicaldoctor91/doctor-ghezelbaash/commit/12eeae102e7668550f5928b9a4dee3d35d6f224f) contains the captured payload from Pages deployment `9d6b775e-136e-43d8-9602-669be0464d83`. The 185 public files and four verified control files match the release manifest. See [baseline](../BASELINE.json) and the [original release log](https://github.com/medicaldoctor91/doctor-ghezelbaash/actions/runs/48882683126/job/150328109652).
- [Nine-file correction](https://github.com/medicaldoctor91/doctor-ghezelbaash/commit/6e47e5a744230e9ea51d994b24d249050a7ff5f5) leaves 180 of 189 files byte-identical, including all 74 HTML files. It adds 5,327 bytes across the payload. The graph and dataset edition are unchanged. The pre-build SBOM describes the captured upstream build, as recorded in the new provenance.
- The four VideoObject identifiers have exact graph rewrites and response metadata. The watch pages and media stay distinct. Two obsolete source pointers in Data Package now bind to the respective scientific records in the existing DOI policy. DCAT, Data Package, Croissant, Worker and manifest measurements follow the edited bytes.

## Why the rules changed

The former [source freeze](https://github.com/medicaldoctor91/doctor-ghezelbaash/blob/514411ea70f5c0530be53ae7deb0f8d281f05a3f/.github/scripts/source_freeze.py) pinned the old tree. The [breadcrumb gate](https://github.com/medicaldoctor91/doctor-ghezelbaash/blob/514411ea70f5c0530be53ae7deb0f8d281f05a3f/tests/breadcrumb-dist-first-gate.py) checked the scope of that particular repair. Neither governs the content of a subsequent site revision. Past source tests remain available for investigation. This migration does not claim one-for-one replacement of every historical test.

| Controlled test on copies of the same data | Captured shapes | Direct shapes |
| --- | --- | --- |
| Original data | Pass | Pass |
| Add a linked synthetic service and offer, updating catalog and delivery edges | Reject at the old 113/124 ceilings | Pass |
| Exchange two offers' targets without changing the counts | Pass | Reject missing reciprocal links |

The operational shapes in `shapes.ttl` retain identity and medical safeguards and distinguish unrelated entities. Historical authority quantities are measured separately. Multiple independent sources are still required for corroboration. The original scientific graph also contains versioned shape descriptions. Those are preserved for provenance. Pass the operational file explicitly when validating this edition. Do not union different policy versions into one set of executable shapes.

To reproduce the comparison in a full clone, use a new directory outside this repository.

```sh
git worktree add --detach ../capture 12eeae102e7668550f5928b9a4dee3d35d6f224f
python tools/verify_dist.py ../capture/dist --expected-manifest-sha256 e17975cdbfa072339b0efd7feb968c8fff62a4fecefa276d0b3a62a9b702668c
python tools/compare_shapes.py ../capture/dist dist
python tools/quality.py dist --previous ../capture/dist
```

## Publication remains separate

These workflows have read-only repository permissions and no deployment step. A merge alone cannot retire deployment credentials on historical branches. Before cutover, inspect and gate the prior Pages build settings and publication branches, including `codex/clinical-authority-graph-1-3-6`, `codex/graph-only-service-enrichment-1-3-6` and `codex/homepage-jsonld-coverage-production-20261211`. Preserve the old releases for recovery. Do not run their historical deployment jobs as part of routine editing.

For an authorized release, validate a clean checkout of the exact reviewed Git revision. Record its SHA and manifest SHA-256 outside the payload. Use `python tools/validate.py --expected-manifest-sha256 "$REVIEWED_MANIFEST_SHA256"` against that approved digest. Upload only the checked directory to a separate Pages preview without a build. Verify the served manifest and every public file, redirects and graph alias status, JSON-LD media types, canonical headers, preview noindex, Reader interaction, video ranges and conditional responses. Preserve a receipt binding both hashes to the deployment. Only promote those same bytes after approval. Recheck production and keep the last verified Pages deployment available for rollback.

Local checks cannot prove external medical facts, establish the authenticity of a physician's approval, verify an external archive remotely or guarantee search rankings.

## Separate Reader compatibility review

The Reader used to require one specific ID for a single active script and another for the separate machine graph. That assumption was enforced in both HTML fetches and deferred metadata loading. The follow-up preserves active profile identity and rejects conflicting primary subjects while supporting multiple script blocks, renamed IDs and split declarations. It retains the current machine graph and Reader version checks. It is a compact Schema.org consumer, not a general JSON-LD processor.

The only HTML changes in this follow-up are the content-addressed Reader URL and SHA-384 in the 72 documents using it. The script grew from 80,704 to 83,254 bytes (812 more bytes with local gzip level 9). The previous inert ID remains an initial fast path. This is a compatibility change. There is no claim of faster loading.

In addition to the browser smoke test, run the following adapter-specific checks on the current wire format.

```sh
python tests/reader_mutation.py dist
python tests/reader_mutation.py ../capture/dist --observe
```

These checks inject fixtures into intercepted browser responses only. When the metadata protocol changes, carry over the behavior tests and revise or retire these specific fixtures. No fixture is deployed.
