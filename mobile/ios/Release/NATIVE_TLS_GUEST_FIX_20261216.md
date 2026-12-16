# iOS guest TLS transport: change and verification

Prepared December 16, 2026 (Moscow). This is a technical change record, not an
App Store publication/compliance approval.

## Observed failure

On the authorized physical iPhone, the former guest path reported connected,
renewed its lease and maintained the authenticated control stream, but app HTTPS
requests timed out. Registered GB/REALITY, real password login/account and
HTTPS IP/domain probes succeeded; the QA device session was revoked. A separate
phone process confirmed ordinary HTTPS with neither the GB nor KG2 exit, so the
registered exit comparison was not merely the pre-existing network address.

The same KG2 guest service passed a separate authenticated Linux test: real taps,
strict TLS, public HTTPS with KG2 exit, metering, renewal, rejected wrong UUID,
blocked private destination and explicit disconnection. UDP/TCP DNS and API
egress were checked separately. Changing interface binding, TLS fingerprint,
DNS server list and root-store selection did not establish a working former
iPhone guest path. Those speculative changes were reverted. A native preflight
is diagnostic only; its intentional error completion is not a successful VPN.

The exact underlying platform/SDK/network cause has not been established.
Do not describe this as a proven universal defect in Go or iOS.

## Implemented transport

For a validated free TCP/TLS lease only, `NativeTLSBridge` opens an ephemeral
IPv4 loopback endpoint. Xray writes the authenticated VLESS stream to that local
endpoint; the bridge carries the opaque bytes to the single leased VPN peer
through Apple Network.framework TLS, with system certificate/hostname
verification, the supplied SNI, and TLS 1.2 or newer. No verification override,
untrusted CA, plaintext external fallback or arbitrary destination selector is
introduced. The existing remote TLS configuration is validated before projection.
The locally unencrypted hop is confined to 127.0.0.1; the off-device hop is TLS.
No TCP listener is exposed on Wi-Fi/cellular interfaces.

Both directions apply backpressure with one 16 KiB receive buffer each. At most
32 adapter connections are retained. The local Xray outbound enables Mux with
concurrency 8 and XUDP (UDP/443 allowed), so background application streams share
encrypted carriers instead of exhausting the adapter's carrier limit. This
does not change server-side account, time or traffic budgets. The transport does not inspect, persist or
log payloads. A failed TLS handshake closes that connection before any VLESS
application bytes are forwarded. Listener failure is checked by the existing
watchdog. Lease expiry, revocation, stop and profile replacement close the
transport; an unchanged peer can reuse its listener during lease renewal.

Registered transports, server-side accounting, traffic/time budgets, tariffs,
VPN peer selection, the authenticated sentinel and strict IPv4/IPv6 capture
remain governed by the existing service. `includeAllNetworks=true`,
`excludeLocalNetworks=false`, default IPv4/IPv6 routes and certificate verification
were not relaxed. No production node was changed for this transport adaptation.

The adapter's local port and connection UUIDs are ephemeral in-process state.
The change adds no external recipient, telemetry upload or stored browsing data.
It does not establish no-logs, remove old copies, change retention or resolve 5.4.

## Evidence and limits

- 173 Swift tests passed, including a real localhost TLS fixture with a fresh
  self-signed certificate. The peer was rejected and received no synthetic VLESS
  application payload. The test never adds its certificate to a trust store;
  its generated key/certificate are temporary, not repository credentials.
- Projection tests require the local plaintext hop to remain loopback, preserve
  VLESS authentication, and reject insecure/unsupported source configuration.
- First physical adapter run: literal-IP HTTPS, Cloudflare domain and ipify HTTP
  200, expected KG2 exit and KG location. The TeaVPN API request hit TLS -9816;
  that failure is preserved and checked against the real client's retry path.
- Follow-up run again confirmed KG2; one Cloudflare domain request timed out.
  A short probe timeout alone is not substituted for the app's 15/20-second
  transport budget. Authenticated API/state and physical deletion were checked separately
  rather than inferred from public-website success.
- The pre-Mux adapter saturated at 32 carriers: 99 TLS handshakes succeeded but
  217 new connections were rejected. After enabling Mux, the real iPhone run
  used 5 carriers with no rejections: all four HTTPS probes returned 200,
  including TeaVPN API; authenticated guest state loaded through the VPN;
  KG2 exit and KG location were confirmed. Original failed runs remain private
  receipts rather than being rewritten as successful.
- IPv6 was unavailable on the baseline network and through the tested tunnel.
  A false same-address flag with no IPv6 baseline is not proof of leak freedom.
- Wi-Fi/LTE, lock/reconnect and interactive Apple/OTP/Telegram remain separately
  tracked. Simulator mock-guest success is not real-device deletion evidence.

New QA flags, stage codes and standalone probes are DEBUG-only and use isolated
credentials/preferences. Their reports/credentials are private and excluded from
Git. A new signed candidate was built from clean source `7cef200670cdc729eff595780b59eba051f4f52a`:
`mobile/ios/build/app-store/20261216-042234/TeaVPN.xcarchive`, exported IPA SHA-256
`01e3d1a6e4576d15b2de856ce8a0e148c9b9f457bf845184c6101cfe60d7c592`. All four archive/IPA app/extension signatures, profiles and
entitlements passed. Actual Release binaries contain the transport marker and
none of the developer QA markers. The old 194829 archive/IPA is superseded.
The later DEBUG-only marker inspector and documents are separate from that
exact binary source checkpoint. Build 10 has not been uploaded to Apple.

The owner manually deleted the isolated QA guest and reported the explicit new
guest button. After reinstall/relaunch preserving the QA keychain, the on-device
inspector confirmed deleted=true, token/identity absent, registered account not
loaded; a real rendered screenshot shows the deletion result and CREATE A NEW
GUEST. This is human-assisted evidence. Physical XCTest failed to enable
automation before its test body; it is not reported as an automated pass.

Pinned LibXray/Go/GOST/OpenSSL library versions and source locks did not change.
The extension's Swift code and binary do change; the former whole-extension
43-section identity comparison to Build 9 must not be reused for this candidate.
FileTimestamp, exact export classification, publisher/operator authority,
provider safeguards and remaining data-copy decisions are still independent
release requirements.
