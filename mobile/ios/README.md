# TeaVPN iOS — ASCII Terminal

**Current candidate: 1 December 2026.** The app now includes a Packet Tunnel extension,
checksum-locked Apple libXray v26.10.31, Keychain session sharing, background lease
renewal and a production `TeaVPN` scheme (`app.teavpn.ios`, iOS 17+).
The App Store candidate uses email/password for existing accounts and has no purchase
or registration flow. Social sign-in remains in the development scheme only.
The API origin is `https://teavpn.cc`. Public privacy/terms/support links are configured.

Read [release preparation](Docs/APP_STORE.md), [device QA](Release/DEVICE_QA.md),
[review notes](Release/REVIEW_NOTES.md) and [verification](Docs/VERIFICATION.md).
Run `python3 Scripts/fetch-vpn-core.py` before opening the Xcode project.
Vendor binaries, IPA, signing material and build results stay outside version control.
The candidate is **not submission-ready until physical-device QA, signing and review
declarations are completed**. Strict pinned-RU/resilience profiles are not supported;
the client refuses them without weakening the server policy.

The following description records the earlier redesign and is historical.

Native SwiftUI for iPhone and iPad, with exactly three sections: **VPN / Router / Settings**. The supplied reference defines the muted sage palette, monospaced text, dashed outlines, dotted globe/router, and full light theme. See [shared design and integration limits](../ASCII_TERMINAL.md).

Real account data uses `https://vpntea.store/api/mobile/v1`: email, Telegram PKCE sign-in and Google browser sign-in, subscription, account sessions and available countries. The account shares a device-only Keychain credential with the owner router API. Passwords are never saved.

Google availability comes from the server and stays disabled until its Web Client ID is configured. The app shows a confirmation code, opens the system browser on request, and polls with its private device code and PKCE verifier. The browser verifies Google and explicit device consent; it never receives an app session. Returning to TeaVPN completes sign-in and loads the same customer's subscription and routers. Cancellation prevents late approval from restoring an old session. A process restart requires a new iOS sign-in request. This flow uses the website's Google Client ID without app secrets or additional native OAuth clients.

Router VPN, country selection and domain exclusions use acknowledged owner commands. Country changes require `can_set_country`; older APIs remain usable without that field. ON/OFF exclusions use real add/remove commands. Paused names are remembered on this phone only. A successful receipt must agree with the observed device state before the mutation journal clears. Actual traffic routing still needs a live device check. Remote Wi-Fi control is unavailable through the owner API.

**Phone VPN is unavailable in this build.** There is no configured NetworkExtension target or VPN provider library. The primary UI does not simulate a protected tunnel. The previous offline state machine is retained for isolated model tests.

Open `TeaVPN.xcodeproj`, select **TeaVPN Demo** and an iPhone simulator. No remote Swift packages, CocoaPods or XcodeGen are required. The project uses iOS 17+ APIs. Full Xcode/iOS SDK is required for the iOS build; this Mac currently has Command Line Tools only. An older unsigned IPA recorded in `Docs/VERIFICATION.md` predates this redesign and is not validation of these screens.

Checks available with macOS Command Line Tools:

```sh
bash Scripts/test-core-offline.sh
bash Scripts/test-model-offline.sh
bash Scripts/test-router-offline.sh
bash Scripts/test-native-account-offline.sh
bash Scripts/typecheck-ui-macos.sh
python3 Scripts/verify-project.py
```

The SwiftUI check uses explicit macOS keyboard shims; it does not build or render iOS. Native XCUITests remain in `Tests/TeaVPNUITests`. Device-only unsigned packaging is provided by `Scripts/build-device-unsigned.sh` for a build Mac with Xcode. No installation or store publication is performed by this redesign.
