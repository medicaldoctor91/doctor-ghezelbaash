# Verified gzip and Brotli delivery

CSV and NDJSON have explicit, lossless encoded derivatives. The distribution remains the authoring source: the compiler reads the three registered CSV/NDJSON resources, never changes their content, and writes six fingerprinted binary assets plus their Worker bindings. There is no MIME substitution or change to the canonical resource URLs.

## Maintenance

After an intentional edit to a registered CSV/NDJSON source:

```sh
python tools/precompress.py dist --write
python tools/precompress.py dist
python tools/seal.py dist --write
python tools/validate.py
```

`precompress.py` is an explicit derivative compiler. It uses Node's built-in gzip level 9/memLevel 9 and Brotli quality 11/text mode/window 22, and reports the Node/zlib/Brotli versions. Encoder versions can produce different valid bytes; stored derivatives are verified by decompression, rather than requiring future toolchains to reproduce an older encoder's output.

Each binding contains the source SHA-256, encoded SHA-256, encoded length and fingerprinted asset path. Both sealing and dependency validation decompress each stored derivative and compare it with the exact source bytes. Sealing refuses a stale source binding. Even manually replacing all source hashes cannot make stale compressed content valid. Recompilation is explicit; unrelated assets are not removed.

## Runtime contract

| Request or condition | Response |
| --- | --- |
| Known, accepted gzip/Brotli, valid derivative | The exact compiled bytes, original CSV/NDJSON MIME, matching encoded Content-Digest and Content-Length, and a distinct weak variant ETag |
| Missing, corrupt or unavailable derivative | Verified source bytes compressed by the native runtime; a different native ETag and no uncomputed encoded length/digest |
| HEAD | Selects the same available representation and validator as GET, including fallback; sends no body or message digest |
| Conditional read | Selects the representation before evaluating preconditions; 304 does not relabel old cached bytes with a new Content-Encoding |
| Permitted byte range | Original identity bytes, strong identity validator and digest of the returned slice; a weak encoded If-Range tag cannot authorize identity offsets |
| Plain identity range without preconditions | Loads only the identity object, avoiding a needless derivative fetch |
| Known preference accepts only unavailable codings, identity excluded | 406 with no body, encoding, range or digest; the CSV/NDJSON gzip/Brotli capability does not imply zstd/deflate support |
| Known preference accepts only unavailable codings, identity permitted | Verified identity bytes, strong source validator and exact message digest; permitted ranges remain available |
| Ambiguous Cloudflare original Accept-Encoding | Retains the existing conservative behavior; it never forces gzip/Brotli solely from the rewritten header |

The Worker verifies the encoded hash and length before a cold transfer. Its encoded cache uses a separate digest-keyed namespace and stores opaque bytes without Content-Encoding. The identity cache remains separate. Full encoded reads can avoid fetching/hashing the larger identity file; a later identity range loads the verified source. Warm cache hits trust only previously verified objects with consistent status, ETag, length, encoding and range metadata.

For a compressed response, `Content-Digest` describes the encoded message content, as in [RFC 9530](https://www.rfc-editor.org/rfc/rfc9530.html#section-2). Verify it before automatic decompression. A client that only exposes decoded bytes can compare those bytes with the source SHA-256 in the integrity manifest instead. A permitted identity range has its own digest for the returned slice; that value is not the full source-file digest.

The helper assets have their own binary MIME, immutable cache policy and noindex rule. Their headers do not leak onto the canonical source response. Canonical noindex/index, CORS and cache policies still come from the source route. Unchanged media, fonts and other resource types retain their existing handling.

## Measurements and limits

The six compiled assets add 4,441,183 bytes to this revision. CSV gzip/Brotli sizes are 1,406,627 / 1,128,778 bytes; clinical JSONL sizes are 1,109,576 / 764,689 bytes; the small enrichment JSONL sizes are 18,746 / 12,767 bytes. All six decompress to their unmodified registered source SHA-256 values.

This exchanges extra release storage, compilation time and separate cache objects for deterministic, smaller gzip/Brotli representations. Runtime compression is avoided on valid prepared transfers, but hash verification and cache operations still consume work. Cloudflare billed CPU and end-user latency have not been measured. Live transfer size and digest claims require a raw-byte check of the actual preview; local codec or workerd results alone do not prove downstream behavior.

The inherited ingress limitation is documented separately in [HTTP platform limitations](http-platform-limitations.md). Precompiled bytes do not restore Accept-Encoding exclusions that were lost before the Worker received the request.

A continuation review found a separate application defect: `zstd, identity;q=0` was treated as transformable for CSV/NDJSON even though neither the compiled variants nor the native fallback supplies zstd. The request could therefore receive excluded identity bytes. Capability-aware selection now returns 406 for that preserved preference and still returns identity when it is allowed. Regression cases cover GET, HEAD, ranges, explicit gzip/Brotli exclusions and successful identity fallback. This fixes the application decision for known input; it does not resolve the upstream loss of preference information described above. The distinction follows [RFC 9110 §12.5.3](https://www.rfc-editor.org/rfc/rfc9110.html#section-12.5.3).

## Change-specific verification

The ordinary validation suite includes Worker behavior and derivative corruption/stale-binding tests. Optional native runtime checks require Miniflare and use its real workerd HTTP output:

```sh
MINIFLARE_MODULE=/absolute/path/to/miniflare/dist/src/index.js node tests/worker_wire.mjs dist wire.json
MINIFLARE_MODULE=/absolute/path/to/miniflare/dist/src/index.js node tests/worker_encoding_faults.mjs dist faults.json
```

The wire suite covers exact raw bytes, decode integrity, message digests, GET/HEAD, validators, ranges, and separate identity/encoded caches. The fault suite exercises missing/corrupt derivatives, coherent native fallback, invalid source rejection, and inconsistent cached metadata. Neither suite verifies Cloudflare ingress preservation or billing.

Primary API references: [Cloudflare Response encodeBody](https://developers.cloudflare.com/workers/runtime-apis/response/), [Cloudflare Cache API](https://developers.cloudflare.com/workers/runtime-apis/cache/), and [Node 24 zlib](https://nodejs.org/docs/latest-v24.x/api/zlib.html).
