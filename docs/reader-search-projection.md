# Reader search: lossless delivery and bounded intent handling

This change preserves all 1,109 search records, 1,349 anchor destinations,
displayed texts, parent breadcrumbs, language tags, aliases, identity mappings
and the existing source signature. It changes the wire representation and the
interpretation of conversational practice/contact queries. It adds no service,
address, credential or clinical claim to the published pages.

## Wire format

`tools/search_projection.py` documents and validates schema 2. Each
`anchorGroups` item is `[localRoute, entries]`: a string ID means `route#id`,
while a one-item `[id]` means the bare route. A record row contains
`[anchorIndex, text, headingLevel, parentRowIndexes, language?, alias?]`.
Parent references point to earlier rows. An omitted/null language uses the
document language; an omitted alias is empty.

This removes repeated route prefixes, IDs and long parent-heading strings.
The independent Python decoder verifies every reconstructed input field before
the projection writer emits a file. Unknown source fields and unrepresentable
destinations fail explicitly, rather than being discarded.

The initial Reader validates the source signature, version, route dictionary
and every anchor. Fragment routing remains usable when the optional ranking
engine is unavailable. Only the engine expands and validates the text records,
parent indexes, languages, aliases and identity mappings before indexing.
Native fetch/SHA fingerprint checks, SRI, the shared loading promises, 15-second
timeouts, independent retries and the existing query cancellation rules remain.

For an explicit data edit, decode the current asset with `--decode --output`,
edit the expanded representation, and project it back with `--output`. Inspect
the round-trip receipt and the normal page/Reader checks. This format tool does
not generate website content, change HTML or rewrite the release seal.

## Intent boundaries

Contact handling recognizes communication and scheduling verbs after a title,
first-person residence/departure clauses, the documented local address, and
unqualified initial consultation requests. A patient's origin is removed only
from the location guard's matched occurrence; a later office-location clause
remains visible to that guard. Other names, explicit foreign practice/branch
locations, and unrelated consultation qualifiers retain negative controls.

An explicit unrelated consultation qualifier suppresses practice-record
promotion by both the shortcut and lexical fallback. Clinical educational
intents remain available. Specific visit preparation and follow-up outrank a
generic contact request: taking photographs before a visit is not booking it.
These rules are bounded Persian-language heuristics, not a general language
understanding guarantee.

## Measured bytes and validation

Gzip values use level 9, with no warming/prefetch. After local fingerprint/SRI
integration, the staged payload is:

| Resource | Production | Previous experimental `6706` | Preserved release `567` | Revised |
|---|---:|---:|---:|---:|
| Initial Reader | 22,331 | 34,552 | 22,705 | 21,574 |
| Deferred engine | — | — | 13,724 | 15,594 |
| Search JSON | 97,156 | 75,938 | 75,943 | 42,843 |
| Sum through first search | 119,487 | 110,490 | 112,372 | 80,011 |

The initial Reader reduction includes shorter source comments; a separate
receipt proves all non-comment code was unchanged by that edit. It is a
delivery-size improvement, not an algorithmic speed claim. The ranking engine
grows because of the decoder and intent safeguards. Latency must be measured
on the final integrated release; this byte table does not establish it.

The actual-browser 801-query matrix was rerun at desktop and mobile widths.
Its 463 Reader queries retain 458 correct first-page results; the 171 section
queries are a subset, not additional unique queries. Practice results are
224/268 positives and 0/70 forbidden results, with zero new losses against
`567` or `6706`. The retained single production-baseline migraine oracle loss
is not erased: its new target is a directly relevant published section, while
the historical fixture accepts only two broader pages.

Additional executed checks include 22 Node tests, 25 Python page/projection
tests, all 74 static HTML pages, exact JS decoding against the original entire
search JSON, 27 malformed wire mutations, and 34 browser mutation cases.
The full matrix's earlier photograph-preparation regression was fixed and its
failed and corrected receipts retained. The initial browser mutation harness
assumed object rows; its schema adapter now corrupts the actual text field in
either format while preserving the same fingerprint rejection test.

H1–H4 are development/regression fixtures after their labels informed changes.
Preserve their original independent first-pass results and report subsequent
runs as development results. Do not claim they remain unseen evaluations or
that authored query fixtures demonstrate real traffic or Google ranking gains.

## Integration ownership

This scoped commit deliberately leaves the edited assets at their incoming
filenames. The release integrator must run `tools/pin_reader_search.py --write`,
then refresh the initial Reader/search/guide names, inbound references and SRI,
integrate other agents' changes, seal, and validate the final bytes. No homepage
metadata, Worker, production deployment or remote branch is changed here.

Evidence for this round is under `round2-evidence/reader`: `node-v6.log`,
`python-projection-final.log`, `pages-final.log`, `projection-final.json`,
`comment-simplification.json`, `mutation-v6.log`, `all-query-results-v6.json`,
and the four `h*-development-v6.json` receipts. Final release validation and
controlled performance measurements are separate integration gates.

## Continuation review: explicit consultation subjects

An independent review of the recovered integrated tree (`8fe7d7c`) reproduced
an inherited gap: a query such as `مشاوره اولیه درباره چشم پزشکی` could still
promote the clinic contact page. The qualifier check stopped at a connector
such as `درباره` or `در زمینه`, leaving the actual subject unchecked.

The guard now skips explicit topic connectors before applying the existing
subject boundary. Three supported contact cases, five unrelated-subject cases
and a clinical warning query exercise the distinction. The latter still reaches
its authored educational section. The complete 801-query comparison through
the shipped pure ranking API retains every earlier result list exactly; this
Node comparison does not claim to execute browser rendering. The Reader suite
now has 23 passing tests, including exact expansion against all original search
data and the existing malformed-input cases.

The recovered byte table above remains historical evidence. This follow-up
adds 285 raw bytes and 88 gzip9 bytes to the deferred engine; initial Reader
gzip9 and search JSON sizes are unchanged. Total gzip9 through first search is
80,099 bytes. The engine fingerprint, Reader SRI binding, 72 HTML references and
release manifest are refreshed together. No search records, visible page text,
scientific data or Worker logic change in this follow-up.
