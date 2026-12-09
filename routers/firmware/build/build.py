#!/usr/bin/env python3
"""Build and verify a TeaVPN image for AX3000T RD23 with Xiaomi's bootloader.

This program only works with local build files and official HTTPS downloads.
It never connects to, changes, or flashes a router.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import stat
import subprocess
import sys
import tarfile
import tempfile
import urllib.request

HERE = Path(__file__).resolve().parent
FIRMWARE = HERE.parent
LOCK_PATH = HERE / "release-lock.json"
STRICT_CORE_LOCK_PATH = (HERE.parents[2] / "shared/network/persistent-fakedns/core-lock.json"
                        if len(HERE.parents) > 2 else Path("/inputs/strict-core-lock.json"))
STRICT_CORE_ARTIFACT = "xray-teavpn-26.10.21-linux-arm64"
STRICT_CORE_VERSION = "26.10.21-teavpn-persistent-fakedns-v1"
STRICT_CORE_METADATA = Path("usr/share/teavpn/strict-core.json")
DEFAULT_ARTIFACTS = FIRMWARE / "artifacts"
FORBIDDEN_NAMES = {".git", ".env", "node_modules", "__pycache__", ".DS_Store", "tests"}
FORBIDDEN_SUFFIXES = {".pyc", ".pyo", ".pem", ".key", ".p12", ".map"}
REQUIRED_OVERLAY = (
    "etc/init.d/teavpn", "etc/init.d/teavpn-fleet", "etc/teavpn/defaults.json", "www/cgi-bin/teavpn",
    "etc/uci-defaults/90-teavpn", "usr/lib/teavpn/networking.py",
    "etc/hotplug.d/iface/95-teavpn-dhcp-recheck",
    "usr/lib/teavpn/devices.py",
    "etc/hotplug.d/iface/96-teavpn-devices", "usr/lib/teavpn/firewall-hook", "lib/upgrade/keep.d/teavpn",
    "etc/init.d/teavpn-xray", "usr/lib/teavpn/xray-launch", "usr/lib/teavpn/xray-gate.uc",
    "usr/lib/teavpn/controller.uc", "usr/lib/teavpn/state.uc", "usr/lib/teavpn/read-api.uc",
    "usr/lib/teavpn/worker.py", "usr/lib/teavpn/cgi.py", "usr/lib/teavpn/fleet_agent.py", "usr/lib/teavpn/resilience.py",
    "usr/lib/teavpn/fleet-controller.uc", "usr/lib/teavpn/service_console.py",
    "etc/hotplug.d/iface/97-teavpn-controller",
    "usr/lib/teavpn/portal.py", "usr/lib/teavpn/portal-api.uc", "etc/uci-defaults/91-teavpn-portal",
    "www/teavpn-portal/index.html", "www/teavpn-portal/cgi-bin/teavpn-portal",
    "www/teavpn-portal/cgi-bin/teavpn-captive-redirect",
    "etc/init.d/teavpnd",
    "etc/init.d/teavpn-ota", "usr/libexec/teavpn-ota/updater.py", "usr/libexec/teavpn-ota/launch",
    "etc/teavpn/ota-keys/stable-2026.pub",
)
REQUIRED_PACKAGES = {"xray-core", "python3-light", "python3-urllib", "python3-openssl", "uhttpd", "luci", "kmod-nft-tproxy", "kmod-nft-socket", "ip-full",
                     "ucode", "ucode-mod-fs", "ucode-mod-ubus", "ucode-mod-uloop", "ucode-mod-rtnl", "ucode-mod-digest", "ucode-mod-math", "ucode-mod-log",
                     "libubus20251202", "libubox20260213", "libblobmsg-json20260213", "libjson-c5", "usign"}
REQUIRED_EXECUTABLES = ("etc/init.d/teavpn", "etc/init.d/teavpn-fleet", "www/cgi-bin/teavpn",
                       "etc/hotplug.d/iface/95-teavpn-dhcp-recheck", "etc/hotplug.d/iface/96-teavpn-devices",
                       "usr/lib/teavpn/firewall-hook", "etc/init.d/teavpn-xray", "usr/lib/teavpn/xray-launch",
                       "etc/hotplug.d/iface/97-teavpn-controller", "etc/uci-defaults/91-teavpn-portal",
                       "www/teavpn-portal/cgi-bin/teavpn-portal", "www/teavpn-portal/cgi-bin/teavpn-captive-redirect",
                       "etc/init.d/teavpnd", "etc/init.d/teavpn-ota", "usr/libexec/teavpn-ota/launch")


def sha256(path):
    digest = hashlib.sha256()
    with Path(path).open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def read_json(path):
    return json.loads(Path(path).read_text(encoding="utf-8"))


def write_json(path, value):
    Path(path).write_text(json.dumps(value, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8")


def validate_lock(lock):
    if (lock.get("release"), lock.get("target"), lock.get("profile"), lock.get("supported_device")) != (
        "25.12.6", "mediatek/filogic", "xiaomi_mi-router-ax3000t", "xiaomi,mi-router-ax3000t"
    ):
        raise ValueError("Only the pinned AX3000T RD23 stock-bootloader profile is permitted.")
    if "ubootmod" in json.dumps(lock) or not REQUIRED_PACKAGES.issubset(lock.get("packages", [])):
        raise ValueError("Modified bootloader profile or missing runtime packages.")
    if not lock["base_url"].startswith("https://downloads.openwrt.org/releases/25.12.6/"):
        raise ValueError("Downloads must come from the pinned official OpenWrt release.")
    for key in ("imagebuilder", "profiles", "initial_image"):
        item = lock[key]
        if Path(item["name"]).name != item["name"] or not re.fullmatch(r"[0-9a-f]{64}", item["sha256"]):
            raise ValueError("Invalid pinned download: " + key)
    return lock


def validate_profile(metadata, lock):
    if metadata.get("target") != lock["target"] or metadata.get("version_number") != lock["release"]:
        raise ValueError("Official profile metadata targets a different release/platform.")
    if metadata.get("arch_packages") != lock["architecture"]:
        raise ValueError("Unexpected CPU architecture.")
    profile = metadata.get("profiles", {}).get(lock["profile"])
    if not profile or profile.get("supported_devices") != [lock["supported_device"]]:
        raise ValueError("Stock AX3000T profile is absent or has changed device identity.")
    if "ubootmod" in json.dumps(profile):
        raise ValueError("An OpenWrt U-Boot layout is not supported by this build.")
    initial = next((i for i in profile["images"] if i["name"] == lock["initial_image"]["name"]), None)
    if not initial or initial["sha256"] != lock["initial_image"]["sha256"]:
        raise ValueError("The initial installation image differs from the pinned release.")
    return profile


def download_verified(lock, key, cache):
    item = lock[key]
    destination = cache / item["name"]
    if destination.exists():
        if sha256(destination) != item["sha256"]:
            raise ValueError("Cached download checksum mismatch; remove it and retry: " + str(destination))
        return destination
    temporary = destination.with_suffix(destination.suffix + ".partial")
    print("Downloading official " + item["name"], flush=True)
    request = urllib.request.Request(lock["base_url"] + item["name"], headers={"User-Agent": "TeaVPN-firmware-builder/0.1"})
    with urllib.request.urlopen(request, timeout=120) as response, temporary.open("wb") as target:
        shutil.copyfileobj(response, target)
    if sha256(temporary) != item["sha256"]:
        temporary.unlink()
        raise ValueError("Official download checksum mismatch: " + item["name"])
    temporary.replace(destination)
    return destination


def validate_policy_public_key(path):
    raw = Path(path).read_bytes()
    if not (0 < len(raw) <= 16384 and raw.startswith(b"-----BEGIN PUBLIC KEY-----\n")
            and raw.rstrip().endswith(b"-----END PUBLIC KEY-----")):
        raise ValueError("Only public policy trust anchors may enter the image")
    result = subprocess.run(["openssl", "rsa", "-pubin", "-in", str(path), "-text", "-noout"],
                            capture_output=True, timeout=5)
    strength = re.search(rb"Public-Key:\s*\((\d+) bit\)", result.stdout)
    if result.returncode or not strength or not 2048 <= int(strength[1]) <= 8192:
        raise ValueError("Invalid RSA public policy trust anchor")


def validate_strict_core(path):
    path = Path(path)
    lock = read_json(STRICT_CORE_LOCK_PATH)
    expected = lock["artifacts"][STRICT_CORE_ARTIFACT]
    if path.is_symlink() or not path.is_file() or sha256(path) != expected:
        raise ValueError("Strict core checksum does not match the reviewed arm64 core lock")
    with path.open("rb") as stream:
        header = stream.read(64)
    if len(header) != 64 or header[:6] != b"\x7fELF\x02\x01" or header[18:20] != b"\xb7\x00":
        raise ValueError("Strict core must be the reviewed Linux AArch64 ELF")
    return expected


def check_tree(root, strict_core_sha=None):
    root = Path(root)
    if root.is_symlink() or not root.is_dir():
        raise ValueError("Missing input directory or a symlink: " + str(root))
    result = []
    for path in sorted(root.rglob("*")):
        relative = path.relative_to(root)
        if path.is_symlink():
            raise ValueError("Symlinks are not allowed in the release overlay: " + str(relative))
        # Local Python verification can create caches next to the runtime sources.
        # They are never firmware inputs and must not affect payload determinism.
        if "__pycache__" in relative.parts or path.suffix in {".pyc", ".pyo"} or path.name == ".DS_Store":
            continue
        public_key = (relative.parent == Path("etc/teavpn/policy-keys")
                      and re.fullmatch(r"[A-Za-z0-9_-]{1,64}\.pem", relative.name))
        if any(name in FORBIDDEN_NAMES or name.startswith(".env") for name in relative.parts) or (path.suffix in FORBIDDEN_SUFFIXES and not public_key):
            raise ValueError("Development or secret file in release input: " + str(relative))
        if path.is_dir():
            continue
        if not path.is_file():
            raise ValueError("Unsupported input file: " + str(relative))
        approved_core = (relative == Path("usr/bin/xray") and strict_core_sha is not None
                         and sha256(path) == strict_core_sha)
        if path.stat().st_size > 16 * 1024 * 1024 and not approved_core:
            raise ValueError("Unexpected large overlay file: " + str(relative))
        if public_key:
            validate_policy_public_key(path)
        # A checksum-locked executable contains PEM parser string constants;
        # scan source/resources for embedded keys, rather than those constants.
        if not approved_core and b"-----BEGIN " in path.read_bytes() and b"PRIVATE KEY-----" in path.read_bytes():
            raise ValueError("Private key in release input: " + str(relative))
        result.append(relative)
    return result


def stage_overlay(runtime, ui, destination, epoch, native_bundle=None, strict_core=None):
    runtime, ui, destination = Path(runtime), Path(ui), Path(destination)
    core_sha = validate_strict_core(strict_core) if strict_core is not None else None
    runtime_files, ui_files = check_tree(runtime), check_tree(ui)
    if Path("usr/bin/xray") in runtime_files or STRICT_CORE_METADATA in runtime_files:
        raise ValueError("Use --strict-core for the reviewed core; do not embed an override in runtime sources")
    if Path('etc/teavpn/bootstrap.json') in runtime_files:
        raise ValueError('Personalized Wi-Fi secrets cannot be included in a public overlay; use build_wifi.py')
    for required in REQUIRED_OVERLAY:
        if Path(required) not in runtime_files:
            raise ValueError("Runtime file is missing: " + required)
    for executable in REQUIRED_EXECUTABLES:
        if not (runtime / executable).stat().st_mode & stat.S_IXUSR:
            raise ValueError("Runtime entry point must be executable: " + executable)
    if Path("index.html") not in ui_files:
        raise ValueError("Build the firmware UI before staging (ui/dist/index.html is missing).")
    if not any(str(item).startswith("usr/lib/teavpn/") for item in runtime_files):
        raise ValueError("Runtime Python modules are missing.")
    forbidden_config = {Path("etc/config/network"), Path("etc/config/wireless"), Path("etc/shadow"), Path("etc/passwd"),
                        Path("etc/teavpn/fleet.json"), Path("etc/teavpn/fleet-jobs.json"), Path("etc/teavpn/device.json")}
    if forbidden_config.intersection(runtime_files):
        raise ValueError("The overlay must preserve OpenWrt network, wireless, and administrator defaults.")
    if destination.exists():
        raise ValueError("Stage into a new empty directory.")
    manifest = []
    for source_root, paths, prefix in ((runtime, runtime_files, Path(".")), (ui, ui_files, Path("www/teavpn"))):
        for relative in paths:
            source, installed = source_root / relative, prefix / relative
            target = destination / installed
            if target.exists():
                raise ValueError("Duplicate runtime/UI path: " + str(installed))
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(source, target)
            executable = bool(source.stat().st_mode & stat.S_IXUSR)
            mode = 0o755 if executable else 0o644
            target.chmod(mode)
            os.utime(target, (epoch, epoch))
            manifest.append({"path": installed.as_posix(), "sha256": sha256(target), "mode": format(mode, "04o"), "size": target.stat().st_size})
    strict_metadata = None
    if strict_core is not None:
        target = destination / "usr/bin/xray"
        if target.exists():
            raise ValueError("Runtime source must not override the optional locked strict core")
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(strict_core, target)
        if sha256(target) != core_sha:
            raise ValueError("Strict core changed while staging")
        target.chmod(0o755); os.utime(target, (epoch, epoch))
        manifest.append({"path": "usr/bin/xray", "sha256": core_sha, "mode": "0755", "size": target.stat().st_size})
        keys = {entry["path"]: entry["sha256"] for entry in manifest if entry["path"].startswith("etc/teavpn/policy-keys/")}
        if not keys:
            raise ValueError("Strict core requires bundled public policy trust anchors")
        strict_metadata = {"extension": "teavpn-persistent-fakedns-v1", "version": STRICT_CORE_VERSION,
            "platform": "linux-arm64", "path": "/usr/bin/xray", "sha256": core_sha,
            "size": target.stat().st_size, "core_lock_sha256": sha256(STRICT_CORE_LOCK_PATH), "policy_keys": keys}
        target = destination / STRICT_CORE_METADATA
        target.parent.mkdir(parents=True, exist_ok=True)
        write_json(target, strict_metadata); target.chmod(0o644); os.utime(target, (epoch, epoch))
        manifest.append({"path": STRICT_CORE_METADATA.as_posix(), "sha256": sha256(target),
                         "mode": "0644", "size": target.stat().st_size})
    strict_lib = destination / 'usr/lib/teavpn'
    if (strict_lib / 'pinned_ru.py').exists():
        critical = ['core.py', 'engine.py', 'worker.py', 'pinned_ru.py', 'pinned_ru_domains.txt',
                    'controller.uc', 'xray-gate.uc', 'xray-launch', 'firewall-hook']
        contract = {'policy_schema': 1, 'mode': 'PINNED_RU_STRICT',
                    'runtime_files': {name: sha256(strict_lib / name) for name in critical}}
        if strict_metadata is not None:
            contract['strict_core'] = strict_metadata
            contract['image_files'] = {entry['path']: entry['sha256'] for entry in manifest
                if entry['path'] == 'usr/bin/xray' or entry['path'] == STRICT_CORE_METADATA.as_posix()
                or entry['path'].startswith('etc/teavpn/policy-keys/')}
        target = strict_lib / 'pinned_ru_contract.json'
        target.write_text(json.dumps(contract, sort_keys=True, separators=(',', ':')))
        target.chmod(0o644); os.utime(target, (epoch, epoch))
        manifest = [entry for entry in manifest if entry['path'] != 'usr/lib/teavpn/pinned_ru_contract.json']
        manifest.append({'path': 'usr/lib/teavpn/pinned_ru_contract.json', 'sha256': sha256(target),
                         'mode': '0644', 'size': target.stat().st_size})
    if native_bundle is not None:
        import native_runtime
        native_runtime.stage(native_bundle, destination, epoch)
        for relative in ("usr/sbin/teavpnd", "usr/share/teavpn/native.json"):
            target = destination / relative
            manifest.append({"path": relative, "sha256": sha256(target),
                             "mode": format(target.stat().st_mode & 0o777, "04o"), "size": target.stat().st_size})
    for path in sorted(destination.rglob("*"), reverse=True):
        if path.is_dir():
            path.chmod(0o755)
            os.utime(path, (epoch, epoch))
    return sorted(manifest, key=lambda item: item["path"])


def validate_firmware_metadata(metadata, lock):
    if metadata.get("supported_devices") != [lock["supported_device"]]:
        raise ValueError("Built sysupgrade image does not identify the stock AX3000T.")
    version = metadata.get("version", {})
    if version.get("target") != lock["target"] or version.get("version") != lock["release"]:
        raise ValueError("Built firmware contains unexpected target/release metadata.")
    if "ubootmod" in json.dumps(metadata):
        raise ValueError("Refusing a modified bootloader image.")


def validate_sysupgrade_archive(path, lock):
    expected = "sysupgrade-" + lock["profile"]
    with tarfile.open(path, "r:") as archive:
        members = archive.getmembers()
        for member in members:
            name = Path(member.name)
            if name.is_absolute() or ".." in name.parts or name.parts[0] != expected or member.issym() or member.islnk():
                raise ValueError("Unexpected entry in the sysupgrade archive: " + member.name)
        names = {item.name.rstrip("/") for item in members}
        if not {expected + "/CONTROL", expected + "/kernel", expected + "/root"}.issubset(names):
            raise ValueError("Sysupgrade archive does not contain its board, kernel, and root filesystem.")
        # Raw stock-layout partition bounds from the pinned RD23 DTS. Actual
        # usable UBI space is lower and must still pass sysupgrade -T on-device.
        if archive.getmember(expected + "/kernel").size >= 0x2200000 or archive.getmember(expected + "/root").size >= 0x4E00000:
            raise ValueError("Kernel or root filesystem exceeds the stock partition bounds.")


def verify_release(directory, lock):
    directory = Path(directory)
    metadata = read_json(directory / "release.json")
    if metadata.get("profile") != lock["profile"] or metadata.get("target") != lock["target"] or metadata.get("release") != lock["release"]:
        raise ValueError("Release identity does not match the pinned hardware.")
    if metadata.get("bootloader") != "xiaomi-stock" or metadata.get("imagebuilder_sha256") != lock["imagebuilder"]["sha256"]:
        raise ValueError("Unexpected bootloader or ImageBuilder provenance.")
    overlay_manifest = directory / "overlay-manifest.json"
    if sha256(overlay_manifest) != metadata.get("overlay_sha256"):
        raise ValueError("Overlay manifest checksum mismatch.")
    packed = {i["path"]: i["sha256"] for i in read_json(directory / "payload-verified.json")}
    if packed != {i["path"]: i["sha256"] for i in read_json(overlay_manifest)}:
        raise ValueError("The packed filesystem payload was not fully verified.")
    reviewed = {i["path"]: i for i in read_json(overlay_manifest)}
    if not set(REQUIRED_OVERLAY).issubset(reviewed):
        raise ValueError("Release lacks the current lightweight controller runtime.")
    if any(reviewed[name].get("mode") != "0755" for name in REQUIRED_EXECUTABLES):
        raise ValueError("Release runtime entry point is not executable.")
    if metadata.get("strict_core") is None and ("usr/bin/xray" in reviewed or STRICT_CORE_METADATA.as_posix() in reviewed):
        raise ValueError("Release hides a custom core without its reviewed provenance")
    if metadata.get("strict_core") is not None:
        strict = metadata["strict_core"]
        expected = read_json(STRICT_CORE_LOCK_PATH)["artifacts"][STRICT_CORE_ARTIFACT]
        if (strict.get("extension") != "teavpn-persistent-fakedns-v1" or strict.get("version") != STRICT_CORE_VERSION
                or strict.get("sha256") != expected or strict.get("core_lock_sha256") != sha256(STRICT_CORE_LOCK_PATH)
                or strict.get("platform") != "linux-arm64" or strict.get("path") != "/usr/bin/xray"
                or reviewed.get("usr/bin/xray", {}).get("sha256") != expected
                or reviewed.get("usr/bin/xray", {}).get("size") != strict.get("size")
                or reviewed.get("usr/bin/xray", {}).get("mode") != "0755"):
            raise ValueError("Release strict core is not the reviewed arm64 build")
        if read_json(directory / "strict-core.json") != strict or sha256(directory / "strict-core.json") != reviewed.get(STRICT_CORE_METADATA.as_posix(), {}).get("sha256"):
            raise ValueError("Release strict core metadata does not match the packed image")
        if not strict.get("policy_keys") or any(not re.fullmatch(r"etc/teavpn/policy-keys/[A-Za-z0-9_-]{1,64}\.pem", name)
                or reviewed.get(name, {}).get("sha256") != digest for name, digest in strict["policy_keys"].items()):
            raise ValueError("Release public policy trust anchors differ from the verified image")
    images = metadata.get("images", [])
    kinds = {i.get("role") for i in images}
    if kinds != {"official-initial-install", "teavpn-sysupgrade"} or len(images) != 2:
        raise ValueError("Release must contain exactly the official initial image and TeaVPN sysupgrade.")
    for image in images:
        if Path(image["name"]).name != image["name"] or "ubootmod" in image["name"]:
            raise ValueError("Unsafe image name.")
        path = directory / image["name"]
        if not path.is_file() or path.is_symlink() or sha256(path) != image["sha256"] or path.stat().st_size != image["size"]:
            raise ValueError("Firmware checksum or size mismatch: " + image["name"])
        if image["role"] == "official-initial-install" and image["sha256"] != lock["initial_image"]["sha256"]:
            raise ValueError("Official initial image was modified.")
        if image["role"] == "teavpn-sysupgrade" and not image["name"].endswith("-squashfs-sysupgrade.bin"):
            raise ValueError("Unexpected sysupgrade format.")
        if image["role"] == "teavpn-sysupgrade":
            validate_sysupgrade_archive(path, lock)
    validate_firmware_metadata(read_json(directory / "firmware-metadata.json"), lock)
    packages = (directory / "packages.manifest").read_text().splitlines()
    installed = {line.split()[0] for line in packages if line.strip()}
    missing = REQUIRED_PACKAGES - installed
    if missing:
        raise ValueError("Missing installed runtime packages: " + ", ".join(sorted(missing)))
    versions = dict(line.split(" - ", 1) for line in packages if " - " in line)
    for package, expected in lock.get("package_versions", {}).items():
        if versions.get(package) != expected:
            raise ValueError("Unexpected installed version: " + package)
    # A name distinct from OpenWrt's lowercase sha256sums also works on macOS
    # case-insensitive destination filesystems.
    sums = directory / "TEAVPN-SHA256SUMS"
    if sums.exists():
        for line in sums.read_text().splitlines():
            if not line.strip():
                continue
            match = re.fullmatch(r"([0-9a-f]{64})[ \t]+\*?(.+)", line)
            if not match:
                raise ValueError("Malformed release checksum line.")
            expected, name = match.groups()
            if Path(name).name != name or sha256(directory / name) != expected:
                raise ValueError("Release file checksum mismatch: " + name)
    return metadata


def run(command, **kwargs):
    print("+ " + " ".join(map(str, command)), flush=True)
    return subprocess.run(list(map(str, command)), check=True, **kwargs)


def pinned_package_arguments(lock):
    versions = lock.get("package_versions", {})
    if (not isinstance(versions, dict) or any(
            not re.fullmatch(r"[a-z0-9][a-z0-9+.-]*", name)
            or not isinstance(version, str) or not re.fullmatch(r"[A-Za-z0-9.+_~:-]+", version)
            or name not in lock["packages"] for name, version in versions.items())):
        raise ValueError("Invalid pinned package selection")
    return [name + "=" + versions[name] if name in versions else name for name in lock["packages"]]


def prepare_pinned_packages(builder, lock):
    """Keep the reviewed APK available after upstream removes an old version.

    The prepared station retains these archives in ImageBuilder's cache. Pin
    their bytes before indexing them through ImageBuilder's normal local repo;
    never accept a newer same-name package or an arbitrary cached rebuild.
    """
    packages = pinned_package_arguments(lock)
    archives = lock.get("package_archives", {})
    if set(archives) != set(lock.get("package_versions", {})):
        raise ValueError("Every pinned package needs a reviewed archive checksum")
    for name, item in archives.items():
        filename = item.get("name", "")
        expected = item.get("sha256", "")
        if (not isinstance(filename, str) or Path(filename).name != filename or not filename.endswith(".apk")
                or not isinstance(expected, str) or not re.fullmatch(r"[a-f0-9]{64}", expected)):
            raise ValueError("Invalid pinned package archive")
        source = builder / "dl" / filename
        if source.is_symlink() or not source.is_file() or sha256(source) != expected:
            raise ValueError("Reviewed pinned package archive missing or modified: " + name)
        destination = builder / "packages" / (name + "-" + lock["package_versions"][name] + ".apk")
        if destination.is_symlink():
            raise ValueError("Pinned package destination cannot be a symlink")
        if not destination.exists() or sha256(destination) != expected:
            shutil.copyfile(source, destination)
    if archives:
        # The pinned 25.12.6 ImageBuilder leaks pkg_ver into later packages.
        # Reset it for each unversioned package before passing explicit pins.
        makefile = builder / "Makefile"
        original = '$(if $(findstring =,$(pkg)),$(eval pkg_ver:==$(lastword $(subst =, ,$(pkg)))))'
        fixed = '$(if $(findstring =,$(pkg)),$(eval pkg_ver:==$(lastword $(subst =, ,$(pkg)))),$(eval pkg_ver:=))'
        text = makefile.read_text()
        if text.count(original) == 1 and fixed not in text:
            makefile.write_text(text.replace(original, fixed, 1))
        elif text.count(fixed) != 1 or original in text:
            raise ValueError("Unrecognized ImageBuilder package formatter; cannot apply version pins")
    return packages


def container_build(lock):
    cache, output, work = Path("/inputs/cache"), Path("/output"), Path("/work")
    archive = cache / lock["imagebuilder"]["name"]
    if sha256(archive) != lock["imagebuilder"]["sha256"]:
        raise ValueError("ImageBuilder archive checksum mismatch inside build container.")
    builder = work / lock["imagebuilder"]["name"].removesuffix(".tar.zst")
    if not builder.is_dir():
        run(["tar", "--zstd", "-xf", archive, "-C", work])
    seed = Path("/inputs/package-cache")
    if seed.is_dir():
        cached = builder / "dl"
        cached.mkdir(exist_ok=True)
        for item in seed.iterdir():
            if item.is_file() and not item.is_symlink() and item.suffix == ".apk" and not (cached / item.name).exists():
                shutil.copyfile(item, cached / item.name)
    info = subprocess.check_output(["make", "info"], cwd=builder, text=True)
    (output / "imagebuilder-info.txt").write_text(info)
    if not re.search(r"^" + re.escape(lock["profile"]) + r":", info, re.MULTILINE):
        raise ValueError("ImageBuilder does not expose the stock AX3000T profile.")
    environment = os.environ.copy()
    environment.update(SOURCE_DATE_EPOCH=str(lock["source_date_epoch"]), TZ="UTC", LC_ALL="C")
    packages = prepare_pinned_packages(builder, lock)
    run(["make", "image", "PROFILE=" + lock["profile"], "PACKAGES=" + " ".join(packages), "FILES=/inputs/staged-overlay", "BIN_DIR=/output"], cwd=builder, env=environment)
    sysupgrade = list(output.glob("*-xiaomi_mi-router-ax3000t-squashfs-sysupgrade.bin"))
    if len(sysupgrade) != 1:
        raise ValueError("Expected exactly one stock-layout sysupgrade image.")
    run([builder / "staging_dir/host/bin/fwtool", "-i", output / "firmware-metadata.json", sysupgrade[0]])
    validate_sysupgrade_archive(sysupgrade[0], lock)
    # Check the payload from the final squashfs inside the final tar image,
    # rather than only trusting that ImageBuilder accepted FILES=.
    with tempfile.TemporaryDirectory(prefix="payload-verify-", dir=work) as temporary:
        root_image = Path(temporary) / "root.squashfs"
        with tarfile.open(sysupgrade[0], "r:") as archive:
            source = archive.extractfile("sysupgrade-" + lock["profile"] + "/root")
            with root_image.open("wb") as target:
                shutil.copyfileobj(source, target)
        payload = []
        overlay = Path("/inputs/staged-overlay")
        strict_sha = None
        if (overlay / STRICT_CORE_METADATA).exists():
            core_lock = read_json("/inputs/strict-core-lock.json")
            strict_sha = core_lock["artifacts"][STRICT_CORE_ARTIFACT]
            if sha256(overlay / "usr/bin/xray") != strict_sha:
                raise ValueError("Staged strict core differs from the copied core lock")
        for relative in check_tree(overlay, strict_core_sha=strict_sha):
            packed = subprocess.check_output([str(builder / "staging_dir/host/bin/unsquashfs4"), "-cat", str(root_image), relative.as_posix()])
            expected = sha256(overlay / relative)
            if hashlib.sha256(packed).hexdigest() != expected:
                raise ValueError("Packed runtime/UI bytes differ: " + relative.as_posix())
            payload.append({"path": relative.as_posix(), "sha256": expected})
        write_json(output / "payload-verified.json", payload)


def build(args, lock):
    artifacts = args.artifacts.resolve()
    cache = artifacts / "cache"
    cache.mkdir(parents=True, exist_ok=True)
    for key in ("profiles", "initial_image", "imagebuilder"):
        download_verified(lock, key, cache)
    profile = validate_profile(read_json(cache / lock["profiles"]["name"]), lock)
    if args.prepare_only:
        print("Official build inputs verified; no firmware image has been built.")
        return
    if args.check:
        with tempfile.TemporaryDirectory(prefix="teavpn-overlay-check-") as directory:
            manifest = stage_overlay(args.overlay, args.ui_dist, Path(directory) / "staged-overlay", lock["source_date_epoch"], getattr(args, "native_bundle", None), getattr(args, "strict_core", None))
        print(f"Preflight passed: {lock['profile']}, {len(manifest)} overlay files. No image built.")
        return
    run(["docker", "info"], stdout=subprocess.DEVNULL)
    tag = "teavpn-openwrt-builder:25.12.6"
    if not args.no_docker_build:
        run(["docker", "build", "--platform", "linux/amd64", "--tag", tag, HERE])
    image_id = subprocess.check_output(["docker", "image", "inspect", "--format", "{{.Id}}", tag], text=True).strip()
    candidate = Path(tempfile.mkdtemp(prefix="candidate-", dir=artifacts))
    inputs = candidate / "inputs"
    inputs.mkdir()
    staged = inputs / "staged-overlay"
    manifest = stage_overlay(args.overlay, args.ui_dist, staged, lock["source_date_epoch"], getattr(args, "native_bundle", None), getattr(args, "strict_core", None))
    if getattr(args, "strict_core", None) is not None:
        shutil.copyfile(STRICT_CORE_LOCK_PATH, inputs / "strict-core-lock.json")
    # Only three pinned downloads are passed to the container; no project secrets.
    input_cache = inputs / "cache"
    input_cache.mkdir()
    for key in ("imagebuilder", "profiles", "initial_image"):
        source = cache / lock[key]["name"]
        os.link(source, input_cache / source.name)
    # Older local builds / manifest checks may have downloaded APKs already.
    old_cache = artifacts / "imagebuilder-work" / lock["imagebuilder"]["name"].removesuffix(".tar.zst") / "dl"
    if old_cache.is_dir():
        package_cache = inputs / "package-cache"
        package_cache.mkdir()
        for item in old_cache.iterdir():
            if item.is_file() and not item.is_symlink() and item.suffix == ".apk":
                os.link(item, package_cache / item.name)
    output = candidate / "release"
    output.mkdir()
    if not re.fullmatch(r"teavpn-[a-zA-Z0-9_.-]+", args.work_volume):
        raise ValueError("Builder volume must use a teavpn- prefix and Docker volume-safe characters.")
    run(["docker", "volume", "create", args.work_volume], stdout=subprocess.DEVNULL)
    # Docker's Linux filesystem is case-sensitive. Host bind mounts on a default
    # macOS APFS volume are not and cannot safely be used as an OpenWrt worktree.
    run(["docker", "run", "--rm", "--platform", "linux/amd64", "--cap-drop=ALL", "--security-opt=no-new-privileges", "-v", str(HERE) + ":/tools:ro", "-v", str(inputs) + ":/inputs:ro", "-v", str(output) + ":/output", "--mount", "type=volume,source=" + args.work_volume + ",target=/work", tag, "sh", "/tools/in-container.sh"])
    for path in output.iterdir():
        if "ubootmod" in path.name or path.suffix in {".fip"} or "preloader" in path.name:
            raise ValueError("Unexpected bootloader artifact in output.")
    initial = lock["initial_image"]
    shutil.copyfile(cache / initial["name"], output / initial["name"])
    prefix = profile["image_prefix"]
    manifest_path = output / (prefix + ".manifest")
    if not manifest_path.is_file():
        candidates = list(output.glob("*.manifest"))
        if len(candidates) != 1:
            raise ValueError("ImageBuilder did not produce a package manifest.")
        manifest_path = candidates[0]
    shutil.copyfile(manifest_path, output / "packages.manifest")
    sysupgrade = next(output.glob("*-xiaomi_mi-router-ax3000t-squashfs-sysupgrade.bin"))
    images = [{"name": path.name, "sha256": sha256(path), "size": path.stat().st_size, "role": role} for path, role in ((output / initial["name"], "official-initial-install"), (sysupgrade, "teavpn-sysupgrade"))]
    write_json(output / "overlay-manifest.json", manifest)
    shutil.copyfile(LOCK_PATH, output / "release-lock.json")
    (output / "INSTALL.txt").write_text(
        "TeaVPN development build — Xiaomi AX3000T RD23 / MediaTek / original Xiaomi bootloader.\n"
        "The initramfs-factory.ubi file is an UNMODIFIED official OpenWrt intermediate image; it has no TeaVPN.\n"
        "The squashfs-sysupgrade.bin file is the CUSTOM TeaVPN firmware for a matching running OpenWrt.\n"
        "These are not Xiaomi web-panel update files. Initial installation depends on the exact stock firmware.\n"
        "Read routers/firmware/README.md and https://openwrt.org/toh/xiaomi/ax3000t before first installation.\n"
        "No modified bootloader is required or included. Hardware testing has not been completed.\n"
        "OpenWrt LAN defaults: 192.168.1.1, first configuration via Ethernet, Wi-Fi initially disabled.\n"
        "TeaVPN UI: http://192.168.1.1/teavpn/ . Subscription activation is separate from the image.\n",
        encoding="utf-8",
    )
    metadata = {"product": "TeaVPN firmware prototype", "release": lock["release"], "target": lock["target"], "profile": lock["profile"], "hardware": lock["hardware"], "bootloader": "xiaomi-stock", "source_date_epoch": lock["source_date_epoch"], "container_image_id": image_id, "imagebuilder_sha256": lock["imagebuilder"]["sha256"], "overlay_sha256": sha256(output / "overlay-manifest.json"), "images": images, "hardware_tested": False}
    if (staged / STRICT_CORE_METADATA).exists():
        metadata["strict_core"] = read_json(staged / STRICT_CORE_METADATA)
        shutil.copyfile(staged / STRICT_CORE_METADATA, output / "strict-core.json")
    write_json(output / "release.json", metadata)
    verify_release(output, lock)
    files = sorted(p for p in output.iterdir() if p.is_file() and p.name != "TEAVPN-SHA256SUMS")
    (output / "TEAVPN-SHA256SUMS").write_text("".join(sha256(path) + "  " + path.name + "\n" for path in files))
    final = artifacts / ("teavpn-ax3000t-rd23-25.12.6" + ("-strict-v1" if getattr(args, "strict_core", None) is not None else ""))
    if final.exists():
        verify_release(final, lock)
        shutil.rmtree(final)
    shutil.move(str(output), final)
    shutil.rmtree(candidate)
    print("Verified development images: " + str(final))
    print("Hardware tested: NO. No router was accessed or flashed.")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--artifacts", type=Path, default=DEFAULT_ARTIFACTS)
    parser.add_argument("--overlay", type=Path, default=FIRMWARE / "package/files")
    parser.add_argument("--ui-dist", type=Path, default=FIRMWARE / "ui/dist")
    parser.add_argument("--native-bundle", type=Path, help="Verified teavpnd bundle; omit for the compatible Python probe")
    parser.add_argument("--strict-core", type=Path, help="Reviewed persistent FakeDNS Linux arm64 Xray binary; separate strict image, never auto-enrolls")
    parser.add_argument("--prepare-only", action="store_true")
    parser.add_argument("--check", action="store_true")
    parser.add_argument("--verify-release", type=Path)
    parser.add_argument("--no-docker-build", action="store_true")
    parser.add_argument("--work-volume", default="teavpn-openwrt-25.12.6-filogic", help="Docker Linux volume for the case-sensitive ImageBuilder worktree")
    parser.add_argument("--container", action="store_true", help=argparse.SUPPRESS)
    args = parser.parse_args()
    try:
        lock = validate_lock(read_json(LOCK_PATH))
        if args.container:
            container_build(lock)
        elif args.verify_release:
            verify_release(args.verify_release, lock)
            print("Release checks passed: " + str(args.verify_release))
        else:
            build(args, lock)
    except (OSError, ValueError, tarfile.TarError, subprocess.CalledProcessError) as error:
        print("Firmware build failed: " + str(error), file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
