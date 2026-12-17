# TeaVPN iOS — ASCII Terminal

**Publication plan updated December 17, 2026:** all current App Store territories
except China mainland; contests deferred to an archive branch.
[Signed local candidate0.5.0(12)](Release/BUILD12_CANDIDATE.md) is prepared;
upload, new TestFlight QA and remaining review conditions are still pending.
The old Build11 IPA does not include these changes.
[Mac/owner-VPS publication instructions](Release/APP_STORE_PUBLISH_GUIDE_RU.md),
[Apple Developer / purchase settings audit](Release/APPLE_DEVELOPER_SETTINGS_RU.md),
[current release status and remaining conditions](Release/FINAL_RELEASE_STATUS.md).

Four tabs: VPN, Tea, Router, Settings. TEA BREW provides server-owned free time,
progress, tasks and cosmetic cups. Guest play/free VPN require no registration.
Prize/league UI and unfinished demo/notification screens are removed from the
candidate. Existing account access remains; commercial tariffs are unchanged.
Optional sign-in includes Apple, email OTP, Telegram and email/password.

The checksum-locked LibXray Network Extension provides phone VPN. Free guest
access uses the KG pool with system-verified Apple TLS and local VLESS/Mux;
registered access uses the supplied native profiles. Fresh Build11 development
checks passed guest KG2 HTTPS/state/exit, registered GB HTTPS/exit/session revoke,
and human-assisted guest cancel/delete plus the persisted relaunch marker.
These are scoped QA checks, not a TestFlight installation or IPv6/network-switch
certification. API origin: `https://teavpn.cc`, Bundle ID: `app.teavpn.ios`.

Disclosure16.1 is shown before services. Legacy history collectors/jobs/routes
were retired on active APIs and node helpers. Security logs, old copies and
accounting records remain disclosed. Native FileTimestamp/export, publisher/
operator/provider facts and other release conditions remain open.

Read [Build11 submission packet](Release/BUILD11_SUBMISSION.md),
[current notes](Release/APP_REVIEW_NOTES_FINAL.md),
[remaining device QA](Release/PHYSICAL_QA_REMAINING.md),
[artifact hashes](../../docs/investor/BUILD_ARTIFACTS.json).
Run `python3 Scripts/fetch-vpn-core.py` before opening the Xcode project.
Build artifacts, private credentials and signing material stay outside Git.
No Build11 App Store upload/reply/resubmit was performed by this work.
Strict pinned-RU/resilience profiles remain refused when unsupported.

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
