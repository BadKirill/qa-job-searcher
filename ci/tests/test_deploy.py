import json
import subprocess
from types import SimpleNamespace

import pytest

from ci import deploy

COMMIT = "a" * 40


@pytest.fixture
def runtime(monkeypatch, tmp_path):
    root = tmp_path / "runtime"
    (root / ".runtime").mkdir(parents=True)
    for name in ("compose.runtime.yaml", "compose.aws.json"):
        (root / name).write_text("old-" + name)
    (root / ".runtime/runtime.env").write_text("WEB_ORIGINS=https://getcareer.app\n")
    monkeypatch.setattr(deploy, "ROOT", root)
    monkeypatch.setattr(deploy, "LOCK", tmp_path / "lock")
    monkeypatch.setattr(deploy, "CADDY", root / "Caddyfile")
    (root / "Caddyfile").write_text("old-Caddyfile")
    return root


@pytest.mark.parametrize(
    "value,length", [("../x", 40), ("A" * 40, 40), ("a" * 39, 40), ("g" * 64, 64)]
)
def test_release_identifiers_reject_shell_and_path_input(value, length):
    with pytest.raises(ValueError):
        deploy.validate_identifier(value, length)
    assert deploy.validate_identifier("a" * length, length) == "a" * length


@pytest.mark.parametrize(
    "defect",
    [
        None,
        "manifest_hash",
        "scope",
        "image_id",
        "file_hash",
        "architecture",
        "revision",
        "loaded_config",
        "old_manifest",
        "unpack_failure",
    ],
)
def test_prepare_checks_hashes_scope_architecture_and_source(runtime, monkeypatch, defect):
    image = {
        "Id": "sha256:" + "b" * 64,
        "Architecture": "arm64",
        "Os": "linux",
        "RootFS": {"Layers": ["sha256:" + "e" * 64]},
        "Config": {"Labels": {"org.opencontainers.image.revision": COMMIT}},
    }
    contents = {name: name.encode() for name in deploy.FILES}
    manifest = {
        "version": 2,
        "commit": COMMIT,
        "image_id": image["Id"],
        "image_fingerprint": deploy.fingerprint(image),
        "files": {
            name: __import__("hashlib").sha256(value).hexdigest()
            for name, value in contents.items()
        },
    }
    if defect == "old_manifest":
        manifest["version"] = 1
    if defect == "scope":
        manifest["commit"] = "c" * 40
    if defect == "image_id":
        manifest["image_id"] = "bad"
    if defect == "file_hash":
        manifest["files"]["compose.aws.json"] = "c" * 64
    contents["release.json"] = json.dumps(manifest).encode()
    expected = __import__("hashlib").sha256(contents["release.json"]).hexdigest()
    if defect == "manifest_hash":
        expected = "0" * 64

    def download(commit, name, directory):
        (directory / name).write_bytes(contents[name])

    monkeypatch.setattr(deploy, "download", download)
    if defect == "architecture":
        image["Architecture"] = "amd64"
    if defect == "revision":
        image["Config"]["Labels"] = {}
    image["Id"] = "sha256:" + "d" * 64
    if defect == "loaded_config":
        image["Config"]["User"] = "0"
    if defect in {"architecture", "revision"}:
        manifest["image_fingerprint"] = deploy.fingerprint(image)
        contents["release.json"] = json.dumps(manifest).encode()
        expected = __import__("hashlib").sha256(contents["release.json"]).hexdigest()
    commands = []

    def run(command, **kwargs):
        commands.append(command)
        if command[:2] == ["docker", "run"] and defect == "unpack_failure":
            raise subprocess.CalledProcessError(125, command)
        return SimpleNamespace(stdout=json.dumps([image]))

    monkeypatch.setattr(deploy, "run", run)
    if defect == "unpack_failure":
        with pytest.raises(subprocess.CalledProcessError):
            deploy.prepare(COMMIT, expected)
        assert [command[:2] for command in commands] == [
            ["docker", "load"],
            ["docker", "image"],
            ["docker", "run"],
        ]
    elif defect:
        with pytest.raises(ValueError):
            deploy.prepare(COMMIT, expected)
    else:
        directory = deploy.prepare(COMMIT, expected)
        assert not (directory / "runtime-image.tar.gz").exists()
        assert (directory / "release.json").is_file()
        assert [command[:2] for command in commands] == [
            ["docker", "load"],
            ["docker", "image"],
            ["docker", "run"],
            ["caddy", "validate"],
        ]
        assert "--network=none" in commands[2]
        assert "--read-only" in commands[2]


def test_prepare_rejects_symlink_to_external_release_directory(runtime, tmp_path, monkeypatch):
    outside = tmp_path / "outside"
    outside.mkdir()
    archive = outside / "runtime-image.tar.gz"
    archive.write_bytes(b"keep")
    releases = runtime / ".runtime/releases"
    releases.mkdir()
    (releases / COMMIT).symlink_to(outside, target_is_directory=True)
    monkeypatch.setattr(
        deploy, "download", lambda *args: pytest.fail("Unexpected release download")
    )

    with pytest.raises(ValueError, match="symbolic link"):
        deploy.prepare(COMMIT, "b" * 64)

    assert archive.read_bytes() == b"keep"


@pytest.mark.parametrize("failure", [None, "drain", "up", "health", "edge", "rollback", "schema"])
def test_activation_rollback_preserves_database_and_private_files(runtime, monkeypatch, failure):
    release = runtime / ".runtime/candidate"
    release.mkdir()
    for name in ("compose.runtime.yaml", "compose.aws.json", "Caddyfile"):
        (release / name).write_text("new-" + name)
    calls = []
    monkeypatch.setattr(deploy, "run", lambda *args, **kwargs: None)
    failed = False

    def dc(*args, **kwargs):
        nonlocal failed
        calls.append(args)
        if args[0] == "up" and failure in {"up", "schema"} and not failed:
            failed = True
            raise RuntimeError("candidate failed")
        return SimpleNamespace(stdout="")

    monkeypatch.setattr(deploy, "dc", dc)
    monkeypatch.setattr(
        deploy, "maintenance", lambda enabled: calls.append(("maintenance", enabled))
    )
    monkeypatch.setattr(
        deploy,
        "drain",
        lambda: (_ for _ in ()).throw(RuntimeError("active task")) if failure == "drain" else None,
    )

    def wait(phase, compose):
        calls.append(("health", phase))
        if failure == "rollback" or (failure == "health" and phase == "activate"):
            raise RuntimeError(f"{phase} runtime failed")
        assert compose("ps", "--all", "--format", "json") == ""

    monkeypatch.setattr(deploy, "wait_until_healthy", wait)
    monkeypatch.setattr(deploy, "ready", lambda: calls.append(("readiness",)))

    def public_readiness():
        calls.append(("edge",))
        if failure == "edge" and calls.count(("edge",)) == 1:
            raise RuntimeError("public HTTPS failed for candidate")

    monkeypatch.setattr(deploy, "ready_at_edge", public_readiness)
    revisions = iter(["0007", "0008" if failure == "schema" else "0007"])
    monkeypatch.setattr(deploy, "revision", lambda: next(revisions))
    if failure:
        with pytest.raises(RuntimeError) as error:
            deploy.activate(release)
        assert (
            (runtime / "compose.aws.json")
            .read_text()
            .startswith("new-" if failure == "schema" else "old-")
        )
        if failure == "schema":
            assert calls[-1][0] == "stop"
        else:
            assert ("maintenance", False) in calls
            assert ("health", "rollback") in calls
            if failure == "rollback":
                assert "rollback runtime failed" in str(error.value)
                assert "activate runtime failed" in str(error.value.__context__)
                assert ("readiness",) not in calls
            else:
                assert calls[-2:] == [("readiness",), ("edge",)]
                if failure == "edge":
                    assert calls.count(("edge",)) == 2
                    assert "public HTTPS failed for candidate" in str(error.value)
    else:
        deploy.activate(release)
        assert (runtime / "compose.aws.json").read_text().startswith("new-")
        assert ("health", "activate") in calls
        assert calls[-2:] == [("readiness",), ("edge",)]
    assert (runtime / ".runtime/runtime.env").read_text() == "WEB_ORIGINS=https://getcareer.app\n"
    assert all("restore" not in args and "--volumes" not in args for args in calls)
    assert all("--wait" not in args for args in calls)


@pytest.mark.parametrize("low_space", [None, "before", "after"])
def test_backup_and_activation_sequence_under_shared_lock(runtime, monkeypatch, low_space):
    calls = []
    reserve = deploy.RELEASE_DISK_RESERVE
    free = reserve - 1 if low_space == "before" else reserve

    def cleanup_backups():
        nonlocal free
        free = reserve
        calls.append("clean backups")

    def prepare(*args):
        nonlocal free
        if low_space == "after":
            free = reserve - 1
        calls.append("prepare")
        return runtime

    monkeypatch.setattr(deploy.shutil, "disk_usage", lambda path: SimpleNamespace(free=free))
    monkeypatch.setattr(deploy, "acquire_deploy_lock", lambda lock: calls.append("lock"))
    monkeypatch.setattr(deploy, "cleanup_release_archives", lambda: calls.append("archives"))
    monkeypatch.setattr(
        deploy, "cleanup_release_images", lambda commit: calls.append(("images", commit))
    )
    monkeypatch.setattr(deploy, "cleanup_release_backups", cleanup_backups)
    monkeypatch.setattr(deploy, "prepare", prepare)
    monkeypatch.setattr(deploy, "dc", lambda *args: calls.append("validate"))
    monkeypatch.setattr(
        deploy,
        "run",
        lambda command, **kwargs: calls.append(("backup", kwargs["env"]["QA_BACKUP_LOCK_HELD"])),
    )
    monkeypatch.setattr(deploy, "activate", lambda directory: calls.append("activate"))
    deploy.deploy(COMMIT, "b" * 64)
    cleanup = [("images", COMMIT), "clean backups"]
    assert calls == [
        "lock",
        "archives",
        *(cleanup if low_space == "before" else []),
        "prepare",
        *(cleanup if low_space == "after" else []),
        "validate",
        ("backup", "1"),
        "activate",
    ]
    assert (runtime / ".runtime/deployed-commit").read_text().strip() == COMMIT
    monkeypatch.setattr("sys.argv", ["deploy", COMMIT, "b" * 64])
    deploy.main()


@pytest.mark.parametrize(
    "defect", [None, "mount", "driver", "name", "options", "root", "dots", "error"]
)
def test_release_backup_cleanup_requires_only_the_compose_backup_volume(
    runtime, monkeypatch, capsys, defect
):
    docker_root = runtime / "docker"
    name = "job-searcher-aws_backups"
    mount = docker_root / "volumes" / name / "_data"
    volume = {"Name": name, "Driver": "local", "Mountpoint": str(mount), "Options": None}
    if defect == "mount":
        volume["Mountpoint"] = str(runtime)
    if defect == "driver":
        volume["Driver"] = "external"
    if defect == "name":
        volume["Name"] = "database"
    if defect == "options":
        volume["Options"] = {"o": "bind"}
    if defect == "root":
        docker_root = docker_root.relative_to(runtime)
    if defect == "dots":
        docker_root = docker_root / ".."

    def docker(*args):
        if args[0] == "info":
            if defect == "error":
                raise subprocess.CalledProcessError(1, "docker info")
            return str(docker_root)
        assert args == ("volume", "inspect", name)
        return json.dumps([volume])

    def reclaim(backup_root, exports, receipts, *, now):
        assert defect is None
        assert (backup_root, exports, receipts, now) == (
            mount,
            runtime / ".runtime/exports",
            deploy.RECEIPTS,
            700,
        )
        return ["daily-20261212T141203Z"]

    monkeypatch.setattr(deploy.time, "time", lambda: 700)
    monkeypatch.setattr(deploy, "docker_output", docker)
    monkeypatch.setattr(deploy, "reclaim_local_backups", reclaim)
    deploy.cleanup_release_backups()
    report = json.loads(capsys.readouterr().out)
    assert report["event"] == "release_backup_cleanup"
    if defect is None:
        assert report["status"] == "checked"
        assert report["backups_removed"] == ["daily-20261212T141203Z"]
    else:
        expected = "CalledProcessError" if defect == "error" else "ValueError"
        assert report["status"] == expected
        assert report["backups_removed"] == []


def test_cleanup_removes_only_local_runtime_image_archives(runtime, capsys, monkeypatch):
    state = runtime / ".runtime"
    releases = state / "releases"
    release = releases / COMMIT
    release.mkdir(parents=True)
    (release / "runtime-image.tar.gz").write_bytes(b"image")
    (release / "release.json").write_text("manifest")
    (releases / ("0" * 40)).touch()
    other_archives = [
        releases / "manual" / "runtime-image.tar.gz",
        state / "previous-release" / "runtime-image.tar.gz",
        state / "exports" / "runtime-image.tar.gz",
    ]
    for archive in other_archives:
        archive.parent.mkdir()
        archive.write_bytes(b"keep")
    (releases / ("b" * 40)).symlink_to(other_archives[0].parent, target_is_directory=True)
    linked_archive = releases / ("c" * 40) / "runtime-image.tar.gz"
    linked_archive.parent.mkdir()
    linked_archive.symlink_to(other_archives[1])
    free_values = iter([0, 5, 5, 5])
    monkeypatch.setattr(
        deploy.shutil, "disk_usage", lambda path: SimpleNamespace(free=next(free_values))
    )

    deploy.cleanup_release_archives()
    deploy.cleanup_release_archives()

    assert not (release / "runtime-image.tar.gz").exists()
    assert (release / "release.json").read_text() == "manifest"
    assert all(archive.read_bytes() == b"keep" for archive in other_archives)
    assert linked_archive.is_symlink()
    events = [json.loads(line) for line in capsys.readouterr().out.splitlines()]
    assert [event["archives_removed"] for event in events] == [1, 0]
    assert all(event["event"] == "release_archive_cleanup" for event in events)
    assert [(event["free_bytes_before"], event["free_bytes_after"]) for event in events] == [
        (0, 5),
        (5, 5),
    ]


def test_cleanup_reports_empty_release_cache(runtime, capsys):
    deploy.cleanup_release_archives()
    assert json.loads(capsys.readouterr().out)["archives_removed"] == 0


@pytest.mark.parametrize("linked_directory", [".runtime", ".runtime/releases"])
def test_cleanup_refuses_symlinked_cache_root(runtime, tmp_path, linked_directory):
    outside = tmp_path / "outside"
    outside.mkdir()
    directory = runtime / linked_directory
    if directory.exists():
        directory.rename(tmp_path / "original")
    directory.symlink_to(outside, target_is_directory=True)

    with pytest.raises(ValueError, match="symbolic links"):
        deploy.cleanup_release_archives()


def test_cleanup_failure_stops_delivery_before_preparation(runtime, monkeypatch):
    def cleanup():
        raise PermissionError("Release cache is not writable")

    monkeypatch.setattr(deploy, "cleanup_release_archives", cleanup)
    monkeypatch.setattr(deploy, "prepare", lambda *args: pytest.fail("Unexpected release download"))
    with pytest.raises(PermissionError, match="Release cache is not writable"):
        deploy.deploy(COMMIT, "b" * 64)


@pytest.mark.parametrize("free", [1_036_460_032, 2_599_591_936, 5_999_999_999])
def test_insufficient_disk_space_stops_delivery_before_preparation(runtime, monkeypatch, free):
    previous_commit = "c" * 40
    deployed = runtime / ".runtime/deployed-commit"
    deployed.write_text(previous_commit + "\n")
    monkeypatch.setattr(deploy.shutil, "disk_usage", lambda path: SimpleNamespace(free=free))
    monkeypatch.setattr(deploy, "reclaim_release_images", lambda *args: [])
    monkeypatch.setattr(deploy, "cleanup_release_backups", lambda: None)
    monkeypatch.setattr(deploy, "prepare", lambda *args: pytest.fail("Unexpected preparation"))
    monkeypatch.setattr(deploy, "run", lambda *args, **kwargs: pytest.fail("Unexpected backup"))

    with pytest.raises(
        RuntimeError, match=f"{free} bytes free, {deploy.RELEASE_DISK_RESERVE} required"
    ):
        deploy.deploy(COMMIT, "b" * 64)

    assert deployed.read_text().strip() == previous_commit
    assert not (runtime / ".runtime/releases" / COMMIT).exists()


@pytest.mark.parametrize("commit, checksum", [("invalid", "b" * 64), (COMMIT, "invalid")])
def test_invalid_deploy_does_not_clean_release_cache(runtime, monkeypatch, commit, checksum):
    monkeypatch.setattr(
        deploy, "cleanup_release_archives", lambda: pytest.fail("Unexpected cleanup")
    )
    with pytest.raises(ValueError, match="Invalid release identifier"):
        deploy.deploy(commit, checksum)


def test_command_arguments(runtime, monkeypatch):
    calls = []
    monkeypatch.setattr(
        deploy.subprocess,
        "run",
        lambda command, **kwargs: (
            calls.append((command, kwargs)) or SimpleNamespace(stdout="0007\n")
        ),
    )
    assert deploy.revision() == "0007"
    deploy.download(COMMIT, "release.json", runtime)
    deploy.maintenance(True)
    deploy.maintenance(False)
    deploy.drain()
    assert all(kwargs["check"] is True for _, kwargs in calls)
    assert any("s3://" in str(command) for command, _ in calls)


def compose_rows():
    return [
        {"Service": "migrate", "State": "exited", "Health": "", "ExitCode": 0},
        *[
            {"Service": service, "State": "running", "Health": "healthy", "ExitCode": 0}
            for service in ["postgres", *deploy.SERVICES]
        ],
    ]


def test_scheduled_cleanup_does_not_interfere_with_a_backup(runtime, capsys):
    with deploy.LOCK.open("w") as backup:
        deploy.fcntl.flock(backup, deploy.fcntl.LOCK_EX | deploy.fcntl.LOCK_NB)
        deploy.scheduled_cleanup()
    assert json.loads(capsys.readouterr().out) == {"event": "scheduled_cleanup_busy"}


@pytest.mark.parametrize("defect", ["missing", "bad_sha", "unhealthy", "missing_checksum"])
def test_scheduled_cleanup_requires_an_active_release(runtime, monkeypatch, defect):
    state = runtime / ".runtime"
    cache = state / "releases" / COMMIT / "runtime-image.tar.gz"
    cache.parent.mkdir(parents=True)
    cache.write_bytes(b"keep")
    if defect != "missing":
        (state / "deployed-commit").write_text("bad" if defect == "bad_sha" else COMMIT)
    monkeypatch.setattr(deploy, "dc", lambda *args, **opts: SimpleNamespace(stdout="[]"))
    monkeypatch.setattr(
        "sys.argv", ["deploy.py", COMMIT if defect == "missing_checksum" else "cleanup"]
    )
    expected = {
        "missing": FileNotFoundError,
        "bad_sha": ValueError,
        "unhealthy": RuntimeError,
        "missing_checksum": SystemExit,
    }
    with pytest.raises(expected[defect]):
        deploy.main()
    assert cache.read_bytes() == b"keep"


@pytest.mark.parametrize("defect", [None, "images", "backups", "reserve"])
def test_scheduled_cleanup_checks_both_areas_under_lock(runtime, monkeypatch, capsys, defect):
    state = runtime / ".runtime"
    (state / "deployed-commit").write_text(COMMIT + "\n")
    cache = state / "releases" / COMMIT / "runtime-image.tar.gz"
    cache.parent.mkdir(parents=True)
    cache.write_bytes(b"temporary")
    calls = []
    free = 5_999_999_999 if defect == "reserve" else 12_000_000_000

    def check_lock():
        with deploy.LOCK.open("a") as other, pytest.raises(BlockingIOError):
            deploy.fcntl.flock(other, deploy.fcntl.LOCK_EX | deploy.fcntl.LOCK_NB)

    def compose(*args, **opts):
        assert args == ("ps", "--all", "--format", "json")
        check_lock()
        return SimpleNamespace(stdout=json.dumps(compose_rows()))

    def images(sha, deadline):
        assert sha == COMMIT
        assert not cache.exists()
        check_lock()
        calls.append("images")
        if defect == "images":
            raise ValueError("Invalid image state")
        return []

    def backups():
        check_lock()
        calls.append("backups")
        return defect != "backups"

    monkeypatch.setattr(deploy, "dc", compose)
    monkeypatch.setattr(deploy.shutil, "disk_usage", lambda path: SimpleNamespace(free=free))
    monkeypatch.setattr(deploy, "reclaim_release_images", images)
    monkeypatch.setattr(deploy, "cleanup_release_backups", backups)
    monkeypatch.setattr("sys.argv", ["deploy.py", "cleanup"])
    if defect:
        message = "below" if defect == "reserve" else "could not check"
        with pytest.raises(RuntimeError, match=message):
            deploy.main()
    else:
        deploy.main()
    assert calls == ["images", "backups"]
    assert json.loads(capsys.readouterr().out.splitlines()[-1]) == {
        "event": "scheduled_cleanup_finished",
        "free_bytes": free,
        "minimum_free_bytes": 6_000_000_000,
        "reserve_reached": defect != "reserve",
    }
    with deploy.LOCK.open("a") as other:
        deploy.fcntl.flock(other, deploy.fcntl.LOCK_EX | deploy.fcntl.LOCK_NB)


def test_runtime_health_waits_for_late_container_and_reports_only_changes(monkeypatch, capsys):
    healthy = compose_rows()
    starting = [*healthy[:-1], {**healthy[-1], "Health": "starting"}]
    snapshots = iter(
        [json.dumps(starting), json.dumps(starting), "\n".join(map(json.dumps, healthy))]
    )
    sleeps = []
    monkeypatch.setattr(deploy.time, "sleep", sleeps.append)

    def compose(*arguments):
        assert arguments == ("ps", "--all", "--format", "json")
        return next(snapshots)

    deploy.wait_until_healthy("activate", compose)
    assert sleeps == [3, 3]
    records = [json.loads(line) for line in capsys.readouterr().out.splitlines()]
    assert [item["phase"] for item in records] == ["activate", "activate"]
    assert [item["runtime_health"]["document-worker"]["health"] for item in records] == [
        "starting",
        "healthy",
    ]


@pytest.mark.parametrize(
    "defect", ["no_output", "migrating", "migration_failed", "stopped", "missing"]
)
def test_runtime_timeout_keeps_unready_release_failed(defect, capsys):
    rows = compose_rows()
    if defect == "migrating":
        rows[0]["State"] = "running"
    elif defect == "migration_failed":
        rows[0]["ExitCode"] = 1
    elif defect == "stopped":
        rows[-1]["State"] = "exited"
    elif defect == "missing":
        rows.pop()
    output = "" if defect == "no_output" else json.dumps(rows)
    with pytest.raises(RuntimeError, match=r"healthy \(rollback, 0s\)"):
        deploy.wait_until_healthy("rollback", lambda *args: output, timeout=0)
    states = json.loads(capsys.readouterr().out)["runtime_health"]
    assert states["document-worker"]["state"] == (
        {"missing": "missing", "no_output": "missing", "stopped": "exited"}.get(defect, "running")
    )


def test_start_runtime_does_not_probe_readiness_after_compose_failure(monkeypatch):
    failure = subprocess.CalledProcessError(1, ["docker", "compose", "up"])

    def dc(*arguments):
        assert arguments == ("up", "-d", "--no-build", "--wait-timeout", "180")
        raise failure

    monkeypatch.setattr(deploy, "dc", dc)
    with pytest.raises(subprocess.CalledProcessError) as error:
        deploy.start_runtime("activate")
    assert error.value is failure


@pytest.mark.parametrize("release_lock", [False, True])
def test_shared_deploy_lock_waits_without_releasing_the_backup_lock(
    runtime, monkeypatch, capsys, release_lock
):
    elapsed = 0
    with deploy.LOCK.open("w") as backup, deploy.LOCK.open("w") as deployment:
        deploy.fcntl.flock(backup, deploy.fcntl.LOCK_EX | deploy.fcntl.LOCK_NB)

        def sleep(seconds):
            nonlocal elapsed
            with pytest.raises(BlockingIOError):
                deploy.fcntl.flock(deployment, deploy.fcntl.LOCK_EX | deploy.fcntl.LOCK_NB)
            elapsed += seconds
            if release_lock:
                deploy.fcntl.flock(backup, deploy.fcntl.LOCK_UN)

        monkeypatch.setattr(deploy.time, "monotonic", lambda: elapsed)
        monkeypatch.setattr(deploy.time, "sleep", sleep)
        if release_lock:
            deploy.acquire_deploy_lock(deployment, timeout=5)
            with pytest.raises(BlockingIOError):
                deploy.fcntl.flock(backup, deploy.fcntl.LOCK_EX | deploy.fcntl.LOCK_NB)
        else:
            with pytest.raises(RuntimeError, match="lock is still busy after 5s"):
                deploy.acquire_deploy_lock(deployment, timeout=5)
    events = [json.loads(line)["event"] for line in capsys.readouterr().out.splitlines()]
    assert events == ["waiting_for_backup_deploy_lock"] + (
        ["backup_deploy_lock_acquired"] if release_lock else []
    )
    assert elapsed == (3 if release_lock else 5)


@pytest.mark.parametrize("healthy", [True, False])
def test_internal_readiness_uses_the_runtime_health_command(monkeypatch, healthy):
    calls = []

    def dc(*arguments, **options):
        calls.append((arguments, options))
        if not healthy:
            raise subprocess.CalledProcessError(1, arguments)

    monkeypatch.setattr(deploy, "dc", dc)
    if healthy:
        deploy.ready()
    else:
        with pytest.raises(subprocess.CalledProcessError):
            deploy.ready()
    assert calls == [
        (("exec", "-T", "api", "python", "-m", "qa_job_bot.operations", "api"), {"timeout": 20})
    ]


@pytest.mark.parametrize("statuses", [[200], [None, 502, 200], [502, 503, 525]])
def test_edge_readiness_retries_origin_failures(monkeypatch, statuses):
    requests, closed, delays = [], [], []
    pending = iter(statuses)

    def connect(host, *, timeout):
        assert (host, timeout) == ("getcareer.app", 5)
        status = next(pending)

        def receive():
            if status is None:
                raise OSError("edge unavailable")
            return SimpleNamespace(status=status)

        return SimpleNamespace(
            request=lambda *args: requests.append(args),
            getresponse=receive,
            close=lambda: closed.append(status),
        )

    monkeypatch.setattr(deploy.http.client, "HTTPSConnection", connect)
    monkeypatch.setattr(deploy.time, "sleep", delays.append)
    if statuses[-1] == 200:
        deploy.ready_at_edge()
    else:
        with pytest.raises(RuntimeError, match="Public HTTPS readiness failed"):
            deploy.ready_at_edge()
    assert requests == [("GET", "/api/session")] * len(statuses)
    assert closed == statuses
    assert delays == [2] * (len(statuses) - 1)


def test_configuration_replacement_limits_read_access(runtime, monkeypatch):
    source = runtime / "candidate"
    source.write_text("verified configuration")
    calls = []
    monkeypatch.setattr(deploy, "run", lambda command: calls.append(command))
    deploy.replace(source, deploy.CADDY)
    assert deploy.CADDY.read_text() == "verified configuration"
    assert deploy.CADDY.stat().st_mode & 0o777 == 0o640
    assert calls == [["chown", "root:caddy", str(deploy.CADDY.with_suffix(".deploying"))]]
    destination = runtime / "compose.aws.json"
    deploy.replace(source, destination)
    assert destination.stat().st_mode & 0o777 == 0o600
