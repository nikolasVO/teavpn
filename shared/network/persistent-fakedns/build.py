#!/usr/bin/env python3
"""Build a pinned TeaVPN core from a clean reviewed upstream checkout.

No production runtime is replaced. Outputs belong in ignored artifacts/.
For Android, pass --libxray pointing at pinned libXray v26.10.31 and a working
gomobile/gobind in PATH; its go.mod is restored even when the build fails.
"""
import argparse
import hashlib
import json
import os
import platform
import shutil
import subprocess
from pathlib import Path

from apply import apply


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("--go", default="go")
    parser.add_argument("--target", choices=("host", "linux-amd64", "linux-arm64", "linux-armv7", "linux-mipsle", "android"), default="host")
    parser.add_argument("--libxray", type=Path)
    args = parser.parse_args()
    go = shutil.which(args.go)
    if go is None:
        parser.error("Go executable is unavailable")
    source, output = args.source.resolve(), args.output.resolve()
    output.mkdir(parents=True, exist_ok=False)
    apply(source)
    env = os.environ.copy()
    env["CGO_ENABLED"] = "0"
    env["PATH"] = str(Path(go).resolve().parent) + os.pathsep + env.get("PATH", "")
    env["GOFLAGS"] = "-buildvcs=false"
    if args.target == "android":
        if args.libxray is None:
            parser.error("Android needs --libxray pinned source")
        library = args.libxray.resolve()
        snapshot = {name: (library / name).read_bytes() if (library / name).exists() else None for name in ("go.mod", "go.sum")}
        try:
            subprocess.run([go, "mod", "edit", f"-replace=github.com/xtls/xray-core={source}"], cwd=library, env=env, check=True)
            subprocess.run([go, "mod", "tidy"], cwd=library, env=env, check=True)
            env["CGO_ENABLED"] = "1"
            destination = output / "libXray-teavpn-persistent-fakedns-v1.aar"
            subprocess.run(["gomobile", "bind", "-target", "android", "-androidapi", "26", "-trimpath",
                            "-ldflags=-checklinkname=0 -s -w -buildid= -extldflags=-Wl,-z,max-page-size=16384",
                            "-o", str(destination)], cwd=library, env=env, check=True)
        finally:
            for name, content in snapshot.items():
                target = library / name
                if content is None:
                    target.unlink(missing_ok=True)
                else:
                    target.write_bytes(content)
    else:
        if args.target.startswith("linux-"):
            arch = args.target.removeprefix("linux-")
            env.update(GOOS="linux", GOARCH="arm" if arch == "armv7" else arch)
            if arch == "armv7":
                env["GOARM"] = "7"
            if arch == "mipsle":
                env["GOMIPS"] = "softfloat"
        destination = output / "xray"
        subprocess.run([go, "test", "./app/dns/fakedns", "./app/dispatcher", "-run", "Persistent", "-count=1"], cwd=source, check=True)
        subprocess.run([go, "build", "-trimpath", "-ldflags", "-s -w -buildid=", "-o", str(destination), "./main"], cwd=source, env=env, check=True)
    metadata = {"format": "teavpn-persistent-fakedns-v1", "target": args.target,
                "host": platform.platform(), "artifact": destination.name,
                "sha256": hashlib.sha256(destination.read_bytes()).hexdigest(),
                "extension_files": {path.name: hashlib.sha256(path.read_bytes()).hexdigest()
                                    for path in sorted(Path(__file__).parent.glob("*.go"))}}
    (output / "build.json").write_text(json.dumps(metadata, indent=2) + "\n")


if __name__ == "__main__":
    main()
