# Authenticated route probe timings

The canary starts a temporary Xray client with the existing service identity and
performs two HTTPS requests through its SOCKS listener: a literal public IP and a
generic domain. Each response must pass the existing HTTP and exit-address
checks. A successful TLS handshake alone cannot mark a route healthy. Approved
country failover is reported separately as `effective_country` and
`failover_active`.

`route_probe_duration_ms` measures wall time for the complete two-request
scenario, including tunnel establishment, DNS as performed by the tunnel, TLS,
remote processing and response transfer. It excludes starting the temporary Xray
process. On a failed request it measures time until that failure.

For compatibility, successful observations retain `latency_ms` with exactly the
same value, plus `latency_measurement: authenticated_route_probe_duration`.
Existing route-selection consumers can continue reading that alias; new
consumers should use the named duration. Neither field is network ping/RTT.
`rtt_ms` is explicitly null because this probe does not measure network RTT.

`https_probes.literal_ip` and `https_probes.domain` contain numeric timings from
curl for each independent request:

| Field | Meaning |
| --- | --- |
| `tls_ready_after_ms` | Time from request start until target TLS is ready (`time_appconnect`), including prior tunnel setup |
| `first_byte_after_ms` | Time from request start until the first response byte (`time_starttransfer`) |
| `request_duration_ms` | Total request duration (`time_total`) |

The first two fields are cumulative milestones, not isolated stage durations.
The domain request's DNS is resolved through SOCKS; these timings cannot isolate
remote DNS time or VPN ingress RTT. Each request uses a fresh curl process, so
the second request is not a measurement of an already warm browser connection.

Missing, nonfinite, negative, out-of-order or excessively large timing metadata
produces null timing fields. It cannot turn a failed authenticated request into a
success. Bodies, stderr, credentials and arbitrary response fields are excluded
from timing receipts. The API accepts older receipts, labels their legacy value
as route probe duration, persists the named fields and exposes them in health
responses. Recovery alerts describe a route check duration explicitly.
