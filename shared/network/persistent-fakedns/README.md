# Persistent FakeDNS core extension

The TeaVPN core retains the upstream version and appends
`-teavpn-persistent-fakedns-v1`. Android's `xrayVersion` and the CLI `version`
therefore expose the capability before a strict profile is started. Require
both the marker and a locked artifact SHA; stock Xray does not implement this
contract. `apply.py` accepts the byte-identical FakeDNS implementation from
Xray `v26.10.21` and `v26.10.31` only.

## Storage and activation

Explicitly provision a new directory once, before first enrollment:

```sh
python3 shared/network/persistent-fakedns/init_state.py /absolute/private/allocator \
  --pool 198.18.0.0/15=65535 --pool fc00::/18=65535
```

Provision exactly the pools and `poolSize` values present in the runtime config.
Set the runtime config's `env.TEAVPN_FAKEDNS_STATE_DIR` to the absolute path.
For legacy profiles omit this environment variable. The core never provisions
or repairs an allocator. A missing, damaged, truncated, mismatched, symlinked,
world-readable, foreign-owned, or concurrently locked allocator fails startup.
The calling VPN/firewall must retain its independent guard on that failure.

The directory mode is `0700`; all files are owned by the running user and mode
`0600`. For each canonical CIDR, the base name is the first 32 hex characters
of `SHA256(ASCII(CIDR))`. Initial files:

```text
<base>.journal:
{"format":"teavpn-persistent-fakedns-v1","pool":"198.18.0.0/15","capacity":65535}\n
<base>.checkpoint:
{"format":"teavpn-persistent-fakedns-v1","records":0,"sha256":"SHA256 of exact journal header bytes"}\n
```

Journal records are JSON lines containing monotonic `sequence`, normalized
`domain`, and the previous line's SHA256. Address offset equals sequence.
Every new mapping is appended and fsynced, then the separate checkpoint is
atomically replaced and the directory fsynced, before the DNS answer is returned.
A crash between these durable steps causes a checkpoint mismatch and blocks
startup. Neither LRU eviction nor address reuse exists. Capacity exhaustion
returns no DNS answer. Existing names retain their immutable addresses.

An in-memory activity lease lasts 600 seconds after a synthetic DNS request.
The upstream synthetic DNS answer TTL remains one second. An expired lease,
unknown FakeIP, clock rollback relative to the lease, and every pre-restart
cached FakeIP yield no restored domain. A post-restart DNS request for the
same name renews its lease and returns its original immutable address.
Clients must block unresolved synthetic addresses; they must never send them
to `freedom` or a foreign default. Gateway sniffing cannot replace the trusted
VLESS domain with TLS/HTTP/QUIC/ECH data.

Keep the allocator and its external initialized/enrolled marker across OTA,
application restarts and supported recovery. Never reset the directory because
it is full or corrupt. Restoring an old allocator snapshot could reuse an
address observed after that snapshot; therefore allocator rollback is forbidden.
An operator recovery needs a non-reused synthetic range/generation and an
explicit compatible client migration. Journal/checkpoint checks detect storage
damage, not a malicious root user rolling both files back together.

## Build and checks

Use Go 1.27.4. From a fresh pinned source checkout:

```sh
python3 shared/network/persistent-fakedns/build.py /path/to/Xray-core /path/to/new-output \
  --go /path/to/go --target host
python3 shared/network/persistent-fakedns/build.py /path/to/fresh-Xray-core /path/to/new-arm64-output \
  --go /path/to/go --target linux-arm64
```

Also supported: `linux-mipsle` (`GOMIPS=softfloat`), `linux-armv7`, and `android`.
Android requires pinned libXray `v26.10.31`, its pinned gomobile/gobind module,
JDK 17 and NDK `27.2.12479018`; pass `--libxray /path/to/libXray`. Set
`ANDROID_HOME` and `ANDROID_NDK_HOME`. The build uses all four Android ABIs,
API 26, and 16 KiB ELF alignment. Generated build metadata locks every extension
source and the resulting artifact. Do not substitute a stock upstream download
after building a strict profile.

`persistent_test.go` runs inside the patched upstream package and covers restart,
stable allocation, exhaustion, expired leases, invalid names, corrupted/truncated/
missing state, symlinks, concurrent writers, and private permissions.
`dispatcher_guard_test.go` additionally covers full ClientHello extension parsing,
ECH after a valid SNI, HTTP/2 and HTTP/3 ALPN, bounded incomplete records and
mandatory-domain label boundaries. Neither a disabled sniffer nor metadata-only
sniffing can skip the native persistent-destination guard.

```sh
XRAY_PERSISTENT_TEST_BINARY=/absolute/patched/xray \
  .venv/bin/python -m pytest -q shared/network/persistent-fakedns/test_runtime.py
```

That test launches real cores and only controlled loopback DNS/SOCKS/HTTP
endpoints. It proves connection destination restoration, distinct route labels,
no FakeIP reuse after restart/exhaustion, stale-cache blocking and rejection of
damaged storage. A real OpenSSL-generated HTTP/1.1 ClientHello with a matching
SNI reaches the controlled endpoint; mismatched SNI, HTTP/2 ALPN and ECH do not
open a foreign outbound connection. Endpoint labels are not evidence of
geographic egress.

## Native conflict guard

`TEAVPN_FAKEDNS_MANDATORY_DOMAINS` is a JSON array containing the normalized
mandatory roots and approved dependencies extracted from the RSA-verified
policy. Root and subdomain matching use label boundaries. Missing or malformed
roots fail closed for synthetic connections. A mandatory FakeDNS destination
remains RU/BLOCK for every payload, including ECH, multiplexing and UDP/QUIC.

A non-mandatory synthetic destination may proceed only as HTTP/1.x with a
matching authority, or TLS with a matching SNI and no ECH/ESNI or non-HTTP/1.1
ALPN. Mismatches, incomplete/unknown content, CONNECT/Upgrade, and foreign
UDP/QUIC are closed before routing, without replacing the trusted domain.
Foreign browser handshakes advertising HTTP/2 will therefore be blocked in
this first connection profile. This limitation must be visible in compatibility
UI; it is not a browser fallback guarantee.

`TEAVPN_FAKEDNS_SAFE_RU_ONLY=1` skips payload inspection while keeping immutable
provenance and activity leases. Set it only from a signed
`binding.routing_scope=all_public_ru_safe`; the associated gateway must route
all public traffic to RU/BLOCK. Remote unverified config must not supply either
guard environment value. A split policy must never receive SAFE_RU_ONLY.

## HTTP origin boundary

The allocator authenticates the **managed connection destination**, not hidden
HTTP requests inside an existing encrypted connection. Unique per-domain FakeIPs
prevent ordinary same-IP coalescing, but do not prove that a browser won't reuse
an authorized cross-origin connection. HTTP/2 permits connection reuse for
multiple authorities, ORIGIN can relax DNS checks, and HTTP/3 also supports
connection reuse. See [RFC 9113 §9.1.1](https://www.rfc-editor.org/rfc/rfc9113.html#section-9.1.1),
[RFC 8336](https://www.rfc-editor.org/rfc/rfc8336.html), and
[RFC 9114 §3.3](https://www.rfc-editor.org/rfc/rfc9114.html#section-3.3).

The conflict guard blocks observable foreign mismatches and foreign HTTP/2/3
handshakes. It does not decrypt later TLS application records. Do not claim this
covers deliberate domain fronting, arbitrary hidden later HTTP authorities or
every request of arbitrary apps. Profiles without verified origin isolation need
the explicit all-public-RU/BLOCK mode. A connection-level check is not a claim
that all HTTP requests inside that connection were inspected.
