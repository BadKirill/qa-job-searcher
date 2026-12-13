import asyncio
import sqlite3
from contextlib import closing
from pathlib import Path
from tempfile import TemporaryDirectory

import httpx
import pytest
import uvicorn
from fastapi.testclient import TestClient

from qa_job_bot import web
from qa_job_bot.auth_proxy import VERIFIED_CLIENT_IP, validate_auth_socket
from qa_job_bot.operations import check_api
from qa_job_bot.web_security import WebSettings


def login_attempt_ips(data_dir):
    with closing(sqlite3.connect(data_dir / "jobs.sqlite3")) as connection:
        rows = connection.execute("SELECT ip FROM web_login_attempts ORDER BY ip")
        return [address for (address,) in rows]


@pytest.mark.parametrize("proxy_enabled", [False, True])
def test_direct_transport_does_not_use_the_proxy_header(monkeypatch, tmp_path, proxy_enabled):
    monkeypatch.delenv("DATABASE_URL", raising=False)
    settings = WebSettings(tmp_path / "data", ("http://getcareer.test",))
    app = web.create_app(settings, trusted_auth_proxy=proxy_enabled)
    with TestClient(app, base_url=settings.origins[0], client=("192.0.2.15", 40000)) as client:
        response = client.post(
            "/api/login",
            headers={"Origin": settings.origins[0], VERIFIED_CLIENT_IP: "192.0.2.16"},
            json={"password": "synthetic-test-password"},
        )
    assert response.status_code == (503 if proxy_enabled else 401)
    assert login_attempt_ips(settings.data_dir) == ([] if proxy_enabled else ["192.0.2.15"])


async def test_private_socket_preserves_distinct_client_ips(monkeypatch, tmp_path):
    monkeypatch.delenv("DATABASE_URL", raising=False)
    settings = WebSettings(tmp_path / "data", ("http://getcareer.test",))
    app = web.create_app(settings, trusted_auth_proxy=True)
    with TemporaryDirectory(prefix="getcareer-", dir="/tmp") as directory:
        socket_path = str(Path(directory) / "api.sock")
        validate_auth_socket(socket_path)
        server = uvicorn.Server(
            uvicorn.Config(app, uds=socket_path, proxy_headers=False, log_level="warning")
        )
        listener = asyncio.create_task(server.serve())
        try:
            async with asyncio.timeout(5):
                while not server.started:
                    if listener.done():
                        await listener
                    await asyncio.sleep(0.01)
            monkeypatch.setenv("WEB_UNIX_SOCKET", socket_path)
            monkeypatch.setenv("WEB_ORIGINS", settings.origins[0])
            assert await asyncio.to_thread(check_api)
            transport = httpx.AsyncHTTPTransport(uds=socket_path, trust_env=False)
            async with httpx.AsyncClient(
                transport=transport, base_url=settings.origins[0]
            ) as client:
                for address, status in [
                    ("::ffff:192.0.2.17", 401),
                    ("2001:0db8::1", 401),
                    ("", 503),
                    ("unknown", 503),
                ]:
                    response = await client.post(
                        "/api/login",
                        headers={"Origin": settings.origins[0], VERIFIED_CLIENT_IP: address},
                        json={"password": "synthetic-test-password"},
                    )
                    assert response.status_code == status
        finally:
            server.should_exit = True
            await asyncio.wait_for(listener, 5)
    assert login_attempt_ips(settings.data_dir) == ["192.0.2.17", "2001:db8::1"]


def test_unsafe_proxy_directory_prevents_listening(monkeypatch, tmp_path):
    directory = tmp_path / "shared"
    directory.mkdir()
    directory.chmod(0o777)
    monkeypatch.setenv("WEB_UNIX_SOCKET", str(directory / "api.sock"))
    with pytest.raises(ValueError, match="private, API-owned"):
        web.main()


def test_proxy_listener_requires_a_validated_unix_socket(monkeypatch, tmp_path):
    tmp_path.chmod(0o700)
    socket_path = str(tmp_path / "api.sock")
    monkeypatch.setenv("WEB_UNIX_SOCKET", socket_path)

    def create_app(*, trusted_auth_proxy):
        assert trusted_auth_proxy
        return "test-app"

    def serve(app, *, uds, proxy_headers, access_log):
        assert (app, uds, proxy_headers, access_log) == ("test-app", socket_path, False, False)

    monkeypatch.setattr(web, "create_app", create_app)
    monkeypatch.setattr(web.uvicorn, "run", serve)
    web.main()
