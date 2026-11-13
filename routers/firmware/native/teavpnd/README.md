# teavpnd: first native worker

This migration moves the existing VPN reachability probe from Python to C. The
ucode controller remains the only scheduler. Authentication, device policies,
network mutations and their rollback, subscription requests, Xray configuration,
and the independent nft lease deadline retain their existing implementations.
Python is still required by those handlers and must remain in the image.

`teavpnd --daemon` registers `teavpn.native` on the local ubus. Its `capabilities`
method reports protocol `1`, and its `probe` method takes one `workerId`. The
daemon defers the response until its native child finishes and admits only one
child at a time. It performs no periodic polling. No rpcd HTTP ACL is supplied
for this object; it is an internal root management interface, not a browser API.

`teavpnd --call-probe --worker-id ID` checks the daemon protocol, then waits for
the probe's exit code. `teavpnd --probe --worker-id ID` runs the same worker
directly, which also permits comparison of native and Python memory peaks.
`TEAVPN_WORKER_ID` is accepted when the CLI does not supply an ID. IDs must contain
1–192 ASCII letters, digits, `:`, `.`, `_`, or `-`. A child writes the same
`worker-result.json` schema used by the existing controller and never prints
credentials, configuration, the remote response body, or exception details.

The shared nonblocking `worker.lock` excludes an old Python or C worker. The
shared `state.lock` protects state snapshots and final writes. All output is
atomically renamed with mode `0600` in the root-only runtime directory. The
native worker has a 55-second process deadline. Its existing curl HTTPS request
uses remote SOCKS DNS, TLS verification, a 6-second request deadline, and an
8-second native kill/reap deadline. It accepts only a successful HTTP 204.
Configuration, lease, subscription and runtime generation are checked again
after the request. A stale response cannot claim VPN connectivity. An unknown
ubus state or a failed HTTP check does not restart Xray; a positively absent
Xray process only requests the existing apply task.

The daemon publishes `/tmp/teavpn/native-ready.json` with its PID and protocol,
and removes its own marker during graceful shutdown. Bus loss terminates the
daemon so procd can restart it. Worker children request a kernel parent-death
signal; the curl child does likewise. Abrupt parent termination cannot leave a
curl child running indefinitely. The kernel nft lease remains independent of
all these processes.

Exit codes:

| Code | Meaning |
| --- | --- |
| `0` | A worker result was written, including an observed offline result |
| `64` | Invalid command or worker ID |
| `69` | Transport failed after a probe may have been dispatched; do not start a duplicate fallback |
| `75` | Another native or Python worker is active |
| `77` | Root privileges are required |
| `78` | Native object is unavailable or incompatible before dispatch; Python fallback is safe |
| `124` | Deadline expired; no successful result is assumed |

## Build

Use the pinned OpenWrt **25.12.6**, `mediatek/filogic`,
`aarch64_cortex-a53` musl SDK or matching source build. ImageBuilder alone does
not contain a target C compiler. Copy this directory to `package/teavpnd` and
run `make package/teavpnd/compile V=s`. The OpenWrt package links shared
`libubus`, `libubox`, `libblobmsg-json`, and `libjson-c`; it introduces no TLS
library or replacement HTTP server. uhttpd, rpcd, curl and Xray remain their
existing packages. CMake also supports a standard SDK toolchain file.

## Validate policy without touching a router

`tests/policy_fixture.c` links only `policy.c` and json-c. It reads a bounded
JSON array on stdin and returns policy decisions. It cannot access ubus, curl,
production state paths, or credentials. CMake builds it when `BUILD_TESTING=ON`.
Run `tests/test_policy.py` with `TEAVPND_POLICY_FIXTURE` set to a locally runnable
fixture executable to compare C decisions with the actual Python worker.

For a target-only fixture executable, use `--emit-fixtures` to prepare the
synthetic JSON batch, execute that fixture on the target, and pass its response
to `tests/test_policy.py --check-output FILE`. The batch covers expiry,
revocation, pairing, bounded leases, late requests after configuration changes,
clock offsets, invalid dates and worker IDs. It contains no real tokens.

Moving management code to C is expected to reduce the RAM and startup cost of
these operations. It does not change the Xray data path or Wi-Fi capacity.
Throughput, device capacity, and resilience to memory pressure require separate
measurements; no throughput or client-count increase is implied by this port.
