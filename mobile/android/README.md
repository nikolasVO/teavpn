# TeaVPN Android — native account, phone VPN, and router controls

[Инструкция на русском](README_RU.md)

Kotlin + Jetpack Compose app. Normal screens use the real TeaVPN customer account: email or verified Telegram sign-in, subscription, access profiles, country catalog, app sessions and remote router controls. One Keystore-protected session is shared across the phone and router sections.

The phone uses Android VpnService and the pinned official Xray 26.10.31 native core. Configurations stay in memory. The foreground service renews server leases independently of the Activity, checks that the signed-in account has not changed, and stops on revocation or expiry. Router settings use separate acknowledged commands.

The old offline UI demo remains an explicit optional entry. It is never the normal account or VPN state. Release packaging is guarded; no store publication is performed.

Build and checks:

```sh
python3 scripts/fetch-phone-core.py
./gradlew :core:test :app:testWebsiteDebugUnitTest :app:assembleWebsiteDebug :app:assembleWebsiteDebugAndroidTest :app:lintWebsiteDebug
python3 verification/static_checks.py
```

Requires JDK 17, SDK Platform 36 / Build Tools 35.0.0, Android 8+. See [README_RU.md](README_RU.md) and [verification](docs/VERIFICATION.md) for operational limits and actual evidence.
