import argparse
import hashlib
import json
import math
import os
import re
import shutil
import stat
import sys
import tempfile
import time
from contextlib import contextmanager, suppress
from datetime import UTC, datetime
from pathlib import Path
from typing import NamedTuple

RECEIPTS = Path("/var/lib/qa-job-searcher/backup-receipts")
ROOT_UID = 0
ROOT_GID = 0
ARCHIVE_SUFFIX = ".tar.gz"
MINIMUM_COPIES = 2
DAILY_RETENTION_SECONDS = 7 * 86400
MAX_RECEIPT_BYTES = 4096
BACKUP_NAME = re.compile(r"daily-[0-9]{8}T[0-9]{6}Z")
SHA256 = re.compile(r"[0-9a-f]{64}")
MOUNT_ESCAPE = re.compile(r"\\([0-7]{3})")


class Receipt(NamedTuple):
    archive_sha256: str
    manifest_sha256: str
    expires_at: float


def _backup_time(name):
    if not BACKUP_NAME.fullmatch(name):
        raise ValueError("Invalid backup name")
    return datetime.strptime(name, "daily-%Y%m%dT%H%M%SZ").replace(tzinfo=UTC)


def _validate_receipt(value, now):
    if not isinstance(value, dict) or value.keys() != set(Receipt._fields):
        raise ValueError("Invalid backup receipt fields")
    archive, manifest, expires = (value[key] for key in Receipt._fields)
    if not all(
        isinstance(digest, str) and SHA256.fullmatch(digest) for digest in (archive, manifest)
    ):
        raise ValueError("Invalid backup receipt checksum")
    if type(expires) not in (int, float) or not now < expires < math.inf:
        raise ValueError("Invalid or expired backup receipt")
    return Receipt(archive, manifest, expires)


def _mount_paths():
    if sys.platform != "linux":
        return set()
    mount_info = Path("/proc/self/mountinfo").read_text(encoding="utf-8", errors="surrogateescape")
    return {
        Path(MOUNT_ESCAPE.sub(lambda match: chr(int(match[1], 8)), line.split()[4]))
        for line in mount_info.splitlines()
    }


def _directory_info(path, mounts):
    if ".." in path.parts or any(parent.is_symlink() for parent in path.parents):
        raise ValueError("Unsafe backup directory")
    info = path.lstat()
    if not stat.S_ISDIR(info.st_mode) or path in mounts or path.is_mount():
        raise ValueError("Unsafe backup directory")
    return info


def _private(info, mode):
    return (
        info.st_uid == ROOT_UID and info.st_gid == ROOT_GID and stat.S_IMODE(info.st_mode) == mode
    )


def _receipt_directory(path, mounts):
    info = _directory_info(path, mounts)
    if not _private(info, 0o700):
        raise ValueError("Unsafe backup receipt directory permissions")
    return info.st_dev


def _regular(info, device):
    return stat.S_ISREG(info.st_mode) and info.st_dev == device and info.st_nlink == 1


@contextmanager
def _read_file(path, device, mounts, *, private=False):
    if path in mounts or not _regular(path.lstat(), device):
        raise ValueError("Unsafe backup file")
    descriptor = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
    with os.fdopen(descriptor, "rb") as stream:
        info = os.fstat(stream.fileno())
        if not _regular(info, device) or (private and not _private(info, 0o600)):
            raise ValueError("Unsafe backup file permissions")
        yield stream


def _read_receipt(path, device, mounts, now):
    with _read_file(path, device, mounts, private=True) as stream:
        payload = stream.read(MAX_RECEIPT_BYTES + 1)
    if len(payload) > MAX_RECEIPT_BYTES:
        raise ValueError("Backup receipt is too large")
    return _validate_receipt(json.loads(payload), now)


def _matches_hash(path, device, mounts, expected):
    with _read_file(path, device, mounts) as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest() == expected


def _rethrow(error):
    raise error


def _safe_tree(path, device, mounts):
    if any(path in mount.parents for mount in mounts):
        return False
    for _, directories, files, descriptor in os.fwalk(path, onerror=_rethrow):
        for name in directories + files:
            info = os.stat(name, dir_fd=descriptor, follow_symlinks=False)
            if info.st_dev != device or not (stat.S_ISDIR(info.st_mode) or _regular(info, device)):
                return False
    return True


def _backup_names(root, device, mounts, now, *, suffix, directory):
    names = []
    for path in root.iterdir():
        if not path.name.endswith(suffix) or path in mounts:
            continue
        name = path.name.removesuffix(suffix)
        try:
            if _backup_time(name).timestamp() > now:
                continue
            info = path.lstat()
            if directory:
                if (
                    stat.S_ISDIR(info.st_mode)
                    and info.st_dev == device
                    and _regular((path / "manifest.json").lstat(), device)
                ):
                    names.append(name)
            elif _regular(info, device):
                names.append(name)
        except (OSError, ValueError, OverflowError):
            continue
    return sorted(names, reverse=True)


def _available_backups(root, mounts, now, *, suffix, directory):
    try:
        device = _directory_info(root, mounts).st_dev
        return device, _backup_names(root, device, mounts, now, suffix=suffix, directory=directory)
    except (OSError, ValueError):
        return None, []


def _version(info):
    return info.st_dev, info.st_ino, info.st_size, info.st_mtime_ns, info.st_ctime_ns


def _unchanged(versions):
    return all(_version(path.lstat()) == version for path, version in versions.items())


def _verified_expanded(path, device, mounts, receipt):
    directory = _directory_info(path, mounts)
    if directory.st_dev != device:
        return {}
    files = path / "files"
    dump = path / "postgres.dump"
    manifest = path / "manifest.json"
    dump_info = dump.lstat()
    files_info = _directory_info(files, mounts)
    if not _regular(dump_info, device) or not dump_info.st_size or files_info.st_dev != device:
        return {}
    versions = {
        path: _version(directory),
        files: _version(files_info),
        dump: _version(dump_info),
        manifest: _version(manifest.lstat()),
    }
    if _safe_tree(path, device, mounts) and _matches_hash(
        manifest, device, mounts, receipt.manifest_sha256
    ):
        return versions
    return {}


def _verified_archive(path, device, mounts, receipt):
    info = path.lstat()
    if info.st_size and _matches_hash(path, device, mounts, receipt.archive_sha256):
        return {path: _version(info)}
    return {}


def _report_cleanup_failure(name, artifact, error):
    print(
        json.dumps(
            {
                "event": "release_backup_skipped",
                "backup": name,
                "artifact": artifact,
                "reason": type(error).__name__,
            }
        ),
        flush=True,
    )


def _reclaim_area(root, device, mounts, names, proofs, now, *, expanded):
    names = [name for name in names if name in proofs]
    if len(names) <= MINIMUM_COPIES:
        return set()
    suffix = "" if expanded else ARCHIVE_SUFFIX
    verify = _verified_expanded if expanded else _verified_archive
    protected = {}
    days = set()
    removed = set()
    confirmed = 0
    for name in names:
        path = root / (name + suffix)
        try:
            versions = verify(path, device, mounts, proofs[name])
            if not _unchanged(protected):
                break
            if not versions or not _unchanged(versions):
                continue
            confirmed += 1
            created = _backup_time(name)
            daily = expanded and created.timestamp() >= now - DAILY_RETENTION_SECONDS
            if confirmed <= MINIMUM_COPIES or (daily and created.date() not in days):
                protected.update(versions)
                days.add(created.date())
                continue
            if expanded:
                shutil.rmtree(path)
            else:
                path.unlink()
            removed.add(name)
        except (OSError, ValueError) as error:
            _report_cleanup_failure(name, "expanded" if expanded else "archive", error)
    return removed


def reclaim_local_backups(
    backup_root: Path, exports: Path, receipts: Path, *, now: float
) -> list[str]:
    if not math.isfinite(now) or not shutil.rmtree.avoids_symlink_attacks:
        return []
    backup_root, exports, receipts = (path.absolute() for path in (backup_root, exports, receipts))
    try:
        mounts = _mount_paths()
        receipt_device = _receipt_directory(receipts, mounts)
    except (OSError, ValueError, IndexError):
        return []

    backup_device, expanded = _available_backups(
        backup_root, mounts, now, suffix="", directory=True
    )
    export_device, archives = _available_backups(
        exports, mounts, now, suffix=ARCHIVE_SUFFIX, directory=False
    )
    proofs = {}
    for name in set(expanded) | set(archives):
        try:
            proofs[name] = _read_receipt(receipts / (name + ".json"), receipt_device, mounts, now)
        except (OSError, ValueError, RecursionError):
            continue
    removed = _reclaim_area(
        backup_root, backup_device, mounts, expanded, proofs, now, expanded=True
    )
    removed.update(
        _reclaim_area(exports, export_device, mounts, archives, proofs, now, expanded=False)
    )
    return sorted(removed)


def record_backup_receipt(
    receipts: Path,
    name: str,
    archive_sha256: str,
    manifest_sha256: str,
    expires_at: float,
    *,
    now: float,
) -> None:
    _backup_time(name)
    receipt = _validate_receipt(Receipt(archive_sha256, manifest_sha256, expires_at)._asdict(), now)
    if os.geteuid() != ROOT_UID:
        raise PermissionError("Recording a backup receipt requires root")
    receipts = receipts.absolute()
    mounts = _mount_paths()
    _directory_info(receipts.parent, mounts)
    with suppress(FileExistsError):
        receipts.mkdir(mode=0o700)
    device = _receipt_directory(receipts, mounts)
    target = receipts / (name + ".json")
    with tempfile.NamedTemporaryFile(
        mode="w", encoding="utf-8", dir=receipts, delete=False
    ) as file:
        temporary = Path(file.name)
        try:
            os.fchown(file.fileno(), ROOT_UID, ROOT_GID)
            os.fchmod(file.fileno(), 0o600)
            json.dump(receipt._asdict(), file)
            file.flush()
            os.fsync(file.fileno())
            try:
                os.link(temporary, target, follow_symlinks=False)
            except FileExistsError:
                if _read_receipt(target, device, mounts, now) != receipt:
                    raise ValueError("Backup receipt already exists with different data") from None
        finally:
            temporary.unlink()


def main():
    parser = argparse.ArgumentParser()
    commands = parser.add_subparsers(dest="command", required=True)
    record = commands.add_parser("record")
    record.add_argument("name")
    record.add_argument("archive_sha256")
    record.add_argument("manifest_sha256")
    record.add_argument("expires_at", type=float)
    arguments = parser.parse_args()
    record_backup_receipt(
        RECEIPTS,
        arguments.name,
        arguments.archive_sha256,
        arguments.manifest_sha256,
        arguments.expires_at,
        now=time.time(),
    )


if __name__ == "__main__":
    main()
