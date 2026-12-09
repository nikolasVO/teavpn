# Privacy review of the iOS candidate 0.4.0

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
