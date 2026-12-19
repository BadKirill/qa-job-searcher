import hashlib
import io
import json
import subprocess
from contextlib import nullcontext
from types import SimpleNamespace

import pytest

from ci import deploy

INCOMING = "a" * 40
ACTIVE = "b" * 40
PREVIOUS = "c" * 40
OLD = "d" * 40
NEWER = "e" * 40
POSTGRES = "postgres:16"


def tag(revision):
    return f"job-searcher-runtime:{revision}"


def image_id(digit):
    return "sha256:" + digit * 64


def image(revision, identity, when=1):
    return {
        "Id": image_id(identity),
        "Created": f"2026-12-{when:02}T00:00:00Z",
        "RepoTags": [tag(revision)],
        "RepoDigests": [],
        "Architecture": "arm64",
        "Os": "linux",
        "RootFS": {"Layers": [image_id("f")]},
        "Config": {"Labels": {"org.opencontainers.image.revision": revision}},
    }


@pytest.mark.parametrize("rollout_has_history", [False, True])
def test_protected_images_use_effective_compose_and_stopped_containers(
    tmp_path, monkeypatch, rollout_has_history
):
    monkeypatch.setattr(deploy, "ROOT", tmp_path)
    previous = tmp_path / ".runtime/previous-release"
    if rollout_has_history:
        previous.mkdir(parents=True)
    configured = {tmp_path: {tag(ACTIVE), POSTGRES}}
    identities = {tag(ACTIVE): image_id("1"), POSTGRES: image_id("2")}
    if rollout_has_history:
        configured[previous] = {tag(PREVIOUS), POSTGRES}
        identities[tag(PREVIOUS)] = image_id("3")

    def compose(*args, compose_dir, capture_output, timeout):
        assert args == ("config", "--images")
        assert capture_output and timeout == 15
        return SimpleNamespace(stdout="\n".join(sorted(configured.pop(compose_dir))))

    def docker(*args):
        if args[:3] == ("image", "inspect", "--format"):
            assert args[3] == "{{.Id}}"
            assert set(args[4:]) == identities.keys()
            return "\n".join(identities[reference] for reference in args[4:])
        if args == ("container", "ls", "--all", "--quiet"):
            return "running\nstopped\n" if rollout_has_history else ""
        assert rollout_has_history
        assert args == ("container", "inspect", "--format", "{{.Image}}", "running", "stopped")
        return f"{image_id('4')}\n{image_id('5')}"

    monkeypatch.setattr(deploy, "dc", compose)
    monkeypatch.setattr(deploy, "docker_output", docker)

    references, protected_ids = deploy.protected_release_images(INCOMING)

    assert not configured
    assert references == set(identities) | {tag(INCOMING)}
    expected_ids = set(identities.values())
    if rollout_has_history:
        expected_ids.update({image_id("4"), image_id("5")})
    assert protected_ids == expected_ids


@pytest.mark.parametrize(
    "failure", ["compose references", "compose IDs", "container IDs", "invalid container ID"]
)
def test_incomplete_protection_state_blocks_cleanup(tmp_path, monkeypatch, failure):
    monkeypatch.setattr(deploy, "ROOT", tmp_path)
    compose_output = POSTGRES if failure == "compose references" else tag(ACTIVE)
    monkeypatch.setattr(
        deploy, "dc", lambda *args, **kwargs: SimpleNamespace(stdout=compose_output)
    )

    def docker(*args):
        if args[:3] == ("image", "inspect", "--format"):
            return "" if failure == "compose IDs" else image_id("1")
        if args == ("container", "ls", "--all", "--quiet"):
            return "running\nstopped"
        return image_id("2") if failure == "container IDs" else f"{image_id('2')}\nmalformed"

    monkeypatch.setattr(deploy, "docker_output", docker)
    with pytest.raises(ValueError):
        deploy.protected_release_images(INCOMING)


@pytest.mark.parametrize(
    "defect", [None, "manifest version", "revision", "architecture", "fingerprint", "S3", "archive"]
)
def test_image_archive_requires_the_same_manifest_and_archive_checksum(
    tmp_path, monkeypatch, defect
):
    monkeypatch.setattr(deploy, "ROOT", tmp_path)
    local_image = image(OLD, "1")
    archive_checksum = "3" * 64
    manifest = {
        "version": 2,
        "commit": OLD,
        "image_fingerprint": deploy.fingerprint(local_image),
        "files": {"runtime-image.tar.gz": archive_checksum},
    }
    if defect == "manifest version":
        manifest["version"] = 1
    if defect == "revision":
        manifest["commit"] = NEWER
    if defect == "architecture":
        local_image["Architecture"] = "amd64"
    if defect == "fingerprint":
        manifest["image_fingerprint"] = "5" * 64
    content = json.dumps(manifest).encode()
    path = tmp_path / ".runtime/releases" / OLD / "release.json"
    path.parent.mkdir(parents=True)
    path.write_bytes(content)
    checks = []

    def s3_hash(revision, name, deadline):
        assert revision == OLD and deadline == 40
        checks.append(name)
        if name == "release.json":
            return "4" * 64 if defect == "S3" else hashlib.sha256(content).hexdigest()
        return "4" * 64 if defect == "archive" else archive_checksum

    monkeypatch.setattr(deploy, "release_object_hash", s3_hash)
    assert deploy.verified_image_archive(OLD, local_image, 40) is (defect is None)
    if defect in {None, "archive"}:
        assert checks == ["release.json", "runtime-image.tar.gz"]
    elif defect == "S3":
        assert checks == ["release.json"]
    else:
        assert not checks


@pytest.mark.parametrize("location", ["missing", "release link", "manifest link"])
def test_local_archive_manifest_must_stay_inside_the_release_directory(
    tmp_path, monkeypatch, location
):
    monkeypatch.setattr(deploy, "ROOT", tmp_path)
    path = tmp_path / ".runtime/releases" / OLD / "release.json"
    outside = tmp_path / "outside"
    outside.mkdir()
    (outside / "release.json").write_text("{}")
    if location == "release link":
        path.parent.parent.mkdir(parents=True)
        path.parent.symlink_to(outside, target_is_directory=True)
    else:
        path.parent.mkdir(parents=True)
        if location == "manifest link":
            path.symlink_to(outside / "release.json")

    def unexpected_s3_request(*args):
        pytest.fail("No S3 object should be read for an untrusted local manifest")

    monkeypatch.setattr(deploy, "release_object_hash", unexpected_s3_request)
    assert not deploy.verified_image_archive(OLD, image(OLD, "1"), 40)


@pytest.mark.parametrize("returncode", [0, 1, 124])
def test_release_hash_stream_requires_success_even_when_it_receives_data(monkeypatch, returncode):
    monkeypatch.setattr(deploy.time, "monotonic", lambda: 10)
    payload = b"archive data"
    calls = []

    def popen(command, *, stdout, stderr):
        calls.append(command)
        assert stdout == subprocess.PIPE and stderr == subprocess.DEVNULL
        return nullcontext(SimpleNamespace(stdout=io.BytesIO(payload), wait=lambda: returncode))

    monkeypatch.setattr(deploy.subprocess, "Popen", popen)
    if returncode:
        with pytest.raises(subprocess.CalledProcessError) as error:
            deploy.release_object_hash(OLD, "runtime-image.tar.gz", 20)
        assert error.value.returncode == returncode
    else:
        assert (
            deploy.release_object_hash(OLD, "runtime-image.tar.gz", 20)
            == hashlib.sha256(payload).hexdigest()
        )
    assert len(calls) == 1
    assert calls[0][:2] == ["timeout", "--kill-after=5s"]
    assert calls[0][3:6] == ["aws", "s3", "cp"]
    assert calls[0][6:8] == [
        f"s3://{deploy.BUCKET}/artifacts/releases/{OLD}/runtime-image.tar.gz",
        "-",
    ]


def test_expired_cleanup_budget_cannot_start_an_s3_read(monkeypatch):
    monkeypatch.setattr(deploy.time, "monotonic", lambda: 10)
    monkeypatch.setattr(deploy.subprocess, "Popen", lambda *args: pytest.fail("Unexpected S3 read"))
    with pytest.raises(TimeoutError):
        deploy.release_object_hash(OLD, "release.json", 10)


def setup_image_list(monkeypatch, images, protected, extra_tags=()):
    removals = []
    identities = {item["RepoTags"][0]: item["Id"] for item in images}
    candidates = set(identities)

    def docker(*args):
        if args[:2] == ("image", "ls"):
            assert args[2:] == (
                "--filter",
                "reference=job-searcher-runtime:*",
                "--format",
                "{{.Repository}}:{{.Tag}}",
            )
            return "\n".join(sorted(candidates | protected[0] | set(extra_tags)))
        if args[:3] == ("image", "inspect", "--format"):
            assert args[3] == "{{.Id}}" and len(args) == 5
            return identities[args[4]]
        if args[:2] == ("image", "inspect"):
            assert set(args[2:]) == candidates - protected[0]
            return json.dumps(images)
        assert args[:3] == ("image", "rm", "--no-prune")
        assert len(args) == 4
        removals.append(args[3])
        return ""

    monkeypatch.setattr(deploy, "protected_release_images", lambda commit: protected)
    monkeypatch.setattr(deploy, "docker_output", docker)
    monkeypatch.setattr(deploy.time, "sleep", lambda seconds: None)
    return removals


def test_low_space_removes_oldest_verified_image_and_stops_at_reserve(monkeypatch):
    old = image(OLD, "1", when=9)
    old["RepoDigests"] = ["job-searcher-runtime@" + image_id("1")]
    newer = image(NEWER, "2", when=10)
    protected_image = image("f" * 40, "3")
    aliased = image("1" * 40, "4")
    aliased["RepoTags"].append("another-app:pinned")
    published = image("2" * 40, "5")
    published["RepoDigests"] = ["another-app@" + image_id("5")]
    unsigned = image("3" * 40, "6")
    unsigned["Config"]["Labels"] = {}
    invalid_id = image("4" * 40, "7")
    invalid_id["Id"] = "not-an-id"
    protected = ({tag(ACTIVE), tag(PREVIOUS), tag(INCOMING)}, {image_id("3")})
    images = [newer, old, protected_image, aliased, published, unsigned, invalid_id]
    extra_tags = [tag("aws"), tag("D" * 40), "another-app:" + OLD]
    removals = setup_image_list(monkeypatch, images, protected, extra_tags)
    verified = []
    monkeypatch.setattr(
        deploy, "verified_image_archive", lambda revision, *args: verified.append(revision) or True
    )
    monkeypatch.setattr(
        deploy.shutil, "disk_usage", lambda path: SimpleNamespace(free=deploy.RELEASE_DISK_RESERVE)
    )

    assert deploy.reclaim_release_images(INCOMING, 0, float("inf")) == [tag(OLD)]

    assert verified == [OLD]
    assert removals == [tag(OLD)]


@pytest.mark.parametrize("verification_failure", [False, subprocess.TimeoutExpired("aws", 15)])
def test_cleanup_proceeds_to_next_candidate_after_failed_archive_verification(
    monkeypatch, capsys, verification_failure
):
    old = image(OLD, "1", when=1)
    newer = image(NEWER, "2", when=2)
    removals = setup_image_list(monkeypatch, [old, newer], (set(), set()))

    def verified(revision, *args):
        if revision == NEWER:
            return True
        if verification_failure is False:
            return False
        raise verification_failure

    monkeypatch.setattr(deploy, "verified_image_archive", verified)
    monkeypatch.setattr(deploy.shutil, "disk_usage", lambda path: SimpleNamespace(free=0))
    assert deploy.reclaim_release_images(INCOMING, 0, float("inf")) == [tag(NEWER)]
    assert removals == [tag(NEWER)]
    logged = json.loads(capsys.readouterr().out)
    assert logged["event"] == "release_image_skipped" and logged["image"] == tag(OLD)


@pytest.mark.parametrize("race", ["retagged", "in_use"])
def test_concurrent_image_changes_leave_the_changed_candidate_alone(monkeypatch, capsys, race):
    old = image(OLD, "1", when=1)
    newer = image(NEWER, "2", when=2)
    removals = setup_image_list(monkeypatch, [old, newer], (set(), set()))
    docker = deploy.docker_output

    def changed_image(*args):
        if race == "retagged" and args == ("image", "inspect", "--format", "{{.Id}}", tag(OLD)):
            return newer["Id"]
        if race == "in_use" and args == ("image", "rm", "--no-prune", tag(OLD)):
            raise subprocess.CalledProcessError(1, ["docker", *args])
        return docker(*args)

    monkeypatch.setattr(deploy, "docker_output", changed_image)
    monkeypatch.setattr(deploy, "verified_image_archive", lambda *args: True)
    monkeypatch.setattr(deploy.shutil, "disk_usage", lambda path: SimpleNamespace(free=0))

    assert deploy.reclaim_release_images(INCOMING, 0, float("inf")) == [tag(NEWER)]
    assert removals == [tag(NEWER)]
    assert tag(OLD) in capsys.readouterr().out


@pytest.mark.parametrize("no_images", [True, False])
def test_cleanup_does_not_verify_a_candidate_without_remaining_time(monkeypatch, no_images):
    monkeypatch.setattr(deploy.time, "monotonic", lambda: 10)
    images = [] if no_images else [image(OLD, "1")]
    removals = setup_image_list(monkeypatch, images, (set(), set()), [tag("aws")])
    monkeypatch.setattr(
        deploy, "verified_image_archive", lambda *args: pytest.fail("Unexpected S3 verification")
    )
    assert deploy.reclaim_release_images(INCOMING, 0, 10) == []
    assert not removals


@pytest.mark.parametrize("mode", ["enough_space", "reclaimed", "unavailable"])
def test_image_cleanup_logs_measured_headroom_and_enforces_reserve(monkeypatch, capsys, mode):
    reserve = deploy.RELEASE_DISK_RESERVE
    before = reserve if mode == "enough_space" else reserve - 1
    after = before if mode == "unavailable" else reserve
    sizes = iter([before, after])
    monkeypatch.setattr(deploy.shutil, "disk_usage", lambda path: SimpleNamespace(free=next(sizes)))
    monkeypatch.setattr(deploy.time, "monotonic", lambda: 10)

    def reclaim(commit, free, deadline):
        assert mode != "enough_space"
        assert commit == INCOMING and free == before and deadline == 130
        if mode == "unavailable":
            raise subprocess.CalledProcessError(1, ["docker", "inspect"])
        return [tag(OLD)]

    monkeypatch.setattr(deploy, "reclaim_release_images", reclaim)
    if mode == "unavailable":
        with pytest.raises(RuntimeError, match="Insufficient deployment disk space"):
            deploy.cleanup_release_images(INCOMING)
    else:
        deploy.cleanup_release_images(INCOMING)

    report = json.loads(capsys.readouterr().out)
    assert report["event"] == "release_image_cleanup"
    assert (
        report["status"]
        == {
            "enough_space": "sufficient_space",
            "reclaimed": "checked",
            "unavailable": "CalledProcessError",
        }[mode]
    )
    assert report["images_removed"] == ([tag(OLD)] if mode == "reclaimed" else [])
    assert report["minimum_free_bytes"] == reserve
    assert report["reserve_reached"] is (after >= reserve)
    assert (report["free_bytes_before"], report["free_bytes_after"]) == (before, after)
