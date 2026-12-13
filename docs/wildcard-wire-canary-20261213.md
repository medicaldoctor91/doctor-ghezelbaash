# Wildcard Accept-Encoding: live canary and verified restoration

## Result

The single-line wildcard expansion was rejected after a bounded live comparison. Named gzip requests worked; equivalent wildcard requests received identity bodies despite `identity;q=0`. The precompiled CSV response also retained the gzip digest after its wire representation became identity. The validated final Worker was restored, and five subsequent public checks passed.

This is direct evidence for the exact custom-host delivery path and two resources tested. It does not establish that every Cloudflare configuration, compression algorithm or alternative architecture has the same limitation. The 406 guard is a current integrity-preserving limitation, not a demonstrated availability improvement.

## Intervention and binding

The only Worker change was:

```diff
- const q=preferences.get(coding)??(explicitOnly?0:preferences.get('*')??0);
+ const q=preferences.get(coding)??preferences.get('*')??0;
```

The existing identity-quality filter remained unchanged. `encodeBody: "manual"` for precompiled variants and `Cache-Control: no-transform` were already present; they were not added or removed for the probe. No clinical text, graph, Reader, routing rule or capture rule changed during this test.

| Binding | Canary | Restored final payload |
|---|---|---|
| Deployment | `c296ba54-eaae-422e-819f-f75b46028260` | `ac0791a2-1bcc-46f4-b285-4d24fbe500b9` |
| Worker SHA-256 | `fc06b72d644703292ae3a8e630d922a2f0455ba94ffc10e79bd73996e4aaecca` | `7dd841937ed5438b70891640efd7e4e8a3b2a1e6dc9ecf69a03f6d0d6531b300` |
| Manifest SHA-256 | `5783643afd3739c4361e00988fc660e988c3b814d00b4aecb0ad84ef0f042b26` | `02de75b93e9d1393d7bbaaa661daeb615b5dec96bcfceae42b1f0ba441a361b6` |

The tested hostname was `encoding-lab-20261213.ghezelbaash.ir`. Both deployments were explicitly marked dirty: published commit metadata `4759540bd1df1327a4c98e1ce52e6694aa022c97`, with integrated local payload based on `7e86f172083d133b485cab04cf1ad4ae0d5848ca`. These are not interchangeable claims of Git publication. Deployment API receipts and exact manifest/Worker hashes bind the tested bytes.

## Literal-wire results

Each control used `Accept-Encoding: gzip, identity;q=0`. Each wildcard request used `Accept-Encoding: br;q=0, *;q=1, identity;q=0`, so gzip was permitted and identity was excluded.

| Resource | Canary control | Canary wildcard | Restored control | Restored wildcard |
|---|---|---|---|---|
| `/entity-facts.csv` | 200 gzip; 1,406,627 bytes; correct source and digest | 200 identity; 6,468,324 bytes; forbidden coding and stale digest | 200 gzip; 1,406,627 bytes; correct source and digest | 406; zero bytes; no digest or encoding |
| `/graph.ttl` | 200 gzip; 347,245 bytes; correct source | 200 identity; 4,552,520 bytes; forbidden coding | 200 gzip; 347,245 bytes; correct source | 406; zero bytes; no digest or encoding |

`Cache-Control: no-transform` remained on all four canary resource responses. The CSV wildcard response retained an ETag naming the sealed gzip variant, but its `Content-Encoding` disappeared. Its actual body SHA-256 was `03385d9a253c602a98e61d1ff52c585110481cf59feb058d884a175e7f3cd6b6`, while its Content-Digest named `02a7275e1c45fa27ff21b4d3ee74c13485b89bd18f1518835d5dcb2e934b6bd3`.

The code path, selected variant ETag and exact transferred bodies support a delivery-boundary transformation after the Worker's representation selection. The probes do not identify an internal Cloudflare service responsible for that transformation. The runtime-compressed TTL result shows that removing the digest alone would not fix the forbidden identity delivery.

## Verification and scope

The canary used the existing `compare_http.py` verified-TLS transport, with automatic Accept-Encoding injection and automatic decompression disabled. Decompression occurred only after saving and hashing wire bytes, to compare the decoded source with the sealed local file. All four saved canary bodies were independently rehashed against the receipt.

There were six canary requests: four resource GETs plus live manifest GETs before and after. Both live manifest hashes matched the canary binding. Restoration used five requests: the restored live manifest followed by the same four resource cases. All five restoration checks passed. Local Worker and manifest hashes remained unchanged throughout each verification. Restored refusals had `Cache-Control: no-store` and no Content-Encoding, Content-Digest or Content-Range.

The probe did not measure user latency, establish cache coldness, test every POP, or examine every wildcard/codec combination. The prepared test patch was not applied to the repository. The failed canary was not retained as the final payload.

## Evidence files

- `wildcard-canary-preparation.json`: exact one-line replacement and source/canary hashes.
- `wildcard-canary-deployment-receipt.json`: canary deployment response.
- `wildcard-canary-live.json`: four resource results and both live manifest bindings.
- `wildcard-canary-live-wire/`: saved canary wire bodies and manifest copies.
- `wildcard-canary-restoration-deployment.json`: restoration deployment response.
- `wildcard-restoration-live.json`: five successful public restoration checks.
- `wildcard-restoration-live-wire/`: saved restoration wire bodies.

Historical `fd1189a6` receipts inspected before this experiment covered `*;q=0`, not positive wildcard delivery. They were not used as proof of the now-observed positive-wildcard failure.
