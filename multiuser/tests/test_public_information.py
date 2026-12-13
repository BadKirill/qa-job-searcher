from datetime import UTC, datetime
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from qa_job_bot.web import create_app
from qa_job_bot.web_security import WebSettings


@pytest.fixture
def public_client(tmp_path, pg_store):
    frontend = Path(__file__).resolve().parents[1] / "frontend" / "public"
    settings = WebSettings(tmp_path / "data", ("http://testserver",), frontend)
    with TestClient(create_app(settings, pg_store)) as client:
        yield client


@pytest.mark.parametrize(
    "path,title",
    [
        ("/privacy", "Privacy"),
        ("/terms", "Pilot terms"),
        ("/security", "Report a vulnerability"),
        ("/privacy-ru.html", "Конфиденциальность"),
        ("/terms-ru.html", "Условия пилота"),
        ("/security-ru.html", "Сообщить об уязвимости"),
    ],
)
def test_public_pages_load_without_a_session(public_client, path, title):
    response = public_client.get(path)
    assert response.status_code == 200
    assert response.headers["content-type"].startswith("text/html")
    assert response.headers["cache-control"] == "no-store, no-transform"
    assert f"<h1>{title}</h1>" in response.text
    assert public_client.get("/public-info.css").headers["content-type"].startswith("text/css")


def test_security_contact_and_canonical_location(public_client):
    response = public_client.get("/.well-known/security.txt")
    assert response.status_code == 200
    assert response.headers["content-type"] == "text/plain; charset=utf-8"
    fields = dict(line.split(": ", 1) for line in response.text.splitlines())
    assert fields["Canonical"] == "https://getcareer.app/.well-known/security.txt"
    assert fields["Contact"] in public_client.get("/security").text
    assert datetime.fromisoformat(fields["Expires"]) > datetime(2026, 12, 13, tzinfo=UTC)
    assert public_client.get("/api/jobs").status_code == 401
