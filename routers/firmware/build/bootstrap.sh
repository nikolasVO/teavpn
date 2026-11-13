#!/bin/sh
# Personalized, fail-closed first boot. Invoked at boot S10, before rpcd/netifd.
set +x
# OpenWrt's shared shell helpers intentionally read optional unset variables.
set -e
umask 077
# SSID limits are measured in UTF-8 bytes, including on multibyte hosts.
LC_ALL=C
export LC_ALL
PROFILE=/etc/teavpn/bootstrap.json
MARKER=/etc/teavpn/bootstrap-applied
ROOT_MARKER=/etc/teavpn/bootstrap-root-applied
TMP_SHADOW=
RADIOS=
IFACES=

collect_radio() {
    case "$1" in ''|*[!a-zA-Z0-9_]*) return 1 ;; esac
    RADIOS="$RADIOS $1"
}
collect_iface() {
    case "$1" in ''|*[!a-zA-Z0-9_]*) return 1 ;; esac
    IFACES="$IFACES $1"
}
disable_radios() {
    if [ -z "$RADIOS" ]; then
        . /lib/functions.sh
        config_load wireless
        config_foreach collect_radio wifi-device
        config_foreach collect_iface wifi-iface
    fi
    for radio in $RADIOS; do uci -q set "wireless.$radio.disabled=1" || :; done
    for iface in $IFACES; do uci -q set "wireless.$iface.disabled=1" || :; done
    uci -q commit wireless >/dev/null 2>&1 || :
}
failed() {
    code=$?
    trap - EXIT HUP INT TERM
    set +e
    [ -z "$TMP_SHADOW" ] || rm -f "$TMP_SHADOW"
    if [ "$code" -ne 0 ]; then
        disable_radios
        logger -t teavpn-bootstrap 'Secure first-boot setup incomplete; Wi-Fi remains disabled' || :
    fi
    exit "$code"
}
trap failed EXIT
trap 'exit 1' HUP INT TERM

[ -f "$PROFILE" ] && [ ! -L "$PROFILE" ]
chmod 600 "$PROFILE"
get() { jsonfilter -i "$PROFILE" -e "@.$1" 2>/dev/null; }
[ "$(get version)" = 1 ]
profile_id=$(get profile_id)
case "$profile_id" in ''|*[!a-f0-9]*) exit 1 ;; esac
[ "${#profile_id}" -eq 16 ]
if [ -f "$MARKER" ]; then
    [ "$(cat "$MARKER")" = "$profile_id" ]
    trap - EXIT HUP INT TERM
    exit 0
fi
ssid=$(get ssid)
psk=$(get psk)
root_hash=$(get root_password_hash)
lan_ip=$(get lan_ip)
country=$(get country)
# jsonfilter adds one line terminator. Check the raw record count as command
# substitution would otherwise discard an illegal trailing newline in a name.
[ "$(get ssid | wc -l)" -eq 1 ]
[ "$(get psk | wc -l)" -eq 1 ]
[ "${#ssid}" -ge 1 ] && [ "${#ssid}" -le 32 ]
[ "$ssid" = "$(printf '%s' "$ssid" | tr -d '\000-\037\177')" ]
wifi_encryption=none
if [ -n "$psk" ]; then
    printf '%s\n' "$psk" | grep -Eq '^[ -~]{8,63}$'
    case "$psk" in ' '*|*' ') exit 1 ;; esac
    wifi_encryption=psk2+ccmp
fi
[ "$lan_ip" = '192.168.32.1' ]
case "$country" in [A-Z][A-Z]) ;; *) exit 1 ;; esac
printf '%s\n' "$root_hash" | grep -Eq '^\$6\$rounds=[1-9][0-9]{3,5}\$[./A-Za-z0-9]{1,16}\$[./A-Za-z0-9]{86}$'

. /lib/functions.sh
uci -q get wireless.radio0 >/dev/null 2>&1 || /sbin/wifi config >/dev/null 2>&1
config_load wireless
config_foreach collect_radio wifi-device
config_foreach collect_iface wifi-iface
[ -n "$RADIOS" ]
disable_radios

# Retrying incomplete Wi-Fi setup must preserve an administrator password
# changed after our initial root provisioning.
if [ -f "$ROOT_MARKER" ]; then
    [ "$(cat "$ROOT_MARKER")" = "$profile_id" ]
else
    TMP_SHADOW=$(mktemp /etc/.shadow.teavpn.XXXXXX)
    awk -F: -v OFS=: -v password="$root_hash" '
      $1 == "root" { $2 = password; count++ }
      { print }
      END { if (count != 1) exit 1 }
    ' /etc/shadow > "$TMP_SHADOW"
    chmod 600 "$TMP_SHADOW"
    mv -f "$TMP_SHADOW" /etc/shadow
    TMP_SHADOW=
    [ "$(awk -F: '$1 == "root" { print $2 }' /etc/shadow)" = "$root_hash" ]
    printf '%s\n' "$profile_id" > "$ROOT_MARKER"
    chmod 600 "$ROOT_MARKER"
fi
current_root=$(awk -F: '$1 == "root" { print $2 }' /etc/shadow)
case "$current_root" in ''|'!'*|'*'*) exit 1 ;; esac

# Configure only the two detected AX3000T bands; disable every pre-existing AP.
radio_2g=
radio_5g=
for radio in $RADIOS; do
    band=$(uci -q get "wireless.$radio.band")
    case "$band" in
        2g) [ -z "$radio_2g" ]; radio_2g=$radio ;;
        5g) [ -z "$radio_5g" ]; radio_5g=$radio ;;
        *) exit 1 ;;
    esac
done
[ -n "$radio_2g" ] && [ -n "$radio_5g" ]
uci -q set network.lan.proto=static
uci -q set "network.lan.ipaddr=$lan_ip"
uci -q set network.lan.netmask=255.255.255.0
uci -q set dhcp.lan.ignore=0
uci -q set dhcp.lan.start=100
uci -q set dhcp.lan.limit=150
uci -q set dhcp.lan.leasetime=12h
# Keep ordinary Wi-Fi on LAN, and give the VPN AP its own bridge and DHCP
# range. The minimal initial image has no Python runtime, so this setup must
# use UCI directly. The final runtime preserves these APs and their secrets.
uci -q set network.teavpn_bridge=device
uci -q set network.teavpn_bridge.name=br-teavpn
uci -q set network.teavpn_bridge.type=bridge
uci -q set network.teavpn_bridge.bridge_empty=1
uci -q set network.teavpn_bridge.ipv6=0
uci -q set network.teavpn=interface
uci -q set network.teavpn.device=br-teavpn
uci -q set network.teavpn.proto=static
uci -q set network.teavpn.ipaddr=192.168.33.1
uci -q set network.teavpn.netmask=255.255.255.0
uci -q set network.teavpn.delegate=0
uci -q set network.teavpn.ip6assign=0
uci -q set dhcp.teavpn=dhcp
uci -q set dhcp.teavpn.interface=teavpn
uci -q set dhcp.teavpn.ignore=0
uci -q set dhcp.teavpn.start=100
uci -q set dhcp.teavpn.limit=150
uci -q set dhcp.teavpn.leasetime=12h
uci -q set dhcp.teavpn.dhcpv6=disabled
uci -q set dhcp.teavpn.ra=disabled
uci -q set dhcp.teavpn.ndp=disabled
uci -q delete dhcp.teavpn.dhcp_option >/dev/null 2>&1 || :
uci -q add_list dhcp.teavpn.dhcp_option=6,192.168.33.1
uci -q set firewall.teavpn_zone=zone
uci -q set firewall.teavpn_zone.name=teavpn
uci -q set firewall.teavpn_zone.network=teavpn
uci -q set firewall.teavpn_zone.input=ACCEPT
uci -q set firewall.teavpn_zone.output=ACCEPT
uci -q set firewall.teavpn_zone.forward=REJECT
# The minimal installer has no VPN engine. Keep its VPN AP local-only until
# the final runtime can enforce the VPN guard and validate account access.
uci -q delete firewall.teavpn_wan >/dev/null 2>&1 || :
for radio in "$radio_2g" "$radio_5g"; do
    uci -q set "wireless.$radio.country=$country"
    if [ "$radio" = "$radio_2g" ]; then
        uci -q set "wireless.$radio.channel=6"
        uci -q set "wireless.$radio.htmode=HE20"
    else
        uci -q set "wireless.$radio.channel=36"
        uci -q set "wireless.$radio.htmode=HE80"
    fi
done
for iface in teavpn_setup_2g teavpn_setup_5g teavpn_direct_5g; do
    case "$iface" in
        teavpn_setup_2g) radio=$radio_2g; ap_ssid=tea_2.4; ap_network=lan ;;
        teavpn_setup_5g) radio=$radio_5g; ap_ssid=$ssid; ap_network=teavpn ;;
        teavpn_direct_5g) radio=$radio_5g; ap_ssid=tea_5; ap_network=lan ;;
    esac
    uci -q delete "wireless.$iface" >/dev/null 2>&1 || :
    uci -q set "wireless.$iface=wifi-iface"
    uci -q set "wireless.$iface.device=$radio"
    uci -q set "wireless.$iface.network=$ap_network"
    uci -q set "wireless.$iface.mode=ap"
    uci -q set "wireless.$iface.ssid=$ap_ssid"
    uci -q set "wireless.$iface.encryption=$wifi_encryption"
    if [ -n "$psk" ]; then
        uci -q set "wireless.$iface.key=$psk"
        uci -q set "wireless.$iface.ieee80211w=1"
    else
        uci -q delete "wireless.$iface.key" >/dev/null 2>&1 || :
        uci -q delete "wireless.$iface.ieee80211w" >/dev/null 2>&1 || :
    fi
    uci -q set "wireless.$iface.disabled=1"
    IFACES="$IFACES $iface"
done
uci -q commit network
uci -q commit dhcp
uci -q commit firewall
uci -q commit wireless
for iface in teavpn_setup_2g teavpn_setup_5g teavpn_direct_5g; do
    [ "$(uci -q get "wireless.$iface.encryption")" = "$wifi_encryption" ]
    if [ -n "$psk" ]; then
        [ "$(uci -q get "wireless.$iface.key")" = "$psk" ]
    else
        if uci -q get "wireless.$iface.key" >/dev/null 2>&1; then exit 1; fi
        if uci -q get "wireless.$iface.ieee80211w" >/dev/null 2>&1; then exit 1; fi
    fi
    case "$iface" in
        teavpn_setup_5g) [ "$(uci -q get "wireless.$iface.network")" = teavpn ] ;;
        *) [ "$(uci -q get "wireless.$iface.network")" = lan ] ;;
    esac
done
# netifd starts later at S20. All APs become usable only after all preceding
# credentials, country, LAN and selected Wi-Fi mode checks have succeeded.
uci -q set "wireless.$radio_2g.disabled=0"
uci -q set "wireless.$radio_5g.disabled=0"
uci -q set wireless.teavpn_setup_2g.disabled=0
uci -q set wireless.teavpn_setup_5g.disabled=0
uci -q set wireless.teavpn_direct_5g.disabled=0
uci -q commit wireless
printf '%s\n' "$profile_id" > "$MARKER"
chmod 600 "$MARKER"
trap - EXIT HUP INT TERM
logger -t teavpn-bootstrap 'Wi-Fi and protected local administrator configured' || :
exit 0
