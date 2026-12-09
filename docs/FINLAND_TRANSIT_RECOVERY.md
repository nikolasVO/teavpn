# Restoring a country exit through an authenticated transit

On 2026-12-01, direct connections from both Russian ingress nodes to the Finnish
exit established TCP but repeatedly stalled during the authenticated tunnel
handshake. The exit itself could reach both independent HTTPS probe origins.
Matching credentials and a reachable TCP port did not prove a working tunnel.

Changing only TLS fingerprints or socket MSS values did not yield a reliable
direct connection. An isolated client routed the existing Finnish VLESS hop
through the existing German VLESS hop and returned the approved Finnish exit
address in six consecutive checks on each ingress. The final country remained
Finland. Germany is the transit, so the extra hop increases connection setup time.

The reproducible configuration change is local to the root-owned relay role:

```python
role['countries']['FI'][0]['streamSettings'].setdefault('sockopt', {})[
    'dialerProxy'
] = 'tea-exit-de-0'
```

`apply_relay` copies this hop into the main configuration. `ExitProbes` copies
the same hop and the referenced German outbound into its isolated probe core.
The transit must not itself refer to the Finnish hop or another proxy that
returns to it. Validate the complete generated configuration with the installed
Xray binary before applying it.

The deployed Xray API exposes StatsService and RoutingService. HandlerService
is absent, and the node controller permits live updates only for exact-domain
routing changes. A transport change therefore uses the normal validated
node-control sync and restarts the Xray process on that ingress. Apply one
ingress at a time, retaining the other for connections during the restart.

Back up the role and configuration privately. Verify all countries and all
public transports after each ingress. Confirm the authenticated canary reports
the actual Finnish exit, rather than merely the saved Finnish preference or a
healthy German reserve. Confirm local country-probe timestamps keep advancing.

The role is the authority for internal exit hops; public API templates contain
the ingress connection and do not require a separate copy of this internal hop.
For rollback, restore the previous relay role and sync the current entitlement
manifest. Do not restore an old entitlement list or a stale full configuration.

If the German transit fails, the Finnish hop also fails. The existing country
health state machine then selects an approved available reserve. This repair
does not create an independent same-country backup or establish the underlying
network operator responsible for the direct-path failure.
