# TeaVPN 0.5.0 (12): export form clarification request

Prepared 17 December 2026; updated 18 December. **The owner reports sending
the encryption inquiry through Apple Developer Support > App Setup > Encryption.**
A shorter adaptation for the observed form was supplied in chat. The exact
submitted body and case number have not been independently read back; no reply
or correction of the saved None is confirmed. The assistant did not send it.
The full prepared wording below remains a reference, not a byte-for-byte
receipt of the submitted message or an export classification, CCATS or French declaration.

## Message

Subject: TeaVPN 0.5.0 (12) — classification of embedded GOST TLS in App Encryption Documentation

Hello Apple Developer Support,

We are preparing TeaVPN 0.5.0 (12), App Store Connect app ID 6845230672,
bundle ID app.teavpn.ios, team ID GYKLS69DQ3. The uploaded build has completed
processing. Its TestFlight App Encryption Documentation form asks us to choose
between standard algorithms outside Apple's operating system, proprietary or
non-standard algorithms, both, or none.

On December 18, the owner confirmed that "None of the algorithms mentioned
above" was saved in that form by mistake. This does not match the embedded
implementations described below. Please advise how to reopen/correct this
saved answer for build12 and associate the appropriate declaration/documents.
We would like to correct the existing build's metadata if possible, rather
than upload an unchanged binary solely to reopen the questionnaire.

The app's primary function is a VPN client. It contains third-party encryption
implementations, not just operating-system HTTPS:

- libXray v26.10.31, built with Go 1.27.3, for VLESS over TLS/REALITY, with
  optional XTLS Vision. Its compiled crypto includes AES-GCM,
  ChaCha20-Poly1305, SHA-256/384 and public-key/key-exchange implementations.
- TeaGOST, with patched OpenSSL 3.5.10 and a built-in GOST provider. Our bridge
  restricts its GOST transport to TLS 1.3, cipher suite
  TLS_GOSTR341112_256_WITH_KUZNYECHIK_MGM_L, group GC256A and signature scheme
  gostr34102012_256a. The source and patches are publicly available; we have
  not established that this implementation has an export exemption.
- Apple system TLS is also used for API/authentication connections.

RFC 9367 describes that GOST TLS cipher suite. It is an Informational document
in the Independent Submission stream, not an Internet Standards Track
specification. We do not want to equate publication with standards approval or
incorrectly describe our app as using only Apple operating-system encryption.

Your export-compliance overview reproduces the US definition of non-standard
cryptography, including the distinction for functionality that has otherwise
been published. The displayed questionnaire also refers to algorithms not
accepted as standards by international standards bodies. Our reviewed bridge
and compatibility patch integrate published GOST functions; we have not found
a newly invented, unpublished TeaVPN cipher in those files. We are not claiming
that the Informational RFC establishes IETF approval or an export exemption.
Please clarify how that published-but-not-IETF-endorsed profile maps to these
specific questionnaire choices. We do not want to infer that GOST is proprietary
solely from its name or select standard-only simply to avoid documentation.

For this App Store Connect form, should the supplied GOST TLS profile be
declared under standard algorithms outside Apple OS, or under the
proprietary/non-standard category alongside the standard implementations?
Please clarify the applicable form category and documentation route, or direct
us to the appropriate export compliance contact.

Our initial distribution excludes China mainland and France. The owner
confirmed completion of the availability settings on December 18.
Please confirm the applicable
classification and documentation requirements for the remaining territories,
including any US CCATS requirements. Excluding France is not a claim of a general
export exemption. We will not enter an approval/declaration number without
supporting evidence.

The technical source and implementation inventory are available at:
https://github.com/nikolasVO/teavpn/blob/main/mobile/ios/Release/ENCRYPTION_REVIEW.md
https://github.com/nikolasVO/teavpn/blob/main/shared/network/gost-bridge/core-lock.json

Thank you.

## Evidence and boundaries

- Current exact app source:
  `3e1df9050c7c586c2325965f1d7f1f62d4683018`.
- Locally exported IPA SHA-256:
  `34ea67383b387d0dfb9e9d8d214fc29ec4e1477014d077eb514c2fb5d7b21b79`.
  The owner screenshots confirm build12 processing, not a server-side IPA hash.
- Source: `shared/network/gost-bridge/bridge.c`, SUITE and TLS setup;
  `shared/network/gost-bridge/core-lock.json`; build12 verification receipts.
- [RFC 9367](https://www.rfc-editor.org/rfc/rfc9367.html).
- [Apple algorithm/document table](https://developer.apple.com/help/app-store-connect/reference/app-information/export-compliance-documentation-for-encryption/).
- [Apple export compliance overview](https://developer.apple.com/help/app-store-connect/manage-app-information/overview-of-export-compliance/).
- [EAR §772.1, Non-standard cryptography](https://www.bis.gov/regulations/ear/772).

The publisher must confirm the legal applicant and any applicable export
obligations with qualified assistance. Apple form guidance does not establish
all export/import permissions. Do not send credentials, signing keys, VPN
profiles, production customer data or unreviewed private receipts.
