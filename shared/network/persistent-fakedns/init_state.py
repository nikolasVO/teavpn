#!/usr/bin/env python3
"""Explicit first-enrollment allocator provisioning; never repair/reset state.

Android must implement this same byte format using its private noBackup directory.
On OpenWrt retain the directory across upgrades alongside the enrollment marker.
An existing directory, including an empty one, is ALWAYS refused.
"""
import argparse
import hashlib
import ipaddress
import json
import os
from pathlib import Path

FORMAT = "teavpn-persistent-fakedns-v1"


def provision(directory: Path, pools: list[tuple[str, int]]) -> None:
    directory = directory.absolute()
    directory.mkdir(mode=0o700, parents=False, exist_ok=False)
    os.chmod(directory, 0o700)
    for pool_text, capacity in pools:
        pool = ipaddress.ip_network(pool_text)
        if capacity < 1 or capacity > pool.num_addresses - 2:
            raise ValueError("capacity does not fit pool")
        name = hashlib.sha256(str(pool).encode("ascii")).hexdigest()[:32]
        header = json.dumps({"format": FORMAT, "pool": str(pool), "capacity": capacity},
                            separators=(",", ":")).encode("ascii") + b"\n"
        checkpoint = json.dumps({"format": FORMAT, "records": 0,
                                 "sha256": hashlib.sha256(header).hexdigest()},
                                separators=(",", ":")).encode("ascii") + b"\n"
        for suffix, data in (("journal", header), ("checkpoint", checkpoint)):
            fd = os.open(directory / f"{name}.{suffix}", os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
            with os.fdopen(fd, "wb") as handle:
                handle.write(data)
                handle.flush()
                os.fsync(handle.fileno())
    fd = os.open(directory, os.O_RDONLY)
    try:
        os.fsync(fd)
    finally:
        os.close(fd)
    fd = os.open(directory.parent, os.O_RDONLY)
    try:
        os.fsync(fd)
    finally:
        os.close(fd)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("directory", type=Path)
    parser.add_argument("--pool", action="append", help="CIDR=capacity", required=True)
    args = parser.parse_args()
    provision(args.directory, [(entry.rsplit("=", 1)[0], int(entry.rsplit("=", 1)[1])) for entry in args.pool])
