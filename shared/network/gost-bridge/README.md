# TeaVPN GOST bridge

Portable C bridge for a TLS 1.3 GOST envelope around the existing VLESS/REALITY
stream. The server forwards decrypted bytes only to its existing loopback
service; that service still authenticates VLESS users and enforces entitlements.
Android JNI and Swift use the same bridge with a loopback listener. Android
protects every remote socket with `VpnService.protect` before connecting.

This library is embedded in TeaVPN. A Happ subscription cannot install it:
Happ needs its own implementation of the GOST TLS algorithms before it can
use this envelope. Current Happ subscriptions retain their existing transports.

`core-lock.json` pins OpenSSL 3.5.10, gost-engine, libprov and a locally rebased
GOST patch. The patch preserves the LTS source's existing changes and regenerates
object tables with `make update`. This is an experimental integration, with no
certification, independent security audit or operator allowlist guarantee.

## Build

Requirements: Python 3.9+, CMake, Make, Perl, a C compiler and Git; Xcode for
Apple targets or NDK r27c for Android. Store build products under ignored
`artifacts/gost-bridge/`. Source archives must be named `openssl.tar.gz`,
`engine.tar.gz`, `libprov.tar.gz` and match the pinned hashes. The Apple helper
downloads these archives and verifies them before use.

```sh
python3 shared/network/gost-bridge/build.py --target linux \
  --archives artifacts/gost-bridge/sources \
  --work artifacts/gost-bridge/linux-lts-v2
python3 mobile/ios/Scripts/build-gost-core.py
```

For the Linux amd64 production package, use `build_server.py` with the same
`--archives`, `--work`, `--jobs` and optional `--resume` arguments. It builds
`tea-gost-cert` as well as `tea-gost`, and records both executable hashes.
The certificate utility issues a five-year private CA and 90-day server leaves
locally on the production node; private keys never need to leave that node.

Build the four Android targets with `--ndk /path/to/android-ndk-r27c`, using
`android-arm64-v8a`, `android-armeabi-v7a`, `android-x86`, `android-x86_64` as both
the target names and directory names under `artifacts/gost-bridge/`. Gradle
consumes these static archives when `-PenableGostTransport=true` is set. Normal
builds keep this optional capability disabled. Official candidates additionally
require `-PofficialReleaseCandidate=true` and the existing owner signing key.

`--resume` skips the completed OpenSSL build, verifies patched source hashes,
then rebuilds the provider and bridge. `build.json` records source and artifact
hashes. Apple packages are checked again by the release preflight. The bridge
uses its own OpenSSL library context and a statically linked provider; it does
not load process-wide OpenSSL configuration.

Apple device and simulator dependencies explicitly target iOS 17.0, including
OpenSSL itself. A resumed build cleans and rebuilds OpenSSL if the old Makefile
omitted that compiler flag. Before packaging, every archive member is checked
for its platform, architecture and minimum OS; using a newer SDK must not raise
the library's deployment target. `test_apple_archive.py` exercises these checks
against actual object files produced by Xcode.

## Verification

`integration.py` runs in the pinned isolated GOST lab image with this directory
mounted at `/src` and the native Linux build at `/bridge`. It exercises actual
Xray processes, independent OpenSSL reference peers, certificate and UUID
rejection, concurrent transfers, TCP half-close, capacity rejection and shutdown.
The network is disabled for this test.

`public_probe.py` runs bounded HTTPS probes through the existing authenticated
production identity. Private inputs come from a file, never CLI arguments or
test reports. `deploy/teavpn/gost_pilot.py` controls the production pilot over
pinned SSH, keeps credentials in ignored private artifacts, and can launch the
probe from an independent production node without tunnelling the data plane
through SSH.

The production CLI accepts a connection limit and idle timeout after its
original arguments. Lifetime `0` keeps a server running until stopped. The
library supports up to 1024 connections per context; production servers use
512 and mobile contexts keep their existing bound of 32. The production
installer is `deploy/teavpn/deploy_gost_fleet.py`; the publisher maintains
fresh authenticated receipts for capability-aware native clients.

See [production status and rollback](../../../docs/GOST_TLS_ROLLOUT_2026-12-07.md).
