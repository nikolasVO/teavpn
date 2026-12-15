"""Independent, authenticated deletion ledger. Never restore this from an old app backup.

Optional until its separate durability/replication/retention plan is approved.
Only HMACs of internal identities are kept; this is still pseudonymous data.
An intent precedes the DB transaction so a lost response cannot resurrect access.
"""
import fcntl
import hashlib
import hmac
import json
import os
import stat
from datetime import datetime, timezone
from pathlib import Path


def canonical(value):
    return json.dumps(value, sort_keys=True, separators=(",", ":")).encode()


class Registry:
    def __init__(self, directory):
        self.directory = Path(directory)
        if not self.directory.is_absolute() or self.directory.is_symlink():
            raise ValueError("An independent absolute registry directory is required")
        info = self.directory.stat()
        if info.st_uid != os.getuid() or info.st_mode & 0o077:
            raise ValueError("Registry directory must be private and owned by this service")
        self.key = self._read("key")
        if len(self.key) != 32:
            raise ValueError("Registry needs a separately provisioned 32-byte key")

    def _read(self, name):
        fd = os.open(self.directory / name, os.O_RDONLY | os.O_NOFOLLOW)
        with os.fdopen(fd, "rb") as handle:
            info = os.fstat(handle.fileno())
            if not stat.S_ISREG(info.st_mode) or info.st_uid != os.getuid() or info.st_mode & 0o077:
                raise ValueError("Registry files must be private, owned regular files")
            return handle.read()

    def subject(self, identity):
        if not isinstance(identity, str) or not identity:
            raise ValueError("Invalid internal identity")
        return hmac.new(self.key, b"subject-v1:" + identity.encode(), hashlib.sha256).hexdigest()

    def read(self):
        try:
            raw = self._read("erasures.jsonl")
        except FileNotFoundError:
            raw = b""
        rows, previous = [], "0" * 64
        for line in raw.splitlines():
            row = json.loads(line)
            signature = row.pop("signature")
            expected = hmac.new(self.key, canonical(row), hashlib.sha256).hexdigest()
            if row.get("previous") != previous or not hmac.compare_digest(signature, expected):
                raise ValueError("Deletion ledger is corrupt or unauthenticated")
            if row.get("sequence") != len(rows) + 1:
                raise ValueError("Deletion ledger has a sequence gap")
            row["signature"] = signature
            previous = signature
            rows.append(row)
        return rows, hashlib.sha256(raw).hexdigest()

    def record(self, identities):
        subjects = sorted({self.subject(identity) for identity in identities})
        if not subjects:
            raise ValueError("Empty deletion request")
        fd = os.open(self.directory / "lock", os.O_CREAT | os.O_RDWR | os.O_NOFOLLOW, 0o600)
        with os.fdopen(fd, "r+b") as lock:
            info = os.fstat(lock.fileno())
            if info.st_uid != os.getuid() or info.st_mode & 0o077:
                raise ValueError("Unsafe registry lock")
            fcntl.flock(lock, fcntl.LOCK_EX)
            rows, digest = self.read()
            for row in rows:
                if row["subjects"] == subjects:
                    return row, digest
            row = {"version": 1, "sequence": len(rows) + 1, "subjects": subjects,
                   "requested_at": datetime.now(timezone.utc).isoformat(),
                   "previous": rows[-1]["signature"] if rows else "0" * 64}
            row["signature"] = hmac.new(self.key, canonical(row), hashlib.sha256).hexdigest()
            fd = os.open(self.directory / "erasures.jsonl", os.O_APPEND | os.O_CREAT | os.O_WRONLY | os.O_NOFOLLOW, 0o600)
            with os.fdopen(fd, "ab") as output:
                info = os.fstat(output.fileno())
                if not stat.S_ISREG(info.st_mode) or info.st_uid != os.getuid() or info.st_mode & 0o077:
                    raise ValueError("Unsafe registry ledger")
                output.write(canonical(row) + b"\n")
                output.flush(); os.fsync(output.fileno())
            directory_fd = os.open(self.directory, os.O_RDONLY)
            try:
                os.fsync(directory_fd)
            finally:
                os.close(directory_fd)
            return row, self.read()[1]


def configured_registry():
    directory = os.environ.get("TEAVPN_ERASURE_REGISTRY")
    return Registry(directory) if directory else None


async def suppress_restored_accounts(db, registry, expected_digest):
    """Apply current deletion intents before opening a restored DB to any client.

    The digest must come from the independent live authority, never the backup.
    This revokes restored access; it does not erase every held/backup record.
    """
    rows, digest = registry.read()
    if not expected_digest or not hmac.compare_digest(digest, expected_digest):
        raise ValueError("Current independent deletion ledger digest is required")
    subjects = {subject for row in rows for subject in row["subjects"]}
    identities = set()
    async for user in db.users.find({}, {"id": 1}):
        if isinstance(user.get("id"), str) and registry.subject(user["id"]) in subjects:
            identities.add(user["id"])
    async for profile in db.brew_profiles.find({}, {"_id": 1}):
        if isinstance(profile["_id"], str) and registry.subject(profile["_id"]) in subjects:
            identities.add(profile["_id"])
    # Existing deletion transaction also covers aliases, leases and Apple revocation.
    from services.tea_brew.auth import delete_account
    for identity in sorted(identities):
        profile = await db.brew_profiles.find_one({"_id": identity})
        if profile and profile.get("merged_into") in identities:
            continue
        await delete_account(db, {"sub": identity, "role": "user", "iat": datetime.now(timezone.utc).timestamp()}, record_registry=False)
    # A concurrent deletion invalidates the gate instead of blessing a stale sweep.
    if registry.read()[1] != digest:
        raise ValueError("Deletion ledger changed; repeat restore suppression")
    await db.privacy_restore_gate.update_one({"_id": "current"}, {"$set": {
        "ledger_sha256": digest, "checked_at": datetime.now(timezone.utc).isoformat(),
        "suppressed_identities": len(identities)}}, upsert=True)
    return {"ledger_sha256": digest, "suppressed_identities": len(identities), "all_data_erased": False}


async def check_restore_gate(db, registry, expected_digest):
    rows, digest = registry.read()
    gate = await db.privacy_restore_gate.find_one({"_id": "current"})
    if not expected_digest or digest != expected_digest or not gate or gate.get("ledger_sha256") != digest:
        raise ValueError("Restore gate closed: apply the current independent deletion ledger")
    subjects = {subject for row in rows for subject in row["subjects"]}
    identities = []
    async for profile in db.brew_profiles.find({}, {"_id": 1}):
        if isinstance(profile["_id"], str) and registry.subject(profile["_id"]) in subjects:
            identities.append(profile["_id"])
    pending_node = await db.admin_jobs.count_documents({
        "_id": {"$in": ["brew-account-delete:" + identity for identity in identities]}, "status": {"$ne": "done"}})
    pending_apple = await db.brew_identity_revocations.count_documents({
        "_id": {"$in": ["apple:" + identity for identity in identities]}, "status": {"$ne": "revoked"}})
    if pending_node or pending_apple:
        raise ValueError("Restore gate closed: external access/token reconciliation is pending")
    return {"restore_gate": "pass", "ledger_sha256": digest}
