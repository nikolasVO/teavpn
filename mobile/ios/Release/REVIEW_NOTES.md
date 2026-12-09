# Draft App Review notes — 0.5.0

TeaVPN uses NetworkExtension and libXray v26.10.31 in a separate Packet Tunnel
provider. A guest can earn free VPN seconds through TEA BREW and use them through
a dedicated Kyrgyzstan pool. Creating an account is optional. Apple ID, email code
and Telegram are supported when their backend providers are configured; existing
email/password login remains available. A profile action deletes the account and
revokes sessions/Apple authorization. No purchase/checkout flow is added.
Router management remains separate from the phone's VPN.

The monthly league and proposed prizes are disabled by default. Do not promise
prizes in metadata or enable competition until the owner approves complete official
rules, territories, eligibility and fulfillment terms. The rules screen identifies
TeaVPN as sponsor and states Apple is not involved. Guest play is free and does
not require a purchase. No production tournament has been launched by this change.

Reviewer credentials and instructions must match the enabled production features.
Update 9 December 2026: the free pool is enabled and development-signed iPhone
LTE traffic through KG2 is verified. Full device QA and the final distribution
binary remain unverified; a Cloudflare-specific TLS failure is unresolved.
Apple is configured on both API hosts. Physical-iPhone registration with Hide My
Email, repeat sign-in, test-account deletion with actual Apple token revocation,
and explicit linking to the existing email account have been checked with the owner.
Telegram and in-app email login are also confirmed. A signed 0.5.0/build 5 App Store
export is prepared; it has not been uploaded or tested through TestFlight.
See APPLE_SIGNIN_READINESS.md for precise evidence and remaining publication checks.
See [current status](STATUS.md) and [device evidence](../Docs/VERIFICATION.md).

Before submission supply a dedicated reviewer account with working email/password,
active access and permitted countries. Enter its credentials only in the private
App Store Connect review fields. Keep the backend and reviewer access available
throughout review. Provide a test router or a precise explanation of router access.
Do not submit with placeholder credentials or a phone VPN that has not passed device QA.

Outstanding decisions/evidence:

- Confirm the developer's Organization enrollment and distribution territories.
- Review the paid-subscription access model under Guideline 3.1 for the
  selected storefronts. It is an implementation choice, not confirmation of acceptance.
- Review the public privacy policy against VPN-specific Guideline 5.4. The general
  website policy discusses payments and processors; it needs a precise, truthful
  statement of VPN data handling and the required commitments before submission.
  Do not simply label the app as collecting no data: account identifiers,
  subscription/device information and service interactions reach the backend.
- Complete App Privacy, age rating, content rights and export compliance in
  App Store Connect based on actual distribution and cryptographic functionality.
  No encryption-exemption declaration has been assumed in Info.plist.
- Prepare current, accurate screenshots from the tested iPhone/iPad build. UI-test
  screenshots are internal verification artifacts; do not claim they show signed-in
  VPN operation without a corresponding device test.
- Source for bundled MPL-covered Xray-core: https://github.com/XTLS/Xray-core/tree/a4a3dff5b20c2faae567b742c172c7b95e75c083
  Wrapper source: https://github.com/XTLS/libXray/tree/7fe8528063e54343af8ba9a37431afc56000de21

Apple sources checked during preparation:
https://developer.apple.com/app-store/review/guidelines/
https://developer.apple.com/support/upcoming-requirements/
