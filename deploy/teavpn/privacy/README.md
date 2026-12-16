# Privacy production candidates

Nothing in this directory is installed automatically.

`journald-retention.conf` sets seven days and bounded storage; new nodes get it from
`install_vpn_node.py` together with `ufw logging off`. Existing hosts can apply the log policy through
`../privacy_cleanup_production.sh --apply-config` following
`docs/PRIVACY_CLEANUP_RU.md`, which also covers old backups and retired servers.
Browsing/DNS history collectors were removed from the codebase; the history
records use the reviewed `privacy_history_purge.py` manifest workflow.

`unbound.conf` is a loopback-only recursive DNS candidate. It has no forwarding
zone and disables query/reply/SERVFAIL history; it retains a bounded RAM cache.
Root/authoritative servers and network/hosting providers still process DNS
information. Self-hosting does not establish Guideline 5.4 compliance.

Do not install this resolver or change iOS DNS independently. First prepare all
VPN hops and free-pool configurations, intercept TCP and UDP port 53 to local
resolution, validate DNSSEC/NAT64/IPv6 and fail-closed behaviour, and verify that
no public-DNS fallback or bypass survives. Roll back configuration without
disconnecting existing customers if validation fails. External DNS and HTTPS
probes remain active in the current production configuration; this candidate is
not disclosed as a completed migration.

The independent erasure registry must be provisioned outside the app backup
restore domain and replicated to an independent authority before enabling
`TEAVPN_ERASURE_REGISTRY`. Its key and ledger must survive a complete app/database
restore, with an authenticated latest digest obtained independently. A ledger
copied only inside an old app backup cannot prevent resurrection. Restrict its
access, account for its pseudonymous identifiers in retention, and reconcile
primary/standby views before accepting deletion requests or opening a restored
service. No key is created or deployed by importing the Python module.

`privacy_restore_gate.py apply/check` only accepts isolated loopback restore
databases. Apply the latest independent ledger to revoke restored identities
before promoting that database. The tool deliberately reports
`all_data_erased=false`: it suppresses access and repeats targeted PII erasure,
but it cannot attest destruction of every external backup or legal hold.

`privacy_history_purge.py plan` emits an exact private manifest. An owner-approved
SHA-256 plus a legal-hold review is required for apply. The transaction verifies
every historical document and protects the current account/profile/balance
collections without freezing normal customer traffic. File/backup/provider
deletion requires a separate content-reviewed manifest. No deployment script
automatically calls apply.
