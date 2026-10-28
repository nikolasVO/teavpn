> Historical document imported from the supplied backend archive.
> The described production features are NOT present in the supplied source.
> See `../docs/INTEGRATION_STATUS.md` for the actual state.

# VPN TEA - Server Fix PRD

## Problem Statement
VPN service (vpntea.store) on server 167.17.182.242 generates OpenVPN certificates but they don't work. Clients connect successfully (TLS handshake) but no internet traffic passes through the tunnel. Connection drops after 120 seconds (keepalive timeout).

## Architecture
- Backend: Python FastAPI on port 8001
- Frontend: React (static build via Nginx)
- Database: MongoDB (vpntea_production)
- VPN: OpenVPN (UDP 50443, TCP 1194)
- Web: Nginx reverse proxy + SSL
- Telegram Bot: integrated with backend

## Root Cause Analysis (2026-03-04)

### Primary Issue: UFW Firewall Blocking VPN Forwarding
- **`/etc/ufw/before.rules`** had NO forwarding rules for VPN interfaces (vpn-main, vpn-tcp)
- **dmesg** showed: `[UFW BLOCK] IN=vpn-main OUT=eth0 SRC=10.28.0.2 DST=...`
- Data from VPN clients was decrypted and placed on tun interface, but kernel forwarding was blocked by UFW

### Secondary Issues
1. **Missing NAT rule for TCP VPN** - Only 10.28.0.0/22 had MASQUERADE, not 10.29.0.0/22
2. **rp_filter=2** on VPN interfaces (strict reverse path filtering) in `/etc/sysctl.d/10-network-security.conf`
3. **Duplicate NAT rules** - 4 identical MASQUERADE rules added manually
4. **vpn-tcp443 service crash loop** - Port 443 conflict with Nginx
5. **Client configs missing `data-ciphers`** directive
6. **Backend couldn't generate local server certs** - Only remote servers (KZ-1, DE-1) were configured

## What Was Fixed (2026-03-04)

### Server Configuration
- [x] Added VPN forwarding rules to `/etc/ufw/before.rules` (persistent)
- [x] Added NAT MASQUERADE for both 10.28.0.0/22 and 10.29.0.0/22
- [x] Set rp_filter=0 in `/etc/sysctl.d/10-network-security.conf`
- [x] Created systemd service `fix-vpn-rp-filter.service` to fix rp_filter after OpenVPN restart
- [x] Cleaned up duplicate NAT rules
- [x] Disabled vpn-tcp443 service (port conflict with Nginx)
- [x] Updated OpenVPN server configs with `data-ciphers` and `verb 4`

### Backend Code
- [x] Added `generate_local_ovpn_config()` in `services/provisioning.py`
- [x] Added local server (167.17.182.242) to MongoDB servers collection
- [x] Updated `vpn_provisioner.py` template with `data-ciphers`
- [x] Backend now generates real certs for local server using Easy-RSA

### Generated Test Configs
- UDP: `/var/www/vpntea/ovpn_configs/vpntea_fixed_20260304_155819_udp.ovpn`
- TCP: `/var/www/vpntea/ovpn_configs/vpntea_fixed_20260304_155819_tcp.ovpn`

### tls-crypt Added (2026-03-04)
- [x] Generated static key `/etc/openvpn/server/tc.key`
- [x] Added `tls-crypt` to all server configs
- [x] Updated `generate_local_ovpn_config()` to embed tls-crypt key
- [x] All new certificates auto-include tls-crypt key
- **NOTE:** Old configs without tls-crypt will NO LONGER work

### SNI Routing on Port 443 (2026-03-04)
- [x] Nginx `stream` module with `ssl_preread` on port 443
- [x] vpntea.store/www.vpntea.store → Nginx HTTPS (127.0.0.1:8443)
- [x] Everything else (no SNI) → OpenVPN TCP (127.0.0.1:4443)
- [x] New OpenVPN instance `vpn-tcp443` on subnet 10.30.0.0/22
- [x] NAT and forwarding rules added for 10.30.0.0/22
- [x] Test configs: UDP, TCP-1194, TCP-443, MULTI (auto-fallback)

### MTU/mssfix Fix (2026-03-04)
- [x] Removed invalid `push "mssfix 1360"` (client rejects with error)
- [x] Added `tun-mtu 1400` + `mssfix 1360` to both server AND client configs
- [x] Added iptables TCPMSS clamp-to-pmtu in mangle FORWARD chain
- [x] Removed `fragment 1400` (caused FRAG_TEST not implemented error on OpenVPN Connect)

### VERIFIED WORKING (2026-03-04)
- XRay VLESS+REALITY (port 2053): ✅ WORKS on dom.ru DPI — confirmed by user
- OpenVPN UDP (port 50443): ✅ WORKS on ISPs without DPI
- OpenVPN TCP-443 (via stunnel): ✅ WORKS as fallback
- Recommended client: **Hiddify** (macOS/iOS/Android, open-source)

### XRay VLESS+REALITY (2026-03-04)
- [x] Installed Xray v26.2.6 with VLESS+REALITY protocol
- [x] Configured with google.com as camouflage target
- [x] Port 2053 (direct) + Port 443 (via Nginx SNI routing)
- [x] DPI sees: normal TLS handshake to www.google.com
- [x] BBR TCP congestion control enabled
- [x] Client link generated for iOS/Android/macOS

## Architecture (Final)
```
Port 443 (Nginx stream + ssl_preread):
  SNI vpntea.store     → Nginx HTTPS (8443) → site/API
  SNI www.google.com   → Xray VLESS+REALITY (2053) ← ОБХОД DPI
  SNI default/none     → stunnel (5443) → OpenVPN TCP (4443)

Port 2053: Xray VLESS+REALITY (direct)
Port 50443: OpenVPN UDP (for ISPs without DPI)
```

### XRay Admin Panel + API (2026-03-04)
- [x] Backend: `/api/admin/xray/*` - full CRUD (create/list/delete/toggle/extend clients)
- [x] Backend: `/api/admin/xray/sync-config` - sync DB with xray config.json
- [x] Backend: `/api/sub/{token}` - subscription URL for Hiddify auto-update (base64 encoded)
- [x] Frontend: `/xray-admin` - standalone admin page with dark theme
- [x] Per-user UUID generation, auto xray config reload on changes
- [x] Each client gets: vless link (443 + 2053) + subscription URL

### Admin URLs
- Main dashboard: https://vpntea.store/admin
- XRay management: https://vpntea.store/xray-admin
- Credentials: [REMOVED — set privately; historical credentials are not part of this delivery]

### Admin Panel Verification (2026-03-04)
- [x] All 30 admin API endpoints tested: **30/30 = 200 OK**
- [x] Fixed alerts/create ObjectId serialization error
- [x] All services running: backend, nginx, xray, openvpn-udp, openvpn-tcp, stunnel, mongodb

### Traffic Tracking (2026-03-04)
- [x] Xray stats API enabled (port 10085, per-user uplink/downlink)
- [x] `GET /api/admin/xray/traffic` - per-user traffic stats
- [x] `POST /api/admin/xray/traffic/save` - persist stats to DB
- [x] Traffic column added to xray-admin.html
- [x] Config auto-generates unique email per user for stats tracking

### Telegram Bot + Xray (2026-03-04)
- [x] `/newvpn` - creates Xray VPN, sends vless link + subscription URL
- [x] `/myvpn` - shows existing VPN link
- [x] `/vpnstatus` - shows status, expiry, traffic usage
- [x] Webhook set: https://vpntea.store/api/telegram/webhook
- [x] Auto-creates xray client, updates config, restarts xray

## Backlog / Next Steps
- P2: Add WireGuard support
- P3: Auto-expire cron job for xray clients
- P3: Traffic limit enforcement (auto-disable on limit)
