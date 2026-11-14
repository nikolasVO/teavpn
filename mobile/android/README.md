# TeaVPN Android — native account, phone VPN, and router controls

The **ASCII Terminal** redesign follows the supplied mobile reference: muted sage on black, monospaced text, dotted illustrations, three tabs (VPN / Router / Settings), and a complete light theme. See [shared design and integration limits](../ASCII_TERMINAL.md) and [Android design](docs/DESIGN.md).

[Инструкция на русском](README_RU.md)

Kotlin + Jetpack Compose app. Normal screens use the real TeaVPN customer account: email, verified Telegram sign-in and Google browser sign-in (enabled by the server once its Web Client ID is configured), subscription, access profiles, country catalog, app sessions and remote router controls. One Keystore-protected session is shared across the phone and router sections.

Version `0.2.1-auth` adds the Google option beside Telegram. The app displays a code before opening the system browser; the owner enters it, consents and selects Google. Only the app can exchange its private device code and PKCE verifier for a revocable device session. Pending Google/Telegram requests survive process restart in Keystore-encrypted storage, with the provider retained. Cancelled or stale requests cannot replace a later account. Google uses the same server-side Web Client ID as the website; no Google secret or native OAuth credential is bundled.

The phone uses Android VpnService and the pinned Xray 26.10.31 core with the reviewed persistent FakeDNS patch. The foreground service renews server leases independently of the Activity, checks that the signed-in account has not changed, and stops on revocation or expiry. Strict policy and allocator state are retained in private no-backup storage. Router settings use separate acknowledged commands.

The old offline UI demo remains an explicit optional entry. It is never the normal account or VPN state. Signed official candidates use `app.teavpn.android`, independently of the old `.demo` package. See the [release and migration checklist](docs/RELEASE_CHECKLIST.md); store publication is separate.

Build and checks:

```sh
python3 scripts/fetch-phone-core.py
./gradlew :core:test :app:testWebsiteDebugUnitTest :app:assembleWebsiteDebug :app:assembleWebsiteDebugAndroidTest :app:lintWebsiteDebug
python3 verification/static_checks.py
```

Requires JDK 17, SDK Platform 36 / Build Tools 35.0.0, Android 8+. See [README_RU.md](README_RU.md) and [verification](docs/VERIFICATION.md) for operational limits and actual evidence.
