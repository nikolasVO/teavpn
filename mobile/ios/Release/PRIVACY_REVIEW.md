# Privacy review of the iOS candidate 0.5.0

## Current live audit — build 7, 10 December 2026

The production fleet and Mongo metadata have now been inspected. The previous
unverified no-history assumption is false in the deployed service: Xray logs
and user-linked visited-domain collections remain active. See the complete
[App Privacy audit](APP_PRIVACY_AUDIT.md) and [release report](FINAL_PREPARATION.md).
Build 7 disclosure 2026-12-10.2 states the actual retained network data; its
manifest additionally includes browsing history, purchases, support/contact,
other diagnostics and other data. Collection-disable changes remain undeployed.
The native required-reason review below is still open. Earlier build 6 evidence
and planned deployment statements below are historical, not proof of deployment.

## Historical first-use disclosure update — build 6

Version remains **0.5.0**, build **6**. The first screen contains bundled RU/EN
information about account, network, TEA BREW, router, optional prize contacts,
purposes, limits and deletion. It is shown before mounting service views or their
startup tasks. The acknowledgement starts unchecked; refusal leaves all services
unavailable. The local record includes disclosure version and acceptance date.
Legacy VPN Boolean consent does not bypass this gate. A revised disclosure
requires a fresh decision. Settings → «Данные и VPN» reopens the same text.

The canonical website privacy source includes the iOS-specific declaration and
commitment against sale or unrelated third-party use/disclosure; the old web policy
redirects there. Gameplay content is included in the bundled privacy manifest.

API DNS ingestion, DNS monitor, Xray activity parsing, external reverse lookup,
domain collection and reclassification default to disabled **before** reading
history or contacting processors. `TEAVPN_LEGACY_DNS_HISTORY_ENABLED=true` is an
explicit legacy opt-in incompatible with this iOS release profile. Node domain
extraction also defaults off. New-node configuration and Xray hardening disable
access, DNS and error logs; StatsService byte/quota counters remain available.
No historical browsing records are deleted by this change.

**Release prerequisite:** deploy matching API, website and node changes before
releasing this binary. Audit every serving node (free and paid) for dnsmasq
`log-queries`, Xray access/DNS logs, old cron collectors and historical data;
review reverse-proxy logs, processors and retention/deletion. The Mac could not
reach the API hosts during this run, so production settings, data retention and
public policy deployment have **not** been verified. Local changes do not prove
that running servers have stopped collecting history.

Apple Developer **Organization**, selected territories and any required licenses
still require owner/account evidence. The native library required-reason API and
export-compliance review below remains open; this change does not certify full
App Store readiness. See `PRIVACY_CONSENT_VERIFICATION.md` for local checks.


This inventory is not a declaration that production data handling has been audited.
The manifest declares email/UserID, installation DeviceID, router exception content,
product interactions and service usage. TEA BREW adds tap events, game progress,
anti-fraud signals, VPN time/byte counters and optional prize name/phone/address.
Apple refresh tokens and prize contacts are encrypted on the server. No browsing
history or ad/tracking SDK is added by TEA BREW; verify infrastructure logging and
processors before making public promises. Consent controls in-app marketing reminders.
APNs is not configured in this version. Optional prize contact is requested only
when claiming a real, approved prize.

The guest secret and main account credential use the app's private Keychain group;
the extension gets only a scoped VPN token. Account deletion revokes sessions and
Apple, removes login PII and game progress, stops access/renewal, anonymizes public
results; required transaction/audit records remain. Production retention schedules,
public policy, App Privacy answers and deletion handling need final review.

Required-reason APIs explicitly used by app code:

- UserDefaults: `CA92.1`, app preferences and installation identifier.
- System boot time: `35F9.1`, monotonic command/lease deadlines and timers. Raw
  system uptime is not sent to the backend.

Both application and extension bundle the manifest. The static Apple Xray library
also contains `_stat`, `_fstat`, `_lstat` and `_mach_absolute_time` references, verified
with `nm -u Vendor/LibXray.xcframework/ios-arm64/libXray.a`.
The Go/native runtime needs a separate required-reason usage review. In particular,
file metadata calls can concern system timezone/resolver files as well as app files;
`C617.1` covers app/group/CloudKit container files and must not be selected blindly
for system-file access. The inventory alone does not establish which paths execute.
Resolve this with an appropriate reviewed library build/vendor manifest or confirmed
applicable Apple guidance before submission. No unsupported FileTimestamp reason
has been invented to make a static check appear complete.

The client rejects configuration-supplied log paths, certificate files, listeners,
environment and outbound proxy chains. It never writes VPN credentials/configuration
to UserDefaults or the repository. The VPN session copy uses device-only Keychain
storage after first unlock so the extension can renew access with the screen locked.

Sources checked:

- https://developer.apple.com/documentation/bundleresources/describing-use-of-required-reason-api
- https://developer.apple.com/documentation/bundleresources/app-privacy-configuration/nsprivacyaccessedapitypes/nsprivacyaccessedapitypereasons
- https://developer.apple.com/documentation/bundleresources/describing-data-use-in-privacy-manifests
