"""Private per-user files on macOS and Windows; no credential command arguments."""
import json
import os
from pathlib import Path
import stat
import subprocess
import sys
import tempfile

from . import StationError


def default_home():
    if sys.platform == "win32":
        base = os.environ.get("LOCALAPPDATA")
        if not base:
            raise StationError("LOCAL_APPDATA_REQUIRED")
        return Path(base) / "TeaVPN" / "Station"
    return Path.home() / "Library" / "Application Support" / "TeaVPN Station"


def protect(path, directory=False):
    """Windows chmod is insufficient: replace the DACL with current-user access."""
    path = Path(path)
    if path.is_symlink():
        raise StationError("PRIVATE_PATH_SYMLINK")
    if sys.platform != "win32":
        path.chmod(0o700 if directory else 0o600)
        return
    # The path is data in the child environment, never interpolated PowerShell.
    script = r"""$ErrorActionPreference='Stop';
$p=$env:TEAVPN_STATION_PRIVATE_PATH;
$item=Get-Item -LiteralPath $p -Force;
if($item.Attributes -band [IO.FileAttributes]::ReparsePoint){throw 'ReparsePoint'};
$sid=[Security.Principal.WindowsIdentity]::GetCurrent().User;
$acl=Get-Acl -LiteralPath $p;
$acl.SetAccessRuleProtection($true,$false);
foreach($r in @($acl.Access)){$acl.RemoveAccessRuleSpecific($r)};
$inherit=if($item.PSIsContainer){[Security.AccessControl.InheritanceFlags]'ContainerInherit,ObjectInherit'}else{[Security.AccessControl.InheritanceFlags]::None};
$rule=[Security.AccessControl.FileSystemAccessRule]::new($sid,'FullControl',$inherit,[Security.AccessControl.PropagationFlags]::None,'Allow');
$acl.AddAccessRule($rule);$acl.SetOwner($sid);Set-Acl -LiteralPath $p -AclObject $acl;
$check=Get-Acl -LiteralPath $p;
if(!$check.AreAccessRulesProtected){throw 'InheritedAcl'};
foreach($r in $check.Access){if($r.IdentityReference.Translate([Security.Principal.SecurityIdentifier]).Value -ne $sid.Value){throw 'OtherPrincipal'}};
"""
    try:
        result = subprocess.run(["powershell.exe", "-NoProfile", "-NonInteractive", "-Command", script],
                                env={**os.environ, "TEAVPN_STATION_PRIVATE_PATH": str(path)},
                                capture_output=True, timeout=15)
    except (OSError, subprocess.SubprocessError):
        raise StationError("WINDOWS_PRIVATE_ACL_FAILED") from None
    if result.returncode:
        raise StationError("WINDOWS_PRIVATE_ACL_FAILED")


def directory(path):
    path = Path(path).absolute()
    if path.is_symlink() or any(p.is_symlink() for p in path.parents):
        raise StationError("PRIVATE_PATH_SYMLINK")
    path.mkdir(parents=True, exist_ok=True, mode=0o700)
    protect(path, directory=True)
    return path


def read_json(path, limit=131072):
    path = Path(path)
    if path.is_symlink():
        raise StationError("PRIVATE_PATH_SYMLINK")
    if sys.platform == "win32":
        protect(path)
    try:
        descriptor = os.open(path, os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0))
        with os.fdopen(descriptor, "rb") as source:
            info = os.fstat(source.fileno())
            if not stat.S_ISREG(info.st_mode) or (sys.platform != "win32" and info.st_mode & 0o077):
                raise StationError("PRIVATE_FILE_PERMISSIONS")
            raw = source.read(limit + 1)
        if len(raw) > limit:
            raise StationError("PRIVATE_FILE_TOO_LARGE")
        value = json.loads(raw)
        if not isinstance(value, dict):
            raise ValueError()
        return value
    except (OSError, ValueError):
        raise StationError("PRIVATE_JSON_INVALID") from None


def write_json(path, value):
    path = Path(path)
    parent = directory(path.parent)
    if path.is_symlink():
        raise StationError("PRIVATE_PATH_SYMLINK")
    descriptor, name = tempfile.mkstemp(prefix=".station-", dir=parent)
    temp = Path(name)
    try:
        with os.fdopen(descriptor, "w", encoding="utf-8") as output:
            protect(temp)
            json.dump(value, output, ensure_ascii=False, indent=2)
            output.write("\n")
            output.flush()
            os.fsync(output.fileno())
        os.replace(temp, path)
        protect(path)
    finally:
        temp.unlink(missing_ok=True)
