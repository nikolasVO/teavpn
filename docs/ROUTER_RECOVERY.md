# Recovery from a sustained tunnel outage

The router automatically restarts a stalled local VPN tunnel when a fresh check
confirms that the Internet connection works while authenticated VPN checks fail.
The lease must still be valid for the selected country and configuration.

Recovery requires at least three failures spanning at least 40 seconds, a latest
check no older than 45 seconds, and a 120-second cooldown between attempts.
Gaps in checks reset the failure series. Losing the WAN, switching country or
configuration, and stale evidence prevent recovery.

Previously the age of the first failure was also capped at five minutes. A
continuous outage could exceed that cap and then never qualify for recovery
again. The cap now applies only to the freshness of the latest check; a fresh,
confirmed outage remains eligible after five minutes.

Regression tests cover sustained outages, stale checks, WAN loss and cooldowns.
The signed runtime update includes both the current controller and worker so
routers that missed an earlier controller fix can update directly.

Health history also records failures and recovery of the separate RU-only pool.
`probe-health.json` and the bounded, private `probe-events.json` include
`ru_available`. When foreign fallback works but the RU-only pool fails, the
reason is `ru_unavailable`, `connected` remains true, and the tunnel recovery
counter stays zero. Returning to a healthy RU pool produces a recovery event;
steady successful probes do not fill the history.

The controller sends path failures to syslog at warning priority and recovery
at notice priority. Recovery messages no longer appear as daemon errors through
procd's stderr capture. Firmware builds explicitly include `ucode-mod-log`;
runtime-update preflight verifies the controller's imports before installation.
