import argparse
import fcntl
import hashlib
import http.client
import json
import os
import re
import shutil
import subprocess
import time
from contextlib import closing
from pathlib import Path

if __package__:
    from .backup_cleanup import RECEIPTS, reclaim_local_backups
    from .image_identity import fingerprint
else:
    from backup_cleanup import RECEIPTS, reclaim_local_backups
    from image_identity import fingerprint

ROOT = Path("/srv/qa-job-searcher")
BUCKET = "qa-job-searcher-577331852274-eu-north-1"
REGION = "eu-north-1"
LOCK = Path("/run/qa-job-searcher-backup.lock")
CADDY = Path("/etc/caddy/Caddyfile")
RUNTIME_IMAGE_PREFIX = "job-searcher-runtime:"
RELEASE_DISK_RESERVE = 6_000_000_000
IMAGE_ID_PATTERN = r"sha256:[0-9a-f]{64}"
SERVICES = ["api", "scheduler", "search-worker", "chat-worker", "document-worker"]
FILES = {"runtime-image.tar.gz", "compose.runtime.yaml", "compose.aws.json", "Caddyfile"}


def run(command, **kwargs):
    return subprocess.run(command, check=True, text=True, **kwargs)


def dc(*arguments, capture_output=False, compose_dir=None, **kwargs):
    directory = compose_dir or ROOT
    return run(
        [
            "docker",
            "compose",
            "-p",
            "job-searcher-aws",
            "--project-directory",
            str(ROOT),
            "--env-file",
            str(ROOT / ".runtime/runtime.env"),
            "-f",
            str(directory / "compose.runtime.yaml"),
            "-f",
            str(directory / "compose.aws.json"),
            *arguments,
        ],
        capture_output=capture_output,
        **kwargs,
    )


def file_hash(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def validate_identifier(value, length):
    if not re.fullmatch("[0-9a-f]{" + str(length) + "}", value):
        raise ValueError("Invalid release identifier")
    return value


def release_download_command(commit, name, destination):
    return [
        "aws",
        "s3",
        "cp",
        f"s3://{BUCKET}/artifacts/releases/{commit}/{name}",
        destination,
        "--region",
        REGION,
        "--only-show-errors",
    ]


def download(commit, name, directory):
    run(release_download_command(commit, name, str(directory / name)))


def prepare(commit, expected):
    validate_identifier(commit, 40)
    validate_identifier(expected, 64)
    directory = ROOT / ".runtime/releases" / commit
    if directory.is_symlink():
        raise ValueError("Release directory must not be a symbolic link")
    directory.mkdir(mode=0o700, parents=True, exist_ok=True)
    download(commit, "release.json", directory)
    if file_hash(directory / "release.json") != expected:
        raise ValueError("Release manifest checksum mismatch")
    manifest = json.loads((directory / "release.json").read_text())
    if manifest["version"] != 2 or manifest["commit"] != commit or set(manifest["files"]) != FILES:
        raise ValueError("Release manifest scope mismatch")
    if not re.fullmatch(IMAGE_ID_PATTERN, manifest["image_id"]):
        raise ValueError("Invalid image ID")
    validate_identifier(manifest["image_fingerprint"], 64)
    for name, expected_hash in manifest["files"].items():
        validate_identifier(expected_hash, 64)
        download(commit, name, directory)
        if file_hash(directory / name) != expected_hash:
            raise ValueError("Release file checksum mismatch: " + name)
    run(["docker", "load", "-i", str(directory / "runtime-image.tar.gz")])
    image = json.loads(
        run(
            ["docker", "image", "inspect", RUNTIME_IMAGE_PREFIX + commit], capture_output=True
        ).stdout
    )[0]
    if fingerprint(image) != manifest["image_fingerprint"] or image["Architecture"] != "arm64":
        raise ValueError("Loaded image identity or architecture mismatch")
    if image["Config"].get("Labels", {}).get("org.opencontainers.image.revision") != commit:
        raise ValueError("Image source revision mismatch")
    run(
        [
            "docker",
            "run",
            "--rm",
            "--network=none",
            "--read-only",
            "--entrypoint",
            "python",
            RUNTIME_IMAGE_PREFIX + commit,
            "--version",
        ],
        timeout=30,
    )
    run(["caddy", "validate", "--config", str(directory / "Caddyfile"), "--adapter", "caddyfile"])
    (directory / "runtime-image.tar.gz").unlink()
    return directory


def revision():
    return dc(
        "exec",
        "-T",
        "postgres",
        "psql",
        "-U",
        "job_searcher",
        "-d",
        "job_searcher",
        "-Atc",
        "SELECT version_num FROM public.alembic_version",
        capture_output=True,
    ).stdout.strip()


def maintenance(enabled):
    dc(
        "run",
        "--rm",
        "--no-deps",
        "-T",
        "maintenance",
        "python",
        "-m",
        "qa_job_bot.maintenance",
        "on" if enabled else "off",
    )


def drain():
    script = """import time
from sqlalchemy import func, select
from qa_job_bot import pg_schema as schema
from qa_job_bot.operations import ACTIVE
from qa_job_bot.pg_database import Database
database = Database.from_env()
deadline = time.monotonic() + 180
try:
    while True:
        with database.transaction() as connection:
            query = select(func.count()).select_from(schema.tasks).where(
                schema.tasks.c.status.in_(ACTIVE), schema.tasks.c.lease_until > time.time()
            )
            active = connection.execute(query).scalar_one()
        if not active:
            break
        if time.monotonic() >= deadline:
            raise SystemExit('Active tasks did not drain')
        time.sleep(3)
finally:
    database.close()
"""
    dc("exec", "-T", "api", "python", "-c", script)


def runtime_states(output):
    output = output.strip()
    rows = json.loads(output) if output.startswith("[") else map(json.loads, output.splitlines())
    states = {}
    by_service = {row["Service"]: row for row in rows}
    for service in ["postgres", "migrate", *SERVICES]:
        row = by_service.get(service, {})
        states[service] = {
            "state": row.get("State", "missing"),
            "health": row.get("Health"),
            "exit_code": row.get("ExitCode"),
        }
    return states


def wait_until_healthy(phase, compose, timeout=300):
    deadline = time.monotonic() + timeout
    previous = None
    while True:
        states = runtime_states(compose("ps", "--all", "--format", "json"))
        if states != previous:
            print(json.dumps({"phase": phase, "runtime_health": states}), flush=True)
            previous = states
        migration = states["migrate"]
        if (
            migration["state"] == "exited"
            and migration["exit_code"] == 0
            and all(
                states[service]["state"] == "running" and states[service]["health"] == "healthy"
                for service in ["postgres", *SERVICES]
            )
        ):
            return
        remaining = deadline - time.monotonic()
        if remaining <= 0:
            raise RuntimeError(f"Not all runtime services are healthy ({phase}, {timeout}s)")
        time.sleep(min(3, remaining))


def ready():
    dc("exec", "-T", "api", "python", "-m", "qa_job_bot.operations", "api", timeout=20)


def ready_at_edge():
    for attempt in range(3):
        try:
            with closing(http.client.HTTPSConnection("getcareer.app", timeout=5)) as connection:
                connection.request("GET", "/api/session")
                if connection.getresponse().status == 200:
                    return
        except (OSError, http.client.HTTPException) as error:
            print(
                json.dumps(
                    {"event": "public_https_readiness_error", "error_type": type(error).__name__}
                ),
                flush=True,
            )
        if attempt < 2:
            time.sleep(2)
    raise RuntimeError("Public HTTPS readiness failed")


def start_runtime(phase):
    print(json.dumps({"phase": phase, "event": "starting_runtime"}), flush=True)
    dc("up", "-d", "--no-build", "--wait-timeout", "180")
    wait_until_healthy(phase, lambda *args: dc(*args, capture_output=True, timeout=20).stdout)
    ready()
    run(["systemctl", "reload", "caddy"])
    ready_at_edge()


def replace(source, destination):
    temporary = destination.with_suffix(destination.suffix + ".deploying")
    descriptor = os.open(temporary, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(descriptor, "wb") as output, source.open("rb") as content:
        shutil.copyfileobj(content, output)
    os.chmod(temporary, 0o600)
    if destination == CADDY:
        run(["chown", "root:caddy", str(temporary)])
        os.chmod(temporary, 0o640)
    os.replace(temporary, destination)


def activate(directory):
    previous = ROOT / ".runtime/previous-release"
    previous.mkdir(mode=0o700, exist_ok=True)
    configuration = {
        "compose.runtime.yaml": ROOT / "compose.runtime.yaml",
        "compose.aws.json": ROOT / "compose.aws.json",
        "Caddyfile": CADDY,
    }
    for name, destination in configuration.items():
        shutil.copyfile(destination, previous / name)
    before = revision()
    switched = False
    maintenance(True)
    try:
        drain()
        dc("stop", *SERVICES)
        for name, destination in configuration.items():
            replace(directory / name, destination)
        switched = True
        dc("config", "--quiet")
        maintenance(False)
        start_runtime("activate")
    except Exception:
        maintenance(True)
        if switched and revision() != before:
            dc("stop", *SERVICES)
            raise RuntimeError(
                "Schema changed; maintenance retained. Restore requires operator review."
            ) from None
        for name, destination in configuration.items():
            replace(previous / name, destination)
        maintenance(False)
        start_runtime("rollback")
        raise


def acquire_deploy_lock(lock, timeout=180):
    deadline = time.monotonic() + timeout
    waiting = False
    while True:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                raise RuntimeError(f"Backup/deploy lock is still busy after {timeout}s") from None
            if not waiting:
                print(json.dumps({"event": "waiting_for_backup_deploy_lock"}), flush=True)
                waiting = True
            time.sleep(min(3, remaining))
        else:
            if waiting:
                print(json.dumps({"event": "backup_deploy_lock_acquired"}), flush=True)
            return


def cleanup_release_archives():
    releases = ROOT / ".runtime/releases"
    if releases.parent.is_symlink() or releases.is_symlink():
        raise ValueError("Release cache must not use symbolic links")
    disk_path = releases if releases.exists() else releases.parent
    free_before = shutil.disk_usage(disk_path).free
    removed = 0
    if disk_path == releases:
        for directory in releases.iterdir():
            if not re.fullmatch(r"[0-9a-f]{40}", directory.name):
                continue
            if directory.is_symlink() or not directory.is_dir():
                continue
            archive = directory / "runtime-image.tar.gz"
            if archive.is_symlink() or not archive.is_file():
                continue
            archive.unlink()
            removed += 1
    print(
        json.dumps(
            {
                "event": "release_archive_cleanup",
                "archives_removed": removed,
                "free_bytes_before": free_before,
                "free_bytes_after": shutil.disk_usage(disk_path).free,
            }
        ),
        flush=True,
    )


def docker_output(*arguments):
    return run(["docker", *arguments], capture_output=True, timeout=15).stdout


def docker_image_ids(output, expected_count):
    image_ids = output.split()
    if len(image_ids) != expected_count or any(
        not re.fullmatch(IMAGE_ID_PATTERN, image_id) for image_id in image_ids
    ):
        raise ValueError("Docker image IDs are incomplete or invalid")
    return set(image_ids)


def protected_release_images(commit):
    previous = ROOT / ".runtime/previous-release"
    directories = [ROOT]
    if previous.exists() or previous.is_symlink():
        directories.append(previous)
    references = set()
    for directory in directories:
        images = dc("config", "--images", compose_dir=directory, capture_output=True, timeout=15)
        configured = images.stdout.split()
        if not any(reference.startswith(RUNTIME_IMAGE_PREFIX) for reference in configured):
            raise ValueError("Runtime images are missing from Compose configuration")
        references.update(configured)
    image_ids = docker_image_ids(
        docker_output("image", "inspect", "--format", "{{.Id}}", *sorted(references)),
        len(references),
    )
    containers = docker_output("container", "ls", "--all", "--quiet").split()
    if containers:
        image_ids.update(
            docker_image_ids(
                docker_output("container", "inspect", "--format", "{{.Image}}", *containers),
                len(containers),
            )
        )
    return references | {RUNTIME_IMAGE_PREFIX + commit}, image_ids


def release_object_hash(commit, name, deadline):
    remaining = deadline - time.monotonic()
    if remaining <= 0:
        raise TimeoutError("Image cleanup time expired")
    command = [
        "timeout",
        "--kill-after=5s",
        f"{int(remaining) + 1}s",
        *release_download_command(commit, name, "-"),
    ]
    with subprocess.Popen(command, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL) as process:
        checksum = hashlib.file_digest(process.stdout, "sha256").hexdigest()
        if status := process.wait():
            raise subprocess.CalledProcessError(status, command)
        return checksum


def verified_image_archive(commit, image, deadline):
    path = ROOT / ".runtime/releases" / commit / "release.json"
    if path.parent.is_symlink() or path.is_symlink() or not path.is_file():
        return False
    content = path.read_bytes()
    manifest = json.loads(content)
    if (
        manifest["version"] != 2
        or manifest["commit"] != commit
        or image["Architecture"] != "arm64"
        or fingerprint(image) != manifest["image_fingerprint"]
    ):
        return False
    expected = validate_identifier(manifest["files"]["runtime-image.tar.gz"], 64)
    return (
        release_object_hash(commit, "release.json", deadline) == hashlib.sha256(content).hexdigest()
        and release_object_hash(commit, "runtime-image.tar.gz", deadline) == expected
    )


def reclaim_release_images(commit, deadline):
    references, protected_ids = protected_release_images(commit)
    candidates = {
        reference
        for reference in docker_output(
            "image",
            "ls",
            "--filter",
            f"reference={RUNTIME_IMAGE_PREFIX}*",
            "--format",
            "{{.Repository}}:{{.Tag}}",
        ).split()
        if re.fullmatch(re.escape(RUNTIME_IMAGE_PREFIX) + "[0-9a-f]{40}", reference)
    } - references
    if not candidates:
        return []
    images = json.loads(docker_output("image", "inspect", *sorted(candidates)))
    digest_prefix = RUNTIME_IMAGE_PREFIX.removesuffix(":") + "@"
    removed = []
    for image in sorted(images, key=lambda item: item["Created"]):
        if time.monotonic() >= deadline:
            break
        tags = image["RepoTags"] or []
        if (
            len(tags) != 1
            or tags[0] not in candidates
            or any(
                not digest.startswith(digest_prefix) for digest in image.get("RepoDigests") or []
            )
        ):
            continue
        reference = tags[0]
        image_id = image["Id"]
        revision = reference.removeprefix(RUNTIME_IMAGE_PREFIX)
        labels = image["Config"].get("Labels") or {}
        if (
            image_id in protected_ids
            or not re.fullmatch(IMAGE_ID_PATTERN, image_id)
            or labels.get("org.opencontainers.image.revision") != revision
        ):
            continue
        try:
            if not verified_image_archive(revision, image, deadline):
                print(
                    json.dumps(
                        {
                            "event": "release_image_skipped",
                            "image": reference,
                            "reason": "unverified_archive",
                        }
                    ),
                    flush=True,
                )
                continue
            current_id = docker_output("image", "inspect", "--format", "{{.Id}}", reference).strip()
            if current_id != image_id:
                raise ValueError("Docker tag changed while checking the archive")
            docker_output("image", "rm", "--no-prune", reference)
        except (OSError, ValueError, KeyError, TypeError, subprocess.SubprocessError) as error:
            print(
                json.dumps(
                    {
                        "event": "release_image_skipped",
                        "image": reference,
                        "reason": type(error).__name__,
                    }
                ),
                flush=True,
            )
            continue
        removed.append(reference)
    return removed


def cleanup_release_images(commit, *, scheduled=False):
    free_before = shutil.disk_usage(ROOT).free
    removed = []
    status = "sufficient_space"
    if scheduled or free_before < RELEASE_DISK_RESERVE:
        try:
            removed = reclaim_release_images(commit, time.monotonic() + 120)
            status = "checked"
        except (OSError, ValueError, KeyError, TypeError, subprocess.SubprocessError) as error:
            status = type(error).__name__
    free_after = shutil.disk_usage(ROOT).free
    reserve_reached = free_after >= RELEASE_DISK_RESERVE
    print(
        json.dumps(
            {
                "event": "release_image_cleanup",
                "status": status,
                "images_removed": removed,
                "minimum_free_bytes": RELEASE_DISK_RESERVE,
                "free_bytes_before": free_before,
                "free_bytes_after": free_after,
                "reserve_reached": reserve_reached,
            }
        ),
        flush=True,
    )

    return status in {"checked", "sufficient_space"}


def cleanup_release_backups():
    free_before = shutil.disk_usage(ROOT).free
    removed = []
    status = "checked"
    try:
        docker_root = Path(docker_output("info", "--format", "{{.DockerRootDir}}").strip())
        volume_name = "job-searcher-aws_backups"
        (volume,) = json.loads(docker_output("volume", "inspect", volume_name))
        mount = docker_root / "volumes" / volume_name / "_data"
        if (
            not docker_root.is_absolute()
            or ".." in docker_root.parts
            or volume["Name"] != volume_name
            or volume["Driver"] != "local"
            or volume["Mountpoint"] != str(mount)
            or volume.get("Options")
        ):
            raise ValueError("Unexpected Docker backup volume")
        removed = reclaim_local_backups(mount, ROOT / ".runtime/exports", RECEIPTS, now=time.time())
    except (OSError, ValueError, KeyError, TypeError, subprocess.SubprocessError) as error:
        status = type(error).__name__
    print(
        json.dumps(
            {
                "event": "release_backup_cleanup",
                "status": status,
                "backups_removed": removed,
                "free_bytes_before": free_before,
                "free_bytes_after": shutil.disk_usage(ROOT).free,
            }
        ),
        flush=True,
    )

    return status == "checked"


def scheduled_cleanup():
    with LOCK.open("a") as lock:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            print(json.dumps({"event": "scheduled_cleanup_busy"}), flush=True)
            return
        commit = (ROOT / ".runtime/deployed-commit").read_text().strip()
        validate_identifier(commit, 40)
        wait_until_healthy(
            "cleanup", lambda *args: dc(*args, capture_output=True, timeout=20).stdout, timeout=0
        )
        cleanup_release_archives()
        images_ok = cleanup_release_images(commit, scheduled=True)
        backups_ok = cleanup_release_backups()
        free = shutil.disk_usage(ROOT).free
        print(
            json.dumps(
                {
                    "event": "scheduled_cleanup_finished",
                    "free_bytes": free,
                    "minimum_free_bytes": RELEASE_DISK_RESERVE,
                    "reserve_reached": free >= RELEASE_DISK_RESERVE,
                }
            ),
            flush=True,
        )
        if not images_ok or not backups_ok:
            raise RuntimeError("Scheduled cleanup could not check all storage areas")
        if free < RELEASE_DISK_RESERVE:
            raise RuntimeError("Disk space is still below the deployment reserve")


def ensure_release_disk_space(commit):
    free = shutil.disk_usage(ROOT).free
    if free >= RELEASE_DISK_RESERVE:
        return
    print(
        json.dumps(
            {"event": "release_waiting_for_disk_space", "free_bytes": free},
        ),
        flush=True,
    )
    cleanup_release_images(commit)
    cleanup_release_backups()
    free = shutil.disk_usage(ROOT).free
    if free < RELEASE_DISK_RESERVE:
        raise RuntimeError(
            f"Insufficient deployment disk space after cleanup: "
            f"{free} bytes free, {RELEASE_DISK_RESERVE} required"
        )


def deploy(commit, expected):
    validate_identifier(commit, 40)
    validate_identifier(expected, 64)
    with LOCK.open("w") as lock:
        acquire_deploy_lock(lock)
        cleanup_release_archives()
        ensure_release_disk_space(commit)
        directory = prepare(commit, expected)
        ensure_release_disk_space(commit)
        dc("config", "--quiet")
        run(
            ["/usr/local/sbin/qa-job-searcher-backup"],
            env={**os.environ, "QA_BACKUP_LOCK_HELD": "1"},
        )
        activate(directory)
        (ROOT / ".runtime/deployed-commit").write_text(commit + "\n")
        print(json.dumps({"deployed_commit": commit, "healthy": True}))


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("commit")
    parser.add_argument("manifest_sha256", nargs="?")
    arguments = parser.parse_args()
    if arguments.manifest_sha256 is None:
        if arguments.commit != "cleanup":
            parser.error("Expected cleanup or a commit with its manifest checksum")
        scheduled_cleanup()
        return
    deploy(arguments.commit, arguments.manifest_sha256)


if __name__ == "__main__":
    main()
