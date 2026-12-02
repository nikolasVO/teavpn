# Privacy review of the iOS candidate

This is a technical inventory, not a declaration that Apple review requirements
or the deployed service's data handling have been fully verified.

The app manifest declares account email/UserID, installation DeviceID, user-selected
router exception content, product interactions and service usage. These support
account authentication, access checks and router commands, are linked to the account,
and are not used by this code for advertising/tracking. Check the final App Privacy
answers against production logging, retention and processors before submission.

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
