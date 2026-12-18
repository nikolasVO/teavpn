# Native FileTimestamp: maintainer review request

Updated December 18, 2026 for the exact Build12 IPA. Not sent. This requests
technical evidence; it does not declare an approved Apple Required Reason or
an export exemption.

Candidate: TeaVPN 0.5.0 (12), app.teavpn.ios, PacketTunnel extension,
clean shipping source `3e1df9050c7c586c2325965f1d7f1f62d4683018`.
IPA SHA-256: `34ea67383b387d0dfb9e9d8d214fc29ec4e1477014d077eb514c2fb5d7b21b79`.
[Exact artifact/source receipt](BUILD12_CANDIDATE.md).
Imports were rechecked directly in that IPA on December18; the findings below
are static imports, not a claim that every path executes.

Dependencies remain pinned: LibXray v26.10.31 / Go 1.27.3 and TeaGOST with
patched OpenSSL 3.5.10. Source/patch/archive digests are recorded in
[core-lock.json](core-lock.json) and
[bridge lock](../../../shared/network/gost-bridge/core-lock.json).
The Swift system TLS/Mux adapter does not remove these embedded libraries.

The signed app imports fstat/lstat/stat; the tunnel also imports fstatat.
Imports alone do not establish which paths execute. The existing source audit
identifies potential runtime descriptor checks, hosts/resolver files and OpenSSL
configuration/certificate paths. Those paths require iOS build-tag and actual
reachability analysis. No arbitrary C617.1 has been added.

Please provide:

1. Every reachable iOS caller of stat/fstat/lstat/fstatat for these exact builds,
   including relevant build tags and runtime conditions. Separate dead code,
   failed attempts and successful accesses. Identify the paths/descriptors and
   which metadata fields are actually used.
2. The purpose of each access: app/group container files, socket/file type,
   system resolver/hosts/configuration, certificate store, entropy or another
   purpose. Do not rely on code excluded from iOS, such as time/zoneinfo_unix.go.
3. An SDK-specific privacy manifest and the approved Apple reason supported by
   each actual purpose. C617.1 must not be assigned to system paths merely
   because the function is stat; 0A2A.1 is not a blanket runtime exemption.
4. If a necessary purpose has no approved reason, a reproducible safe patch or
   build configuration that removes unnecessary accesses. Review OpenSSL
   configuration auto-loading explicitly. Do not return fabricated stat results
   or disable certificate verification.
5. Exact updated source/patch/compiler flags/library hashes and regression
   evidence if any native change is proposed. A change requires a new signed
   archive and real VPN/DNS/device checks, including IPv6 where a baseline exists.

The separate encryption classification and publisher/operator questions remain
open. A syntactically valid manifest or successful upload is not the requested
technical evidence.

[Existing source audit](NATIVE_PRIVACY_AUDIT.md),
[Apple Required Reasons](https://developer.apple.com/documentation/bundleresources/app-privacy-configuration/nsprivacyaccessedapitypes/nsprivacyaccessedapitypereasons),
[Russian request](FILE_TIMESTAMP_REVIEW_REQUEST.md).
