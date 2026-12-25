import hashlib
import json
import os
import shutil
import stat
import sys
from datetime import UTC, datetime
from pathlib import Path

import pytest

from ci import backup_cleanup as cleanup

NOW = datetime(2026, 12, 21, tzinfo=UTC).timestamp()
OLDER = "daily-20261218T020000Z"
SAME_DAY = "daily-20261218T040000Z"
SECOND = "daily-20261219T020000Z"
LATEST = "daily-20261219T040000Z"
MANIFEST = b'{"format":1}'
ARCHIVE = b"synthetic compressed backup"


@pytest.fixture
def backup_paths(tmp_path, monkeypatch):
    monkeypatch.setattr(cleanup, "ROOT_UID", os.geteuid())
    monkeypatch.setattr(cleanup, "ROOT_GID", os.getegid())
    paths = [tmp_path / name for name in ("expanded", "exports", "receipts")]
    for path in paths:
        path.mkdir(mode=0o700)
    return paths


def digest(value):
    return hashlib.sha256(value).hexdigest()


def receipt(expires_at=NOW + 1, **overrides):
    return {
        "archive_sha256": digest(ARCHIVE),
        "manifest_sha256": digest(MANIFEST),
        "expires_at": expires_at,
        **overrides,
    }


def add_backup(paths, name, *, proof=None):
    backup_root, exports, receipts = paths
    directory = backup_root / name
    directory.mkdir()
    (directory / "manifest.json").write_bytes(MANIFEST)
    (directory / "postgres.dump").write_bytes(b"synthetic database dump")
    payload = directory / "files" / "nested"
    payload.mkdir(parents=True)
    (payload / "synthetic.txt").write_bytes(b"synthetic private data")
    archive = exports / (name + ".tar.gz")
    archive.write_bytes(ARCHIVE)
    (exports / (name + ".tar.gz.sha256")).write_text(digest(ARCHIVE))
    record = receipts / (name + ".json")
    record.write_text(json.dumps(receipt() if proof is None else proof))
    record.chmod(0o600)
    return directory, archive, record


@pytest.fixture
def populated(backup_paths):
    for name in (OLDER, SAME_DAY, SECOND, LATEST):
        add_backup(backup_paths, name)
    return backup_paths


def test_reclaim_keeps_two_latest_expanded_and_latest_per_utc_day(populated):
    expanded, exports, receipts = populated
    add_backup(populated, "daily-20261217T230000Z")
    add_backup(populated, "daily-20261220T025500Z")
    invalid = [
        "daily-20261218T250000Z",
        "daily-20261218T040000Z-release",
        "daily-20261220T240000Z",
        "daily-20261232T232323Z",
        "daily-20270101T000000Z",
        "weekly-20261218T010000Z",
    ]
    for name in invalid:
        add_backup(populated, name)
    (expanded / "daily-20261218T040001Z").mkdir()
    incomplete = expanded / "daily-20261220T235959Z"
    incomplete.mkdir()

    assert cleanup.reclaim_local_backups(*populated, now=NOW) == [
        "daily-20261217T230000Z",
        OLDER,
        SAME_DAY,
        SECOND,
    ]
    assert not (expanded / OLDER).exists()
    assert (expanded / SAME_DAY / "manifest.json").read_bytes() == MANIFEST
    assert not (expanded / SECOND).exists()
    assert (expanded / LATEST).is_dir()
    assert (expanded / "daily-20261220T025500Z").is_dir()
    assert (exports / (LATEST + ".tar.gz")).is_file()
    assert (exports / (OLDER + ".tar.gz.sha256")).is_file()
    assert (receipts / (OLDER + ".json")).is_file()
    assert incomplete.is_dir()
    assert all(
        (expanded / name).is_dir() and (exports / (name + ".tar.gz")).exists() for name in invalid
    )
    assert cleanup.reclaim_local_backups(*populated, now=NOW) == []


def test_protects_two_expanded_even_on_same_day(populated):
    expanded, *_ = populated
    assert cleanup.reclaim_local_backups(*populated, now=NOW) == [OLDER, SAME_DAY]
    assert (expanded / LATEST).is_dir()
    assert (expanded / SECOND).is_dir()
    assert (expanded / SAME_DAY).is_dir()


@pytest.mark.parametrize("defect", ["missing", "expired", "malformed", "mismatch"])
def test_unconfirmed_backups_do_not_displace_newest_or_daily_copies(populated, defect):
    expanded, exports, _ = populated
    for name in ("daily-20261219T060000Z", "daily-20261219T080000Z", "daily-20261218T060000Z"):
        directory, archive, proof = add_backup(populated, name)
        if defect == "missing":
            proof.unlink()
        elif defect == "expired":
            proof.write_text(json.dumps(receipt(NOW)))
        elif defect == "malformed":
            proof.write_text("{")
        else:
            archive.write_bytes(b"partial upload")
            (directory / "manifest.json").write_bytes(b"incomplete")

    assert cleanup.reclaim_local_backups(*populated, now=NOW) == [OLDER, SAME_DAY]
    assert (expanded / SAME_DAY).is_dir()
    for name in (LATEST, SECOND):
        assert (expanded / name).is_dir()
        assert (exports / (name + ".tar.gz")).is_file()


@pytest.mark.parametrize("defect", ["dump", "empty dump", "files", "linked", "unsafe tree"])
def test_incomplete_expanded_copies_do_not_displace_confirmed_ones(populated, defect):
    expanded, exports, _ = populated
    newer = "daily-20261219T060000Z"
    daily = "daily-20261218T060000Z"
    for name in (newer, daily):
        directory, _, _ = add_backup(populated, name)
        if defect == "dump":
            (directory / "postgres.dump").unlink()
        elif defect == "empty dump":
            (directory / "postgres.dump").write_bytes(b"")
        elif defect == "files":
            shutil.rmtree(directory / "files")
        elif defect == "linked":
            (directory / "postgres.dump").unlink()
            (directory / "postgres.dump").symlink_to(expanded / LATEST / "postgres.dump")
        else:
            (directory / "files" / "unsafe").symlink_to(expanded / LATEST)

    cleanup.reclaim_local_backups(*populated, now=NOW)
    assert all((expanded / name).is_dir() for name in (newer, daily, LATEST, SECOND, SAME_DAY))
    assert not (expanded / OLDER).exists()
    assert sorted(path.name for path in exports.glob("*.tar.gz")) == [
        name + ".tar.gz" for name in (LATEST, newer)
    ]


def test_incomplete_archive_protects_older_archives_independently(populated):
    expanded, exports, _ = populated
    _, archive, _ = add_backup(populated, "daily-20261219T060000Z")
    archive.write_bytes(b"truncated")
    cleanup.reclaim_local_backups(*populated, now=NOW)
    assert not (expanded / SECOND).exists()
    assert archive.read_bytes() == b"truncated"
    assert (exports / (LATEST + ".tar.gz")).exists()
    assert (exports / (SECOND + ".tar.gz")).exists()
    assert not (exports / (SAME_DAY + ".tar.gz")).exists()


def test_daily_retention_is_seven_rolling_days_inclusive(populated):
    now = NOW + 3600
    recent, _, _ = add_backup(populated, "daily-20261214T010000Z", proof=receipt(now + 1))
    old, _, _ = add_backup(populated, "daily-20261213T235959Z", proof=receipt(now + 1))
    expired, archive, _ = add_backup(populated, "daily-20261212T210000Z", proof=receipt(now))
    for name in (LATEST, SECOND):
        (populated[2] / (name + ".json")).write_text(json.dumps(receipt(now + 1)))

    cleanup.reclaim_local_backups(*populated, now=now)
    assert recent.is_dir()
    assert not old.exists()
    assert expired.is_dir() and archive.is_file()
    cleanup.reclaim_local_backups(*populated, now=now + 0.5)
    assert not recent.exists()


def test_protects_two_confirmed_per_kind_even_when_all_are_older_than_a_week(backup_paths):
    oldest, older_archive, _ = add_backup(backup_paths, "daily-20261210T010000Z")
    second, second_archive, _ = add_backup(backup_paths, "daily-20261211T010000Z")
    newest, newest_archive, _ = add_backup(backup_paths, "daily-20261212T010000Z")
    assert cleanup.reclaim_local_backups(*backup_paths, now=NOW) == [oldest.name]
    assert not oldest.exists() and not older_archive.exists()
    assert all(path.exists() for path in (second, second_archive, newest, newest_archive))


def test_archive_hashes_are_read_once_and_only_if_more_than_two_have_receipts(
    populated, monkeypatch
):
    checked = []
    original = cleanup._matches_hash

    def track(path, *args):
        if path.name.endswith(".tar.gz"):
            checked.append(path.name)
        return original(path, *args)

    monkeypatch.setattr(cleanup, "_matches_hash", track)
    cleanup.reclaim_local_backups(*populated, now=NOW)
    assert sorted(checked) == [name + ".tar.gz" for name in (OLDER, SAME_DAY, SECOND, LATEST)]
    checked.clear()
    add_backup(populated, "daily-20261219T070000Z", proof=receipt(NOW))
    cleanup.reclaim_local_backups(*populated, now=NOW)
    assert checked == []


@pytest.mark.parametrize("artifact", ["archive", "expanded"])
def test_replaced_artifact_is_skipped_after_hashing(populated, monkeypatch, artifact):
    expanded, exports, _ = populated
    path = expanded / OLDER if artifact == "expanded" else exports / (OLDER + ".tar.gz")
    checked = path / "manifest.json" if artifact == "expanded" else path
    original = cleanup._matches_hash

    def replace_after_hash(target, *args):
        matches = original(target, *args)
        if target == checked:
            target.rename(target.with_name("original"))
            target.write_bytes(b"replacement")
        return matches

    monkeypatch.setattr(cleanup, "_matches_hash", replace_after_hash)
    cleanup.reclaim_local_backups(*populated, now=NOW)
    assert checked.read_bytes() == b"replacement"


def test_a_changed_protected_copy_stops_only_its_own_area(populated, monkeypatch):
    expanded, exports, _ = populated
    original = cleanup._matches_hash

    def corrupt_protected_after_hash(target, *args):
        matches = original(target, *args)
        if target == exports / (SAME_DAY + ".tar.gz"):
            (exports / (LATEST + ".tar.gz")).write_bytes(b"corrupted")
        return matches

    monkeypatch.setattr(cleanup, "_matches_hash", corrupt_protected_after_hash)
    assert cleanup.reclaim_local_backups(*populated, now=NOW) == [OLDER]
    assert not (expanded / OLDER).exists()
    assert (exports / (SAME_DAY + ".tar.gz")).is_file()
    assert (exports / (OLDER + ".tar.gz")).is_file()


@pytest.mark.parametrize(
    "defect",
    [
        "missing",
        "expired",
        "bad fields",
        "not an object",
        "bad archive digest",
        "bad manifest digest",
        "bad checksum type",
        "bool expiration",
        "infinite expiration",
        "receipt mode",
        "receipt symlink",
        "receipt hardlink",
        "malformed JSON",
        "large receipt",
        "nonregular receipt",
    ],
)
def test_missing_or_untrusted_receipt_keeps_both_local_copies(populated, tmp_path, defect):
    expanded, exports, receipts = populated
    path = receipts / (OLDER + ".json")
    values = {
        "expired": receipt(NOW),
        "bad fields": receipt(unexpected=1),
        "not an object": [],
        "bad archive digest": receipt(archive_sha256="z" * 64),
        "bad manifest digest": receipt(manifest_sha256="f" * 65),
        "bad checksum type": receipt(archive_sha256=1),
        "bool expiration": receipt(True),
        "infinite expiration": receipt(float("inf")),
    }
    if defect in values:
        path.write_text(json.dumps(values[defect]))
    if defect in {"missing", "receipt symlink", "receipt hardlink", "nonregular receipt"}:
        path.unlink()
    if defect in {"receipt symlink", "receipt hardlink"}:
        other = tmp_path / "outside-receipt"
        other.write_text(json.dumps(receipt()))
        other.chmod(0o600)
        if defect == "receipt symlink":
            path.symlink_to(other)
        else:
            os.link(other, path)
    if defect == "nonregular receipt":
        path.mkdir()
    if defect == "receipt mode":
        path.chmod(0o644)
    if defect == "malformed JSON":
        path.write_text("{")
    if defect == "large receipt":
        path.write_bytes(b" " * (cleanup.MAX_RECEIPT_BYTES + 1))

    assert OLDER not in cleanup.reclaim_local_backups(*populated, now=NOW)
    assert (expanded / OLDER).is_dir()
    assert (exports / (OLDER + ".tar.gz")).is_file()


@pytest.mark.parametrize("artifact", ["archive", "manifest"])
def test_rechecks_local_checksums_independently(populated, artifact):
    root, exports, _ = populated
    expanded = root / OLDER
    archive = exports / (OLDER + ".tar.gz")
    changed = archive if artifact == "archive" else expanded / "manifest.json"
    changed.write_bytes(b"modified")
    assert cleanup.reclaim_local_backups(*populated, now=NOW) == [OLDER, SAME_DAY]
    assert expanded.exists() is (artifact == "manifest")
    assert archive.exists() is (artifact == "archive")


@pytest.mark.parametrize("entry", ["linked directory", "linked file", "hardlink", "mount", "fifo"])
def test_expanded_backup_with_unsafe_subtree_is_retained(populated, tmp_path, monkeypatch, entry):
    expanded, *_ = populated
    directory = expanded / OLDER
    outside = tmp_path / "external"
    outside.mkdir()
    private_file = outside / "keep"
    private_file.write_bytes(b"keep")
    node = directory / "files" / "nested" / "unsafe"
    if entry == "linked directory":
        node.symlink_to(outside, target_is_directory=True)
    if entry == "linked file":
        node.symlink_to(private_file)
    if entry == "hardlink":
        os.link(private_file, node)
    if entry == "mount":
        node.mkdir()
        monkeypatch.setattr(cleanup, "_mount_paths", lambda: {node})
    if entry == "fifo":
        os.mkfifo(node)

    cleanup.reclaim_local_backups(*populated, now=NOW)

    assert node.exists()
    assert private_file.read_bytes() == b"keep"


def test_rejects_archive_symlink_and_mounted_manifest(populated, tmp_path, monkeypatch):
    expanded, exports, _ = populated
    manifest = expanded / OLDER / "manifest.json"
    monkeypatch.setattr(cleanup, "_mount_paths", lambda: {manifest})
    protected = tmp_path / "outside"
    protected.write_bytes(ARCHIVE)
    archive = exports / (OLDER + ".tar.gz")
    archive.unlink()
    archive.symlink_to(protected)

    assert OLDER not in cleanup.reclaim_local_backups(*populated, now=NOW)
    assert manifest.exists()
    assert archive.is_symlink() and protected.read_bytes() == ARCHIVE


@pytest.mark.parametrize(
    "defect", ["symlink", "ancestor symlink", "mount", "bad mode", "bad owner"]
)
def test_unsafe_receipts_directory_disables_cleanup(populated, tmp_path, monkeypatch, defect):
    expanded, exports, receipts = populated
    other = tmp_path / "other"
    if defect == "symlink":
        receipts.rename(other)
        receipts.symlink_to(other, target_is_directory=True)
    if defect == "ancestor symlink":
        other.symlink_to(receipts.parent, target_is_directory=True)
        receipts = other / receipts.name
    if defect == "mount":
        monkeypatch.setattr(cleanup, "_mount_paths", lambda: {receipts})
    if defect == "bad mode":
        receipts.chmod(0o755)
    if defect == "bad owner":
        monkeypatch.setattr(cleanup, "ROOT_UID", os.geteuid() + 1)

    assert cleanup.reclaim_local_backups(expanded, exports, receipts, now=NOW) == []
    assert (expanded / OLDER).is_dir()


def test_reads_linux_mountinfo_including_same_filesystem_binds(monkeypatch):
    monkeypatch.setattr(sys, "platform", "linux")

    def read(path, **kwargs):
        assert str(path) == "/proc/self/mountinfo"
        return (
            "25 1 8:1 / / rw - ext4 /dev/vda1 rw\n"
            "30 25 8:1 /source /path\\040with\\134slash rw - ext4 /dev/vda1 rw\n"
        )

    monkeypatch.setattr(Path, "read_text", read)

    assert cleanup._mount_paths() == {Path("/"), Path("/path with\\slash")}


def test_cleanup_rejects_unusable_clock_or_unsafe_rmtree(populated, monkeypatch):
    assert cleanup.reclaim_local_backups(*populated, now=float("nan")) == []
    monkeypatch.setattr(cleanup.shutil.rmtree, "avoids_symlink_attacks", False)

    assert cleanup.reclaim_local_backups(*populated, now=NOW) == []


def test_failed_file_scan_and_deletion_leave_candidates(populated, monkeypatch, capsys):
    expanded, exports, _ = populated
    original = cleanup.os.fwalk

    def walk(path, *, onerror):
        if path.name == OLDER:
            onerror(PermissionError(f"Unable to scan {path}"))
        return original(path, onerror=onerror)

    unlink = Path.unlink

    def fail_unlink(path, *args, **kwargs):
        if path.name == OLDER + ".tar.gz":
            raise PermissionError(f"Unable to remove {path}")
        return unlink(path, *args, **kwargs)

    monkeypatch.setattr(cleanup.os, "fwalk", walk)
    monkeypatch.setattr(Path, "unlink", fail_unlink)
    assert cleanup.reclaim_local_backups(*populated, now=NOW) == [SAME_DAY]
    assert (expanded / OLDER).is_dir()
    assert (exports / (OLDER + ".tar.gz")).is_file()
    assert [json.loads(line) for line in capsys.readouterr().out.splitlines()] == [
        {
            "event": "release_backup_skipped",
            "backup": OLDER,
            "artifact": artifact,
            "reason": "PermissionError",
        }
        for artifact in ("expanded", "archive")
    ]


def test_record_creates_private_receipt_and_accepts_exact_retry(backup_paths):
    *_, receipts = backup_paths
    receipts.rmdir()
    values = (receipts, OLDER, digest(ARCHIVE), digest(MANIFEST), NOW + 1)
    cleanup.record_backup_receipt(*values, now=NOW)
    target = receipts / (OLDER + ".json")
    initial = target.stat()

    cleanup.record_backup_receipt(*values, now=NOW)

    assert target.stat().st_ino == initial.st_ino
    assert stat.S_IMODE(initial.st_mode) == 0o600
    assert stat.S_IMODE(receipts.stat().st_mode) == 0o700
    assert sorted(receipts.iterdir()) == [target]
    assert json.loads(target.read_text()) == receipt()


@pytest.mark.parametrize("defect", ["different", "malformed", "symlink", "loose", "nonroot"])
def test_record_never_overwrites_unknown_receipt(backup_paths, tmp_path, monkeypatch, defect):
    *_, receipts = backup_paths
    target = receipts / (OLDER + ".json")
    existing = tmp_path / "outside" if defect == "symlink" else target
    contents = b"unrecognized" if defect == "malformed" else json.dumps(receipt(NOW + 2)).encode()
    existing.write_bytes(contents)
    existing.chmod(0o644 if defect == "loose" else 0o600)
    if defect == "symlink":
        target.symlink_to(existing)
    if defect == "nonroot":
        monkeypatch.setattr(cleanup, "ROOT_UID", os.geteuid() + 1)

    with pytest.raises((ValueError, PermissionError)):
        cleanup.record_backup_receipt(
            receipts, OLDER, digest(ARCHIVE), digest(MANIFEST), NOW + 1, now=NOW
        )

    assert existing.read_bytes() == contents
    assert list(receipts.iterdir()) == [target]


def test_record_cli_validates_and_writes_backup_receipt(backup_paths, monkeypatch):
    *_, receipts = backup_paths
    monkeypatch.setattr(cleanup, "RECEIPTS", receipts)
    monkeypatch.setattr(cleanup.time, "time", lambda: NOW)
    monkeypatch.setattr(
        sys,
        "argv",
        ["backup_cleanup.py", "record", OLDER, digest(ARCHIVE), digest(MANIFEST), str(NOW + 1)],
    )

    cleanup.main()

    assert json.loads((receipts / (OLDER + ".json")).read_text()) == receipt()


@pytest.mark.parametrize("defect", ["missing", "symlink", "mount"])
@pytest.mark.parametrize("area", ["expanded", "exports"])
def test_cleanup_uses_safe_area_when_other_area_is_unavailable(
    populated, tmp_path, monkeypatch, defect, area
):
    expanded, exports, _ = populated
    unavailable = expanded if area == "expanded" else exports
    hidden = tmp_path / "hidden"
    if defect == "mount":
        monkeypatch.setattr(cleanup, "_mount_paths", lambda: {unavailable})
        hidden = unavailable
    else:
        unavailable.rename(hidden)
        if defect == "symlink":
            unavailable.symlink_to(hidden, target_is_directory=True)

    removed = cleanup.reclaim_local_backups(*populated, now=NOW)

    if area == "expanded":
        assert removed == [OLDER, SAME_DAY]
        assert (hidden / OLDER / "manifest.json").is_file()
        assert not (exports / (OLDER + ".tar.gz")).exists()
    else:
        assert removed == [OLDER]
        assert (hidden / (OLDER + ".tar.gz")).is_file()
        assert not (expanded / OLDER).exists()
