# Editing the published site

Edit the final website in `dist/`. It is the sole authoring and deployment directory. Maintain its HTML, RDF, machine-readable documents, Reader data, assets, runtime Worker, routing and header policies together. Earlier commits retain the retired Astro generator. Running it against the working copy would overwrite direct edits.

## Project priority

Maximize the ability of search systems to discover and accurately attribute Dr. Saeed Ghezelbash’s clinical work, publishing, practice and other documented properties. Treat specific markup formats as implementation options. Pursue the highest-value supported improvement to the delivered site and investigate better options when an earlier technique limits that outcome.

Use the same physician ID from the home profile, biography, clinical bylines, review credits, research and verified services. Represent the separately identified office as the physician’s own place of practice. Preserve the reciprocal ownership links. For clinical services, distinguish the physician who provides care from the location or online channel that delivers access. Keep the two entities’ external identifiers separate. Verify relationships in the individual page, the guide, the Reader and the full edition. Record measured changes in crawl coverage and attribution separately from any observed effect on Google rankings or panels.

## How to decide whether a change is valid

1. **Correctness.** Verify the physician's identity separately from the practice. Preserve clinical scope, evidence, attribution, licensing, archive identity, reader behavior, local links and integrity of delivered bytes. Require support before claiming a treatment, credential, affiliation or review. Never infer an offer from an educational mention or infer an employer from practice ownership.
2. **Quality measurements.** Report changes in discoverability, structured data coverage, size, retrieval and attribution. Explain regressions. More nodes, scripts, pages, words or mentions alone do not establish an improvement.
3. **Change-specific checks.** Express each requested outcome and the relevant regressions as tests. Keep all visible text, including labels, disclosures, search results and interactive states, unchanged unless the user explicitly requests an edit. In that case verify the authorized differences and compare unaffected content. Add a route or change the representation when justified. Use a strict inventory comparison only for a task requiring identical routes.
4. **Historical evidence.** Keep prior hashes, counts, archive versions and one-off assertions as evidence. Bind a release to the reviewed bytes once. Do not freeze those bytes, filenames, script identifiers or counts across subsequent development.

A failing check is evidence to investigate. Identify its purpose. If valid behavior is rejected, show a reproducible positive example and a related bad example. Revise the rule or format adapter and run both cases. Retain the protection against the bad example. A stale rule must not veto a sound improvement, and weakening a test to conceal a regression is unacceptable.

## Before submitting

- Start with the current branch tip. Check for concurrent changes. Never regenerate the site from another source.
- Maintain related local representations in one reviewed change. Check the home profile, complete graph, CSV, Turtle, provenance, Reader, service lists and evidence where relevant. Keep an existing physician approval attached only to material it covers. A changed attested answer requires new evidence of approval or removal of the affected review claim.
- Inspect `python tools/seal.py dist` before refreshing derived measurements. Review the diff after `--write`. Update asset fingerprints, inbound references, SRI, Worker bindings, headers and routes explicitly when those relationships change.
- Run `python tools/validate.py` and the browser checks in README. For homepage or graph changes also run `python tools/check_home_fetch.py dist --headers 50000` and review margins. Use a pre-change checkout to compare visible output. Report actual runs, gaps, failed cases and remaining tradeoffs. Do not treat consistency checks as independent medical verification.
- Keep test fixtures, credentials, reports and evidence outside `dist/`. CI verifies the checkout in place. Neither tests nor CI may rewrite the payload.
- Website edits and external dataset publications are separate operations. Preserve real DOI bindings and historic attribution. Get explicit authorization before production publication or external platform changes.
