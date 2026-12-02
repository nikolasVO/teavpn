# Draft App Review notes

TeaVPN uses NetworkExtension and an embedded Packet Tunnel provider. The VPN engine
is libXray v26.10.31. The app supports existing TeaVPN accounts, with email/password
sign-in in the App Store build. It does not create accounts, offer purchases, link
to checkout or provide social sign-in in that build. Router management controls
an independently enrolled home router and is separate from the phone's VPN.

Before submission supply a dedicated reviewer account with working email/password,
active access and permitted countries. Enter its credentials only in the private
App Store Connect review fields. Keep the backend and reviewer access available
throughout review. Provide a test router or a precise explanation of router access.
Do not submit with placeholder credentials or a phone VPN that has not passed device QA.

Outstanding decisions/evidence:

- Confirm the developer's Organization enrollment and distribution territories.
- Review the existing-account-only subscription model under Guideline 3.1 for the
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
