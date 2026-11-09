#!/usr/bin/env python3
"""Check the current Wi-Fi API against real ARM64 OpenWrt UCI, offline only.

Run in teavpn-rd23-runtime-smoke:25.12.6 with --network=none, this file mounted
as /smoke.py and the reviewed current api.py at /usr/lib/teavpn/api.py:ro.
Set TEAVPN_WIFI_API_SMOKE=1. Only the disposable container's UCI files change;
the physical-radio reload command is replaced by a recorder.
"""
import json
import os
from pathlib import Path
import subprocess
import sys
from types import SimpleNamespace


def main():
    if (sys.platform != "linux" or os.environ.get("TEAVPN_WIFI_API_SMOKE") != "1"
            or not Path("/.dockerenv").exists()):
        raise SystemExit("Run only in the documented disposable OpenWrt container")
    sys.path.insert(0, "/usr/lib/teavpn")
    import api
    import core
    Path("/tmp/.uci").mkdir(parents=True, exist_ok=True)
    for value in Path("/tmp/.uci").glob("*"):
        if value.is_file(): value.unlink()
    Path("/etc/config/wireless").write_text("""config wifi-device 'radio0'
 option type 'mac80211'
 option band '2g'
config wifi-device 'radio1'
 option type 'mac80211'
 option band '5g'
config wifi-iface 'ap_2g'
 option device 'radio0'
 option mode 'ap'
 option network 'lan'
 option ssid 'Synthetic 2g'
 option encryption 'psk2+ccmp'
 option key 'Synthetic-WPA-Fixture-Key'
 option ieee80211w '1'
config wifi-iface 'ap_5g'
 option device 'radio1'
 option mode 'ap'
 option network 'lan'
 option ssid 'Synthetic 5g'
 option encryption 'psk2+ccmp'
 option key 'Synthetic-WPA-Fixture-Key'
 option ieee80211w '1'
""")
    Path("/etc/shadow").write_text("root:$6$rounds=100000$PublicFixture$" + "A" * 86 + ":20000:1:99999:7:::\n")
    Path("/etc/shadow").chmod(0o600)
    shadow = Path("/etc/shadow").read_bytes()
    reloads = []

    def get(option):
        result = subprocess.run(["uci", "-q", "get", "wireless." + option], capture_output=True, text=True, timeout=5)
        return result.stdout.rstrip("\n") if result.returncode == 0 else None

    def metadata():
        return {band: ("ap_" + band, {key: value for key in ("device", "ssid", "encryption", "key", "ieee80211w")
                                    if (value := get("ap_" + band + "." + key)) is not None})
                for band in ("2g", "5g")}

    def command(arguments, **kwargs):
        if arguments == ["/sbin/wifi", "reload"]:
            reloads.append(True)
            return SimpleNamespace(returncode=0, stdout="", stderr="")
        return core.command(arguments, **kwargs)

    api.wireless_config, api.command = metadata, command
    checks = []
    def require(condition, message):
        if not condition: raise AssertionError(message)
    def apply(**fields):
        api.update_wifi({"ssid2g": "Synthetic 2g", "ssid5g": "Synthetic 5g", **fields})
        require(Path("/etc/shadow").read_bytes() == shadow, "Wi-Fi update changed administrator password")

    def protected_to_open_removes_key_and_pmf():
        apply(security="open")
        for band in ("2g", "5g"):
            require(get("ap_" + band + ".encryption") == "none", "Open mode not applied")
            require(get("ap_" + band + ".key") is None and get("ap_" + band + ".ieee80211w") is None,
                    "Open mode retained a WPA key or PMF")

    def save_open_without_password_preserves_open_mode():
        apply()
        require(get("ap_2g.encryption") == get("ap_5g.encryption") == "none", "Save changed open mode")

    def open_to_protected_accepts_exactly_eight_characters():
        apply(security="protected", password="12345678")
        for band in ("2g", "5g"):
            require(get("ap_" + band + ".encryption") == "psk2+ccmp", "WPA2 mode not applied")
            require(get("ap_" + band + ".key") == "12345678", "Eight-character key not retained")

    def preserve_protected_key_when_password_omitted():
        apply(security="protected")
        require(get("ap_2g.key") == get("ap_5g.key") == "12345678", "Save replaced the protected key")

    def invalid_short_password_never_mutates_config_or_admin():
        before = Path("/etc/config/wireless").read_bytes()
        count = len(reloads)
        try:
            apply(security="protected", password="1234567")
        except core.Error:
            pass
        else:
            raise AssertionError("Seven-character key accepted")
        require(Path("/etc/config/wireless").read_bytes() == before, "Rejected password changed Wi-Fi")
        require(len(reloads) == count, "Rejected password reloaded Wi-Fi")
        require(Path("/etc/shadow").read_bytes() == shadow, "Rejected password changed administrator")

    def omitted_mode_preserves_mixed_band_security():
        core.command(["uci", "set", "wireless.ap_5g.encryption=none"])
        core.command(["uci", "-q", "delete", "wireless.ap_5g.key"])
        core.command(["uci", "commit", "wireless"])
        apply()
        require(get("ap_2g.encryption") == "psk2+ccmp" and get("ap_5g.encryption") == "none", "Mixed modes were replaced")

    for test in (protected_to_open_removes_key_and_pmf, save_open_without_password_preserves_open_mode,
                 open_to_protected_accepts_exactly_eight_characters, preserve_protected_key_when_password_omitted,
                 invalid_short_password_never_mutates_config_or_admin, omitted_mode_preserves_mixed_band_security):
        try:
            test(); checks.append({"check": test.__name__, "passed": True})
        except Exception as error:
            checks.append({"check": test.__name__, "passed": False,
                           "error": str(error) if isinstance(error, AssertionError) else type(error).__name__})
    result = {"passed": all(row["passed"] for row in checks), "checks": checks, "native_openwrt_arm64": True,
              "real_uci": True, "admin_password_unchanged": Path("/etc/shadow").read_bytes() == shadow,
              "physical_radio_reload": False, "network_used": False, "credentials_printed": False}
    print(json.dumps(result))
    return 0 if result["passed"] else 1


if __name__ == "__main__": raise SystemExit(main())
