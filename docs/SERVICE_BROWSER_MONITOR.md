# Central public-service browser monitor

The monitor opens a reviewed public scenario in a fresh Chromium session through
one approved exact-IP egress. It never uses a customer's PINNED routes, account,
cookies, UUID or browser history. Login, purchase, form submission and CAPTCHA
bypass are outside its scenarios. The scheduler, confirmations and diagnostic
health are implemented in `production/api/services/pinned_ru/service_monitor.py`.

## Process and network boundary

`service_probe.daemon` is the only coordinator. Its Mongo operator file and
dedicated SSH identity remain root-only outside the browser namespace. Each job
creates a disposable Linux network namespace with loopback only; kernel-created
fallback tunnel interfaces must remain down. The renderer and loopback CONNECT
adapter run as different non-root users with empty supplementary groups,
`no_new_privs` and an empty capability bounding set.

The trusted supervisor retains `CAP_SETPCAP` only so `setpriv` can drop the child
capability bounding set. The deployed unit includes this requirement; a missing
capability fails closed before proxy readiness.

The renderer can reach only the authenticated loopback adapter. The adapter's
private UNIX socket connects to a broker outside the namespace. UNIX peer
credentials, directory permissions and per-job authentication prevent other
users from borrowing the transport. No public listening proxy is installed.

The broker invokes a new, dedicated SSH identity. Every egress authorizes only
the forced `/usr/local/sbin/teavpn-service-probe-connect` command, source
`193.106.175.36`, with `restrict,no-agent-forwarding,no-port-forwarding,no-pty`.
The connector accepts one framed hostname/port443 request, validates every DNS
A/AAAA answer as public, and connects the exact validated literal IP. DNS cannot
change the address between validation and connection. SSH verifies pinned host
keys. The existing operator SSH private key stays on the operator's machine.

Chromium validates normal public TLS certificates end to end. The connector does
not terminate TLS. GET/HEAD, HTTPS443, approved domain boundaries, four redirects,
subresources, service workers and WebSockets are checked in the renderer. QUIC
and non-proxied WebRTC are disabled. The empty namespace also prevents a browser
feature or compromise from creating an alternate direct connection.

Before each scenario, the same browser context and proxy navigate to
`https://teavpn.cc/api/pinned-ru/egress-observation`. The final URL must remain
exactly that controlled endpoint, its source marker must match, and its reported
public IP must equal the root-approved egress IP. A mismatch produces
`NETWORK_ERROR`, not a service restriction. The Nginx endpoint returns its own
socket peer address with no-store and ignores forwarded headers.

One worker instance is protected by a root-owned runtime-directory lock opened
with `O_NOFOLLOW`. Defaults are one global job, eight TLS streams, 80 browser
requests, 4 MB per connector direction, 16 MB per job, 30-second scenario budget
with a bounded supervisor/cleanup deadline. The unit enforces 768 MiB, 40% CPU,
256 tasks and 2048 file descriptors. Cleanup uses pinned kernel pidfds and an
exact owned namespace identity; numeric PID reuse cannot redirect its signals.

## Profiles and honest results

The API and worker share root-owned
`/etc/teavpn/service-probe-profiles.json`. The source registry is
`shared/network/service-probes/profiles.json`. All initial 50 rows are
`UNVERIFIED`; Ozon and Wildberries enable safe public catalog attempts. The
remaining rows are disabled pending an actual reviewed public-function scenario.
HTTP 200 or a main page alone never produces `AVAILABLE`. Catalog success requires
the reviewed heading, distinct visible product links, prices and all registered
essential API checks. An unverified scenario stays `INCONCLUSIVE` even when those
features are observed.

A profile promotion requires a retained actual browser receipt with the matching
scenario-definition digest, approved observed egress IP, completed public
function and operator-reviewed selectors. Bump its revision and record the real
verification evidence SHA. A syntactically valid hash or a manually set
`VERIFIED` flag is not evidence. Never label the other profiles verified by
copying an Ozon/Wildberries receipt.

An explicit visible VPN restriction is distinct from an unexplained 403, CAPTCHA,
rate limiting, auth requirement, partial failure or network error. A VPN mention
in a footer is not a restriction. Backend confirmation requires the initial
suspicion plus two additional distinct checks at least 60 seconds apart and a
trusted working comparison with the same profile and browser environment.
Ordinary RU checks run every 30 minutes; ambiguous outcomes back off. Stale and
fresh last-success states remain distinct from confirmed service denial.

Blocked public dependency domains may be reported as bounded
`blocked_subresource` candidates. They contain a canonical domain and evidence
digest, never URL paths, query strings, HTML or cookies. They are unverified
metadata and cannot broaden mandatory routing. Explicit root-registry `auto-*`
profiles may be observed separately; applying additional routing still requires
the signed/native contract and applied gateway receipts.

## Deployment order

1. Review the exact source hashes, run focused tests and the Linux browser and
   cleanup fixtures below. Capture legacy Xray/gateway/API main PIDs and config
   hashes before each host's change.
2. On the primary only, create `/etc/teavpn/service-probes/ssh` root 0700 and generate
   a new Ed25519 `monitor` key there, root 0600. Keep its nonce/owner marker and
   public fingerprint. Never upload an existing operator private key.
3. Use `deploy/teavpn/install_service_probe.py` with a private stdin request:
   `action=capture`, `role=egress|worker`, then `action=apply`, an unused nonce,
   the exact capture and the exact allowlisted base64 file bundle. It refuses
   stale CAS, symlinks, unsafe parents, changed legacy runtime and nonce reuse.
   It preserves every existing authorized-key byte, creates root-only backups,
   writes atomically with fsync and rolls back only its exact owned writes.
   Updates may preserve an identical authorized-key file. Do not force a CAS.
4. Egresses receive only `service_probe/{__init__,guard,egress}.py`, the forced
   wrapper, root 0600 connector config and the additional restricted public key.
   Primary receives the full worker package, root 0644 shared profiles, private
   worker/egress configs and dedicated pinned public known_hosts. Config examples
   are templates; validate actual exact egress addresses before installing them.
5. Create distinct `teavpn-proxy`/`teavpn-browser` system users with nologin and no
   home. Precreate root-owned `/run/netns` and runtime directory. Install a separate
   Python 3.10 venv under `/opt/teavpn/service-probes-venv` using
   `production/requirements.service-probes.txt`; download only matching Chromium
   into `/opt/teavpn/playwright-browsers`. Inspect native missing libraries and
   install only needed dependencies, with no distribution upgrade.
6. Verify the source, venv, interpreter and browser cache are readable/traversable
   by both unprivileged users. New public directories need explicit 0755 after
   creation even under root umask 077. Identity, Mongo credentials and private
   proxy directories remain0600/0700. Confirm API service user can read profiles.
7. Install the unit inert. Do not start the daemon before the matching API queue
   backend and root service-health helpers have passed rollout checks. The
   worker's API package path is `/opt/teavpn/current/api` and its pure package is
   loaded without importing the web server's `services/__init__`.
8. First run `service_probe.diagnose` in a transient systemd unit with the same
   capabilities, filesystem protection and resource limits as the committed
   worker unit. Test Ozon/Wildberries through RU3/RU4/selected foreign egress.
   Record actual classification and observed IP; a challenge is not permission
   to bypass it. This checks the production systemd boundary beyond privileged
   Docker fixtures.
9. Only after successful readiness checks and backend/root-helper deployment,
   reload systemd and start the reviewed monitor unit. Verify one worker/global
   lease, fresh queue completions, sanitized Mongo evidence and unchanged legacy
   PIDs/config. Customer keys and gateway enrollment are never modified here.

`service_probe.diagnose --service ozon-ru --egress RU3` runs one registered public
job without Mongo writes or queue scheduling. It must still execute inside the
bounded systemd context. The normal daemon owns queue lease heartbeats and
submits only sanitized results through the internal Python backend API.

Rollback stops only the monitor unit and its recorded namespaces. Restore exact
owned files from `/var/backups/teavpn/service-probes/<nonce>/<role>` using current
hash CAS. Remove only the exact dedicated authorized-key line after comparing
the current file; preserve other keys and manual edits. Remove the private
identity only after all corresponding egress authorizations are removed. Never
stop/reconfigure legacy Xray or the customer strict gateway to roll back a
browser monitor.

## Reproducible checks

Focused checks:

```sh
.venv/bin/python -m pytest -q production/tests/test_service_probe_worker.py production/tests/test_service_probe_installer.py
```

The opt-in Linux fixtures use an owned Docker container with no external network,
a generated fixture-only TLS SPKI, synthetic catalog HTML and no project secrets.
The production renderer keeps normal TLS verification. Build using the pinned
official Playwright image and `production/tests/fixtures/service_probe/Dockerfile`.
Mount only `deploy/teavpn/service_probe` read-only at `/opt/worker/service_probe`
and the chosen integration script read-only under `/opt/tests`. Run with
`TEAVPN_BROWSER_FIXTURE=1`, `--network none --privileged --memory 768m --cpus .4
--pids-limit 256 --shm-size 256m`. The entrypoint runs
`integration_service_probe_browser.py`; the cleanup regression uses
`--entrypoint python /opt/tests/integration_service_probe_cleanup.py`.

The real Chromium fixture covers public catalog success, HTTP 200 explicit VPN
stub, ordinary 403, CAPTCHA, 429, auth, failed essential API, redirect to metadata,
private subresource, harmless VPN footer, oversized response and slow response.
It checks denied direct sockets, required proxy authentication and removal of
every own namespace/process/temp file. The cleanup regression checks a foreign
PID survives a namespace mismatch and a lock symlink cannot alter its victim.
Installer tests inject stale CAS, replace-success/fsync-failure and concurrent
writer conflicts, and verify root umask 077 does not hide public package dirs.

References: [Playwright network isolation hooks](https://playwright.dev/python/docs/network),
[browser context and service workers](https://playwright.dev/python/docs/api/class-browsercontext),
[Chromium sandbox](https://playwright.dev/python/docs/api/class-browsertype),
[official Docker guidance](https://playwright.dev/python/docs/docker).
