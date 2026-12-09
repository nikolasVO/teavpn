# Native Sign in with Apple (0.5.0)

## Protocol

The iOS client uses AuthenticationServices, not a browser OAuth callback. Its
client ID is the bundle ID `app.teavpn.ios`; a Services ID and redirect URI are
not used for this native flow. The backend generates a ten-minute, single-use
challenge containing a nonce and an installation-bound PKCE challenge. iOS
passes the nonce and request ID (`state`) to Apple and sends the identity token,
authorization code and PKCE verifier to the backend over HTTPS.

The backend verifies Apple's RS256 signature using Apple's cached JWKS, issuer,
exact native audience, expiry, issued-at, subject and nonce. It exchanges the
authorization code at Apple's fixed `/auth/token` endpoint, verifies that
response's identity token and matches the subject and nonce. A five-minute
ES256 Client Secret is generated on demand from the server-only P-256 key.
No Client Secret or private key belongs in the iOS app. Provider HTTP requests
reject redirects and environment proxies, bound response sizes and sanitize
exceptions. JWTs, codes and provider response bodies must never be logged.

The stable Apple `sub` identifies the account. A verified relay email is
accepted; subsequent Apple authorizations need not return an email or name.
An existing email never silently merges accounts: sign in to that account and
explicitly link Apple from the account screen. Linking challenges are bound
to the authenticated owner. An Apple identity belonging to another account,
or replacing an already linked different Apple identity, is rejected.

Refresh tokens are Fernet-encrypted in Mongo. Deletion immediately removes
login details, revokes TeaVPN sessions/access and queues Apple `/auth/revoke`.
The product worker retries failed revocations; success removes the encrypted
token. Apple treats revocation of an already invalidated token as success.
The native Apple user ID is stored with the TeaVPN credential in device-only
Keychain. Foreground refresh and Apple revocation notifications check system
credential state; revoked/not-found/transferred credentials clear the shared
session. A failed system check preserves the credential for retry. This is
not a claim that server-to-server Apple notifications are configured.

## Backend configuration

| Setting | Value/purpose |
| --- | --- |
| `TEAVPN_APPLE_TEAM_ID` | `GYKLS69DQ3` |
| `TEAVPN_APPLE_KEY_ID` | `BLA4SP6B7S` |
| `TEAVPN_APPLE_PRIVATE_KEY_FILE` | Absolute server-only path under `/etc/teavpn/apple-signin/` |
| `TEAVPN_IDENTITY_ENCRYPTION_KEY` | One persistent Fernet key shared by both API hosts; never rotate without migrating stored tokens |

There is no static `APPLE_CLIENT_SECRET` environment variable. Provider
availability requires a readable, valid PKCS#8 P-256 PEM and valid encryption
configuration, not just the existence of a file. This does not independently
prove that Apple accepts the configured Key ID/Team ID pair.

## Secret installation

`deploy/teavpn/configure_apple_signin.py` runs on the backend as root with the
backend venv Python. Feed a bounded JSON object on **stdin over verified SSH**,
containing `team_id`, `key_id`, `private_key_base64` and
`identity_encryption_key`. Construct this input in local process memory from
the private file; do not put values in shell arguments, command history,
temporary payload files, CI variables/artifacts, terminal output or Git.
Base64 is a transport encoding, not encryption; SSH supplies encryption.
The operator must reuse any existing encryption key and use the same key on
both API hosts. The installer refuses an unexpected encryption-key rotation
or replacement of a different Apple key.

The key directory is root-owned, group `teavpn-api`, mode `0750`; the key is
`0640` so only root and the API group can read it. `/var/www/vpntea/.env`
remains root-owned `0600`; systemd reads it before dropping privileges.
Environment backups are root-only under `/var/backups/teavpn/apple-signin/`.
The installer does not restart services. Configure credentials before preparing
a checked API deployment, whose configuration fingerprint must remain stable.
Deploy on standby first, verify health/ready/providers, then deploy primary.
Check key readability as the API user and inspect only boolean/permission
metadata. Keep the local original outside the repository with mode `0600`.

## Verification

Synthetic tests cover key parsing/curve, Client Secret signature and lifetime,
identity signatures/claims, nonce, PKCE, code-subject mismatch, replay, relay
email, repeated login without email, explicit linking/conflicts, deletion and
retryable/idempotent revocation. These tests do not replace an Apple-issued
authorization code on a physical iPhone. Use a dedicated test account for
deletion; do not delete the owner's paid account as a smoke test.

Official Apple references (checked 9 December 2026):

- [Identity verification](https://developer.apple.com/documentation/signinwithapple/verifying-a-user)
- [Code exchange](https://developer.apple.com/documentation/signinwithapplerestapi/generate-and-validate-tokens)
- [Token revocation](https://developer.apple.com/documentation/signinwithapplerestapi/revoke-tokens)
- [Account deletion](https://developer.apple.com/documentation/technotes/tn3194-handling-account-deletions-and-revoking-tokens-for-sign-in-with-apple)
