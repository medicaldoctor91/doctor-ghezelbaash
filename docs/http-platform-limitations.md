# HTTP platform observations, 13 December 2026

This note separates delivered application behavior from behavior introduced before the Worker receives a request. It supplements the executed release review; it does not certify every possible HTTP exchange.

## H01: observed ambiguity and an isolated earlier-stage capture

The application's negotiation contract distinguishes an absent or empty `Accept-Encoding` from an explicit exclusion of every available representation. It also distinguishes a range request that permits identity bytes from one containing `identity;q=0`. [RFC 9110 §12.5.3](https://www.rfc-editor.org/rfc/rfc9110.html#section-12.5.3) describes these distinctions. The local Worker tests exercise the parser with the actual field values.

On the tested public ingress, different original values reached the application as the same encoding inputs. An isolated module with no bindings, outgoing fetches, logging, or site payload returned only the relevant encoding fields and property names. The same 1,472-byte module, SHA256 `db818608b646e0eb1a90925ccdf54df533eb8056c3da606e3a45c62940218a18`, was deployed to:

| Ingress | Compatibility date | Diagnostic version |
| --- | --- | --- |
| Direct `workers.dev` | 2026-08-09 | `b98533f57fce4fecbfef34dba617fe57` |
| Pages preview | 2026-08-09 | `44f9ce84-d801-400e-b1e3-688c65e6f472` |
| Direct `workers.dev` | 2026-12-13 | `74a2a8a1405d4f66886cd69bea81d2dd` |

Each matrix contained 16 request cases. An initial direct-worker `zstd` response required a corrected diagnostic decoder; both the initial failure and corrected capture are retained. The corrected request completed before the compatibility-date update. The application was not changed to conceal that harness error.

Selected results were identical across all three matrices:

| Sent by client | `request.headers.get('Accept-Encoding')` | `request.cf.clientAcceptEncoding` |
| --- | --- | --- |
| Header omitted | `gzip, br` | property absent |
| Explicit empty field | `gzip, br` | property absent |
| `*;q=0` | `gzip, br` | property absent |
| `identity;q=0` | `gzip, br` | property absent |
| `gzip` | `gzip, br` | `gzip` |
| `gzip, identity;q=0` | `gzip, br` | `gzip` |
| `gzip;q=0.25, br;q=0.75` | `gzip, br` | `gzip, br` |
| `gzip;q=0.75, br;q=0.25` | `gzip, br` | `gzip, br` |
| `gzip;q=0, br;q=1` | `gzip, br` | `br` |

This is not a claim that every exclusion is lost: the last row retained the exclusion of gzip. The specific lost distinctions are the ones relevant to the outstanding cases. Cloning the Request preserved the same values. A client-supplied forwarding header remained client-controlled and was not treated as authoritative.

An independent hosted Python run sent an empty field and `*;q=0` to the current-date direct Worker. Both produced the same encoding inputs. Independent HTTP echo controls retained the two original values. This corroborates the local sender captures; it is not merely a local test fixture reproducing its own parser assumptions.

### Consequence and remaining route to correction

A parser supplied only the two observed encoding fields cannot reconstruct the lost distinction between an explicitly empty field and `*;q=0`. Rejecting every request with an absent `clientAcceptEncoding` would also reject ordinary requests. Trusting a caller's `X-Original-Accept-Encoding` would not repair the missing provenance. Neither workaround is used.

Changing only the compatibility date or switching from Pages to a direct Worker did not resolve this in the tested deployments. This does **not** prove that every Cloudflare architecture has the same limitation.

The next experiment captured the value at a zone stage on a separate test hostname. [Request Header Transform Rules](https://developers.cloudflare.com/rules/transform/request-header-modification/) can set custom request headers from expressions; the documented [request header field](https://developers.cloudflare.com/ruleset-engine/rules-language/fields/reference/http.request.headers/) retains values and repeated-field order. Results and the narrowly scoped application adapter are described below. This does not change what the earlier `pages.dev` and `workers.dev` tests observed.

The earlier diagnostic Worker and Pages deployment were deleted after their captures completed. Their records, the executable diagnostic, outgoing header captures, raw responses, hosted controls and cleanup receipt are in the dated evidence archive under `worker/ingress-fixture/`. A prior report on [workerd issue 5289](https://github.com/cloudflare/workerd/issues/5289) is relevant background, not independent proof of this site's exact cases. The documented [Vary/Respect Strong ETags forwarding behavior](https://developers.cloudflare.com/cache/concepts/vary/) concerns origin forwarding; it does not establish preservation of the incoming Worker field.

### Separate originless diagnostic, 13 December 2026

The exact hostname `encoding-lab-20261213.ghezelbaash.ir` received three ordered Request Header Transform Rules. They initialize capture state to invalid and remove client-supplied value/count headers, then distinguish absence from presence only when the header map is complete. A present value is the ordered comma join of all Accept-Encoding field values, encoded using padded Base64 and prefixed with `v1:`. The prefix preserves an empty value because an empty dynamic rewrite otherwise removes its target header. Known upstream Worker requests are not promoted to valid capture. The stored envelope is limited to 8192 decoded bytes.

An originless Worker, SHA256 `ef5344e7b6d6e88fdfb188c18b52ea88818732d07eb4802cbd156312cb76264c`, returned the capture alongside the two existing Worker encoding inputs. Sixteen literal HTTP/1.1 GET requests were executed through the configured HTTPS proxy with certificate verification. The receipt records the exact ordered bytes submitted after the TLS connection; it does not claim to bypass every intermediary.

For both omitted Accept-Encoding and `*;q=0`, the Worker-visible header was still `gzip, br` and `cf.clientAcceptEncoding` was null. The separate capture correctly distinguished absence from `*;q=0`. It also preserved an explicit empty field, `identity;q=0`, `gzip, identity;q=0`, opposite gzip/br q weights, and `zstd, identity;q=0`. Both spoofing cases passed, including duplicate mixed-case state/value/count headers with Accept-Encoding absent.

The **original strict results remain 13 passes and 3 failures**:

| Case | Original exact expectation | Observation |
| --- | --- | --- |
| Two coding field lines | Count 2, ordered combined value | Count 1, same combined value |
| Empty field followed by gzip | Count 2, value `,gzip` | Count 1, value `gzip` |
| Repeated gzip preferences | Count 2, ordered combined value | Count 1, same combined value |

Separately, [RFC 9110 §5.3](https://www.rfc-editor.org/rfc/rfc9110.html#section-5.3) permits ordered comma combination of list-valued field lines, while [§5.6.1.2](https://www.rfc-editor.org/rfc/rfc9110.html#section-5.6.1.2) requires recipients to ignore a reasonable number of empty list members. These rules justify treating the observed combination and empty-member removal as equivalent for the tested Accept-Encoding member lists. All 16 observations retained presence state and ordered nonempty coding/q members. That semantic result does not relabel the three strict failures or establish every possible input. Evidence is in `live-standard-decisive-pair.json`, `live-standard-remaining.json`, and `live-standard-summary.json` in the follow-up capture archive.

### Application adapter and remaining verification boundary

The adapter accepts this envelope **only** at the exact configured hostname. A valid capture takes precedence for registered-resource negotiation and the unconditional HEAD used to restore HTML 304 metadata. Observed absence and an explicit empty field both select identity, which is an allowed choice for absence under [RFC 9110 §12.5.3](https://www.rfc-editor.org/rfc/rfc9110.html#section-12.5.3). Missing, malformed, inconsistent-count, oversized, or noncanonical capture retains the existing platform fallback; it is not treated as an authoritative empty field or a new reason to reject the request. The existing duplicate-coding policy is unchanged.

The header names are not credentials. Trust depends on the exact hostname's reviewed overwrite rules and its ingress configuration. The code ignores well-formed forged captures on production, `pages.dev`, and other hostnames. Internal Worker forwarding paths and service bindings must not be added as an unreviewed alternative ingress. The adapter does not claim an authenticated cross-origin relay.

The exact-host `_headers` block covers assets outside `_routes.json`; the Worker applies `noindex, nofollow, noarchive` to its generated responses, ASSETS passthroughs, redirects, and errors. Production header policy and `_routes.json` are unchanged. Native tests verify that adding these directives preserves manual gzip/br bytes and automatic compression fallback. Provider execution of hostname-specific headers on excluded assets and redirects still requires live verification.

Originless capture success is a gate for the next experiment, not proof of application delivery. After the hostname is bound to the actual experimental Pages branch, verify its exact manifest before and after the HTTP checks. Keep the original 406 expectations, identity-excluded full-response expectation, opposite q preferences, digest/length/decode identity, HEAD, conditional, Range, and excluded-route indexing checks. A failure or ambiguous capture must remain visible in that report. The earlier `16362eda.pages.dev` result is not retroactively fixed by this hostname-specific path.

Local checks for the adapter include `node --test tests/worker.test.mjs` and the native runtime fault harness with `--capture-host`. The latter reuses the existing intact/missing/corrupt/source-mismatch cases with simulated captured preferences and a rewritten Worker-visible Accept-Encoding; it does not simulate or certify the external Transform Rules themselves.

## Python User-Agent: a host-configuration difference

The existing canonical-domain request-header transform was inspected without modification. For `GET`/`HEAD` requests on `ghezelbaash.ir` and `www.ghezelbaash.ir`, excluding `/cdn-cgi/`, it changes a `Python-urllib/` User-Agent to `Ghezelbaash-Public-Data-Relay/1.0` and preserves the original in a separate header. Its host condition does not cover `pages.dev` previews.

On the same reviewed preview, `Python-urllib/3.12` received HTTP 403 with error 1010; the exact relay User-Agent received HTTP 200 and the expected manifest SHA256 `608fb606e300590eac4e55c2bacaf51322d1a75d1fcf82b212aee0866a1a8fc7`. This supports the host-configuration explanation. It is not a claim that the default Python User-Agent now works on a `pages.dev` hostname. No protection was disabled and no new relay rule was added.

Evidence: `discovery/existing-python-user-agent-transform.json` and `worker/ua-control.json` in the dated archive. [Cloudflare's 1010 documentation](https://developers.cloudflare.com/support/troubleshooting/http-status-codes/cloudflare-1xxx-errors/error-1010/) describes the platform error; the inspected rule and actual probes establish the difference here.

## Ambient-light policy: retain the explicit denial

The observed unsupported-feature console warning does not establish that the policy token is obsolete. The [26 October 2026 Ambient Light Sensor editor's draft, §4](https://w3c.github.io/ambient-light/#model) still identifies `ambient-light-sensor` as a policy-controlled feature with a default allowlist of `self`. This is a working draft, not a claim of universal browser support.

Removing `ambient-light-sensor=()` merely to suppress a browser's warning would remove the explicit denial for implementations supporting that directive. The branch retains it. This remaining compatibility warning is reported separately from JavaScript exceptions, failed requests, or invalid HTML.
