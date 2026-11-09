# TeaVPN infrastructure extension

## Baseline and compatibility boundaries

The existing FastAPI/Motor/MongoDB application, authentication, billing, Xray
controller, native Android core and OpenWrt controller remain authoritative.
Android/router country selection currently issues one direct VLESS/XHTTP/TLS
outbound. The public subscription template separately includes RU bridges,
foreign direct transports and a leastPing balancer. REALITY/Vision and
XHTTP/TLS already exist; HTTP/2 is a transport option, not a new protocol.

The extension uses separate `vpn_infra_*` collections. It does not modify
legacy server records, UUIDs, subscriptions, balances or Xray templates.
`TEAVPN_ROUTING_POLICIES` defaults to false. When enabled, only an effective
administrator assignment changes configuration issuance. An assigned but
unusable route fails closed rather than falling back into the legacy pool.

## Implementation sequence

1. Add strict server/endpoint, route, group and assignment models; additive
   indexes; protected administrator APIs; transactional preview/apply/rollback.
2. Add protocol compilation, deployment attestations, encrypted credential
   storage and operator-only fixed-exit relay configuration. Preserve legacy
   bridge clients and routing rules.
3. Resolve country-scoped assignments in order device, user, group, paid plan,
   global. Derive device/platform, plan and membership from trusted database
   records. Permit only explicit administrator fallback routes.
4. Integrate at the existing authenticated router/native configuration and
   subscription distribution boundaries after entitlement checks. Existing
   clients continue to receive their supported single Xray outbound.
5. Add the infrastructure administrator UI, measured monitoring, staged
   diagnostics and explicitly consented anonymous network reports.
6. Verify compatibility, policy/RBAC isolation, failover bounds and rollback;
   prepare a disabled-by-default release with an explicit canary procedure.

## External verification boundaries

No protocol is declared to pass a strict allowlist based on its name. End to
end VPN and transit checks, packet loss, throughput and client-network
reachability require actual measurements. Missing measurements remain null.
Native iOS has no working phone VPN core in this repository. Native Android
and router firmware currently accept Xray VLESS, not AmneziaWG profiles.
AWG issuance must remain blocked for an unsupported engine. Hardware package
compatibility and throughput require testing on the actual AX3000T image.

Previously downloaded third-party profiles remain usable until their server
credentials are revoked; changing subscription output alone cannot revoke
them. Credential revocation must be a separate explicit operator action.
