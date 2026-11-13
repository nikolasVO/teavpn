# Stable runtime updater

This is a one-shot recovery/installation program, not a resident service. It
updates allowlisted TeaVPN program/UI files only. It never invokes sysupgrade,
writes a firmware partition, installs init scripts, changes subscriber settings,
or restarts network/Wi-Fi/Xray. Full OS power-loss recovery is a separate feature.

`launch --release ID --campaign ID` runs detached from the fleet worker. Its
short-lived shell supervisor invokes `updater.py install` and recovers/restarts
the previous enabled services if the installer is killed, including by OOM.
Python enforces a 900-second installation deadline and rolls back on timeout.
The shell waits two seconds before Python imports, freeing the parent worker's
memory first. The installer uses the
private fleet bearer and configured HTTPS server; no URL/command can be supplied
by a job. Server endpoints return exact base64 manifest/signature bytes, then
individual bounded files. `usign` verifies an embedded, root-owned public key.
The manifest targets an exact board/OpenWrt release and monotonic sequence.

Persistent state, verified payloads and backups live on overlay under
`/etc/teavpn/ota/` (0700). Downloads never use router tmpfs. A lost connection
discards only the incomplete file. Completed files are checked and reused after
reconnect. Transient outages or low resources defer with persistent exponential
backoff from 60 seconds to one hour, without a lifetime retry limit. A signature,
hash, compatibility, or local health failure suppresses that release; a new
release ID is required. The server must keep failed releases withdrawn.

Before applying, a durable maintenance marker blocks the stable CGI wrapper.
The controller is stopped; native service is stopped only when its binary is
updated. Existing worker/state locks drain mutations. Every previous file is
backed up and fsynced, then the write-ahead transaction is fsynced before live
replacements. Files and directory renames are fsynced. Settings are excluded.
Compilation first raises a private 120-second PID-bound scheduler flag and waits
for the worker lock, so cloud Python cannot allocate memory concurrently. ucode
modules are mirrored under their real names and compiled through an import
wrapper, resolving relative dependencies and exports without executing code.

`teavpn-ota` START16 runs `updater.py recover` synchronously before native17 and
controller18. Both init scripts must also call recover before any manual start.
An interrupted installing/awaiting-health transaction restores all previous
files, including permissions and absence of newly added files. Recovery is
repeatable if power is interrupted again. Inability to validate/restore backups
leaves `recovery-blocked`; init scripts refuse to start mixed TeaVPN code. The
base network remains independent. This cannot repair physically damaged flash.

Services intentionally restarted by the installer can call recovery while its
flock is held in write-complete awaiting-health/rolled-back/own-committed phases,
or when no maintenance exists and the live generation has not been changed.
The local health check requires a responsive TeaVPN ubus controller and several
fresh, well-formed prepared status snapshots. It does not depend on WAN, cloud
availability or subscription validity. Commit is durable before its sequence
watermark; recovery repairs a cut between those writes. A failed candidate is
rolled back and quarantined, rather than repeatedly installed on each boot.

`updater.py status` prints only public IDs/progress/fixed errors. Successful
`recover`/`status` exit 0 even when the last installation rolled back; `install`
exits 1 for failed/rolled-back states, and lock contention exits 75.

Required image integration: Python during this migration phase, usign, ucode,
ubus, trusted public keys, enabled START16 recovery hook, CGI maintenance guard,
native/controller recovery guards, and the fleet dispatcher. Updating these
stable recovery components is deliberately outside runtime payload scope.
