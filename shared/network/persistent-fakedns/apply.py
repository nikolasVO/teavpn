#!/usr/bin/env python3
"""Apply the reviewed TeaVPN FakeDNS extension to a pinned Xray source tree.

Only the byte-identical FakeDNS implementation in v26.10.21/v26.10.31 is accepted.
The unmodified core remains available for unenrolled legacy clients.
"""
import argparse
import hashlib
import shutil
from pathlib import Path

ORIGINAL_SHA256 = "99dd604aaf1043758c16ba246a936e3f03fd18c2dab282894d0ce9d91810b6de"
DISPATCHER_SHA256 = "29100330a020d75b5f4b77b8eec20779960a8768e765c99c1003e2b1475746fb"


def apply_dispatcher(source: Path) -> None:
    package = source / "app/dispatcher"
    target = package / "default.go"
    data = target.read_bytes()
    if hashlib.sha256(data).hexdigest() != DISPATCHER_SHA256:
        raise ValueError("unexpected dispatcher source")
    text = data.decode("utf-8")
    before = "if !sniffingRequest.Enabled {"
    if text.count(before) != 2:
        raise ValueError("unexpected sniff configuration checks")
    text = text.replace(before, "if !sniffingRequest.Enabled && !isPersistentFakeDestination(ctx, destination) {")
    for indent, ending in (("\t\t\t", "return"), ("\t\t", "return err")):
        before = "\n" + indent + "result, err := sniffer(ctx, cReader, sniffingRequest.MetadataOnly, destination.Network)"
        after = before + "\n" + indent + "if err == errPersistentDestinationConflict {\n" + indent + "\tcommon.Close(outbound.Writer)\n" + indent + "\tcommon.Interrupt(outbound.Reader)\n" + indent + "\t" + ending + "\n" + indent + "}"
        if text.count(before) != 1:
            raise ValueError("unexpected sniffer location")
        text = text.replace(before, after)
    before = "func sniffer(ctx context.Context, cReader *cachedReader, metadataOnly bool, network net.Network) (SniffResult, error) {"
    after = before + "\n\tif result, err, handled := persistentDestinationGuard(ctx, cReader, network); handled { return result, err }"
    if text.count(before) != 1:
        raise ValueError("unexpected sniffer function")
    target.write_text(text.replace(before, after))
    for name in ("dispatcher_guard.go", "dispatcher_guard_test.go"):
        candidate = Path(__file__).with_name(name)
        if candidate.exists():
            shutil.copyfile(candidate, package / name)


def apply(source: Path) -> None:
    package = source / "app/dns/fakedns"
    target = package / "fake.go"
    data = target.read_bytes()
    if hashlib.sha256(data).hexdigest() != ORIGINAL_SHA256:
        raise ValueError("unexpected FakeDNS source; use the exact pinned upstream tag")
    text = data.decode("utf-8")
    replacements = [
        ('"math/big"', '"math/big"\n\t"os"'),
        ('config *FakeDnsPool\n}', 'config *FakeDnsPool\n\tpersistent *persistentPool\n}'),
        ('// nothing to do for now, just wait GC\n\treturn nil',
         'fkdns.mu.Lock()\n\tdefer fkdns.mu.Unlock()\n\tif fkdns.persistent != nil { return fkdns.persistent.file.Close() }\n\treturn nil'),
        ('fkdns.domainToIP = cache.NewLru(lruSize)\n\tfkdns.ipRange = ipRange',
         'fkdns.ipRange = ipRange\n\tif directory := os.Getenv("TEAVPN_FAKEDNS_STATE_DIR"); directory != "" {\n\t\tpool, err := openPersistentPool(directory, ipRange, lruSize)\n\t\tif err != nil { return err }\n\t\tfkdns.persistent = pool\n\t\treturn nil\n\t}\n\tfkdns.domainToIP = cache.NewLru(lruSize)'),
        ('defer fkdns.mu.Unlock()\n\tif v, ok := fkdns.domainToIP.Get(domain); ok {',
         'defer fkdns.mu.Unlock()\n\tif fkdns.persistent != nil { return fkdns.persistent.lookup(domain) }\n\tif v, ok := fkdns.domainToIP.Get(domain); ok {'),
        ('func (fkdns *Holder) GetDomainFromFakeDNS(ip net.Address) string {',
         'func (fkdns *Holder) GetDomainFromFakeDNS(ip net.Address) string {\n\tfkdns.mu.Lock()\n\tdefer fkdns.mu.Unlock()\n\tif fkdns.persistent != nil { return fkdns.persistent.restore(ip) }'),
    ]
    for before, after in replacements:
        if text.count(before) != 1:
            raise ValueError(f"ambiguous patch location: {before[:50]}")
        text = text.replace(before, after)
    target.write_text(text)
    for name in ("persistent.go", "persistent_lock_unix.go", "persistent_lock_unsupported.go", "persistent_test.go"):
        candidate = Path(__file__).with_name(name)
        if candidate.exists():
            shutil.copyfile(candidate, package / name)
    version_file = source / "core/core.go"
    version_source = version_file.read_text()
    original_version = 'return fmt.Sprintf("%v.%v.%v", Version_x, Version_y, Version_z)'
    if version_source.count(original_version) != 1:
        raise ValueError("unrecognized upstream version function")
    version_file.write_text(version_source.replace(
        original_version,
        'return fmt.Sprintf("%v.%v.%v-teavpn-persistent-fakedns-v1", Version_x, Version_y, Version_z)',
    ))
    apply_dispatcher(source)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path)
    apply(parser.parse_args().source)
