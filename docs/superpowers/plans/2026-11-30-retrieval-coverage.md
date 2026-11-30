# Entity–Intent–Evidence enrichment: phase 0

Isolated retrieval coverage audit. Baseline main: `aaa5283133443e24a583b276bd6b52e9601b1111`; live release source: `2dc65c3ee8d0dfc58c77841f8a95f8d8fa952757`. Current canonical data is authoritative. Historical ZIP is architectural inspiration only.

Run unit tests: `node --test tests/retrieval-coverage.test.mjs`.

Audit a current fact map and query matrix from the same reviewed release:

```sh
node --input-type=module -e 'import fs from "node:fs"; import {auditRetrievalCoverage} from "./src/lib/retrieval-coverage.mjs"; const facts=JSON.parse(fs.readFileSync(process.argv[1],"utf8")); const rows=fs.readFileSync(process.argv[2],"utf8").split(/\r?\n/).filter(x=>x.trim()).map(JSON.parse); console.log(JSON.stringify(auditRetrievalCoverage(facts,rows),null,2));' dist/fact-map.json src/canonical/query-matrix.jsonl
```

Counts measure explicit links only, not the quality or truth of medical evidence. The existing source freeze and release-count contracts require a separately reviewed successor cohort before promotion of source changes.
