import hashlib
from datetime import UTC, datetime
from pathlib import Path

from fastapi.testclient import TestClient
from pg_fixtures import personal_store

from qa_job_bot.models import Job, utcnow
from qa_job_bot.search_models import SearchSpec, SourceSpec
from qa_job_bot.search_pipeline import SourceBatch
from qa_job_bot.web import create_app
from qa_job_bot.web_security import WebSettings
from qa_job_bot.web_store import WebStore


def sign_in(client):
    response = client.post(
        "/api/setup",
        json={
            "token": client.app.state.security.setup_file.read_text(),
            "password": "synthetic-owner-password",
        },
    )
    assert response.status_code == 200
    client.headers["x-csrf-token"] = response.json()["csrf_token"]


def test_legacy_sqlite_job_cards_show_current_cv_assessment(tmp_path):
    store = WebStore(tmp_path / "jobs.sqlite3")
    settings = WebSettings(tmp_path, ("http://testserver",))
    listing = Job("fixture", "qa", "QA Engineer", "Example", "Europe", "https://example.com/qa")
    languages = "Languages: English (Professional) - Spanish (Native) - German (Elementary)"
    with TestClient(create_app(settings, store), headers={"origin": "http://testserver"}) as client:
        sign_in(client)
        store.upsert_jobs([listing])
        original = client.get("/api/jobs").json()
        assert original["items"][0]["match_assessment"]["score"] is None
        template = store.add_template(
            {
                "facts": [
                    {"kind": "role", "text": "QA Engineer"},
                    {"kind": "body", "text": languages},
                ]
            }
        )
        store.activate_template(template["id"], None)
        response = client.get("/api/jobs", params={"snapshot_id": original["snapshot_id"]})
        assessment = response.json()["items"][0]["match_assessment"]
        assert assessment["score"] is None
        blocks = {block["key"]: block for block in assessment["blocks"]}
        assert blocks["role"]["score"] == 10
        assert blocks["languages"]["cv"] == [languages]
        assert blocks["languages"]["vacancy"] == []
        assert blocks["languages"]["score"] is None


def test_cv_assessment_uses_current_confirmed_facts_for_each_owner(pg_store, tmp_path):
    other = personal_store(pg_store.database, "match-other")
    listing = Job(
        "fixture",
        "shared-cv-assessment",
        "QA Engineer",
        "Example",
        "Europe",
        "https://example.com/shared-cv-assessment",
        description="Requirements:\n- At least 4 years of QA experience\n- English B2",
        score=87,
    )
    pg_store.upsert_jobs([listing])
    other.upsert_jobs([listing])
    first = pg_store.add_template(
        {
            "facts": [
                {"id": "a-role", "kind": "role", "text": "QA Engineer"},
                {"id": "a-years", "kind": "body", "text": "5 years of QA experience"},
                {"id": "a-language", "kind": "body", "text": "English C1"},
            ]
        }
    )
    second = other.add_template(
        {"facts": [{"id": "b-language", "kind": "body", "text": "English A1"}]}
    )
    other.activate_template(second["id"], None)
    with (
        TestClient(
            create_app(WebSettings(tmp_path / "assessment-a", ("http://testserver",)), pg_store),
            headers={"origin": "http://testserver"},
        ) as a,
        TestClient(
            create_app(WebSettings(tmp_path / "assessment-b", ("http://testserver",)), other),
            headers={"origin": "http://testserver"},
        ) as b,
    ):
        sign_in(a)
        sign_in(b)
        original = a.get("/api/jobs").json()
        draft = original["items"][0]["match_assessment"]
        assert draft["score"] is None
        assert all(not block["cv"] for block in draft["blocks"])
        assert (
            a.post(
                f"/api/template-drafts/{first['id']}/activate",
                json={"confirmed": True, "expected_version": None},
            ).status_code
            == 200
        )
        response = a.get("/api/jobs", params={"snapshot_id": original["snapshot_id"]})
        assert response.headers["Cache-Control"] == "no-store"
        card = response.json()["items"][0]
        assert card["id"] == listing.fingerprint and "score" not in card
        assert card["match_assessment"]["score"] == 10
        blocks = {block["key"]: block for block in card["match_assessment"]["blocks"]}
        assert blocks["experience"]["score"] == 10
        assert blocks["experience"]["required_status"] == "met"
        assert "5 years of QA experience" in blocks["experience"]["cv"]
        assert "4 years of QA experience" in " ".join(blocks["experience"]["vacancy"])
        assert "English C1" in blocks["languages"]["cv"]
        assert "English A1" not in response.text
        other_response = b.get("/api/jobs")
        other_assessment = other_response.json()["items"][0]["match_assessment"]
        assert 1 <= other_assessment["score"] < 10
        other_blocks = {block["key"]: block for block in other_assessment["blocks"]}
        assert other_blocks["experience"]["required_status"] == "unconfirmed"
        assert other_blocks["languages"]["required_status"] == "below"
        assert "English A1" in other_response.text and "English C1" not in other_response.text
        assert "match_assessment" not in pg_store.get_job(listing.fingerprint)


def test_cv_assessment_uses_active_role_and_frozen_role_for_history(pg_store, tmp_path):
    listing = Job(
        "Remotive",
        "lead-or-sdet",
        "QA Lead / SDET",
        "Synthetic Hiring",
        "Worldwide",
        "https://example.com/lead-or-sdet",
        description="Requirements:\n- English B2",
        remote=True,
        workplace_type="remote",
    )
    pg_store.save_search_profile(SearchSpec(role_keywords=["qa lead"]), 0)
    pg_store.add_source(SourceSpec(kind="remotive"))
    run_id = pg_store.enqueue_search()["id"]
    task = pg_store.claim("worker")
    source = task["payload"]["search_inputs"]["sources"][0]
    batch = SourceBatch(source, [listing], utcnow().isoformat())
    assert pg_store.complete_search(task, "worker", [batch])
    cv = pg_store.add_template(
        {
            "facts": [
                {"id": "role", "kind": "role", "text": "Lead QA Engineer"},
                {"id": "language", "kind": "body", "text": "English C1"},
            ]
        }
    )
    pg_store.activate_template(cv["id"], None)

    settings = WebSettings(tmp_path / "role-assessment", ("http://testserver",))
    with TestClient(
        create_app(settings, pg_store), headers={"origin": "http://testserver"}
    ) as client:
        sign_in(client)
        before = client.get("/api/jobs").json()
        [original] = before["items"]
        assert original["match_assessment"]["target_role"] == "QA Lead"
        assert original["match_assessment"]["score"] == 10

        pg_store.save_search_profile(SearchSpec(role_keywords=["sdet"]), 1)
        current = client.get("/api/jobs", params={"snapshot_id": before["snapshot_id"]}).json()
        [card] = current["items"]
        assert card["title"] == listing.title and card["id"] == original["id"]
        assert "score" not in card and "score" not in original
        assert card["match_reasons"] == original["match_reasons"]
        assert card["match_assessment"]["target_role"] == "SDET"
        assert card["match_assessment"]["score"] == 8

        history = client.get("/api/jobs", params={"run_id": run_id}).json()
        assert history["items"][0]["match_assessment"] == original["match_assessment"]
        resumed = client.get("/api/jobs", params={"snapshot_id": history["snapshot_id"]}).json()
        assert resumed["items"][0]["match_assessment"] == original["match_assessment"]
        assert "target_roles" not in current and "target_roles" not in card["match_assessment"]


def test_job_cards_assess_a_non_qa_alias_and_an_unlisted_profession(pg_store, tmp_path):
    reliability = Job(
        "fixture",
        "reliability-fit",
        "Site Reliability Engineer / Platform Engineer",
        "Synthetic Operations",
        "Worldwide",
        "https://example.com/reliability-fit",
        description=(
            "Requirements:\n- At least 3 years of experience as Site Reliability Engineer"
            "\n- Terraform\n- English B2"
        ),
        score=91,
        published_at=datetime(2026, 11, 2, tzinfo=UTC),
    )
    coordinator = Job(
        "fixture",
        "coordinator-fit",
        "Creative Production Coordinator",
        "Synthetic Studio",
        "Worldwide",
        "https://example.com/coordinator-fit",
        description=(
            "Requirements:\n- Vendor liaison\n- StudioFlow\nNice to have:\nSkills: SignalDesk"
        ),
        score=27,
        published_at=datetime(2026, 11, 1, tzinfo=UTC),
    )
    pg_store.save_search_profile(
        SearchSpec(role_keywords=["sre", "creative production coordinator"]), 0
    )
    pg_store.upsert_jobs([reliability, coordinator])
    template = pg_store.add_template(
        {
            "facts": [
                {"id": "career", "kind": "heading", "text": "Experience"},
                {"id": "period", "kind": "entry", "text": "Example | Jan 2019 – Jan 2023"},
                {"id": "reliability", "kind": "role", "text": "SRE"},
                {"id": "coordinator", "kind": "role", "text": "Creative Production Coordinator"},
                {"id": "skills", "kind": "body", "text": "Skills: Terraform, StudioFlow"},
                {"id": "liaison", "kind": "body", "text": "Skills: Vendor liaison"},
                {"id": "languages", "kind": "body", "text": "English C1"},
            ]
        }
    )
    pg_store.activate_template(template["id"], None)
    settings = WebSettings(tmp_path / "multi-profession-assessment", ("http://testserver",))
    with TestClient(
        create_app(settings, pg_store), headers={"origin": "http://testserver"}
    ) as client:
        sign_in(client)
        cards = client.get("/api/jobs").json()["items"]
        assert [card["id"] for card in cards] == [reliability.fingerprint, coordinator.fingerprint]
        assert all("score" not in card for card in cards)
        operations_fit, studio_fit = [card["match_assessment"] for card in cards]
        assert operations_fit["target_role"] == "Site Reliability Engineer"
        assert operations_fit["score"] == 10
        assert {block["key"]: block["score"] for block in operations_fit["blocks"]} == {
            "role": 10,
            "experience": 10,
            "skills": 10,
            "languages": 10,
        }
        studio_blocks = {block["key"]: block for block in studio_fit["blocks"]}
        assert studio_fit["score"] == 10
        assert studio_blocks["role"]["score"] == studio_blocks["skills"]["score"] == 10
        assert studio_blocks["skills"]["required_status"] == "met"
        assert studio_blocks["skills"]["vacancy"] == [
            "Vendor liaison",
            "StudioFlow",
            "Желательно · Skills: SignalDesk",
        ]
        assert studio_blocks["experience"]["score"] is None
        assert studio_blocks["languages"]["score"] is None


def test_actual_api_isolates_all_storage_objects_between_owners(pg_store, tmp_path):
    a_store = pg_store
    b_store = personal_store(a_store.database, "api-other")
    settings_a = WebSettings(tmp_path / "a", ("http://testserver",))
    settings_b = WebSettings(tmp_path / "b", ("http://testserver",))
    with (
        TestClient(create_app(settings_a, a_store), headers={"origin": "http://testserver"}) as a,
        TestClient(create_app(settings_b, b_store), headers={"origin": "http://testserver"}) as b,
    ):
        sign_in(a)
        sign_in(b)
        assert a.app.state.security.session(a.cookies["qa_session"])["user_id"] == a_store.user_id
        assert b.app.state.security.session(b.cookies["qa_session"])["user_id"] == b_store.user_id
        assert a.app.state.security.session(b.cookies["qa_session"]) is None
        vacancy = Job(
            "Synthetic private fixture",
            "b",
            "Private B vacancy",
            "Synthetic B",
            "Europe",
            "https://example.com/only-b",
            description="Only B can see this job.",
            score=70,
        )
        b_store.upsert_jobs([vacancy])
        b_store.publish_search([vacancy], [])
        assert a.get("/api/jobs").json()["total"] == 0
        snapshot = b.get("/api/jobs").json()["snapshot_id"]
        pdf = Path(__file__).parent / "fixtures" / "candidate.pdf"
        uploaded = b.post(
            "/api/template-drafts", files={"file": ("candidate.pdf", pdf.read_bytes())}
        )
        assert uploaded.status_code == 201
        template_id = uploaded.json()["id"]
        assert b.get(f"/api/templates/{template_id}/source").status_code == 200
        assert b.get(f"/api/templates/{template_id}/pages/1").status_code == 200
        active = b.post(
            f"/api/template-drafts/{template_id}/activate",
            json={"confirmed": True, "expected_version": None},
        )
        assert active.status_code == 200
        conversation = b_store.conversation(job_id=vacancy.fingerprint)
        b_store.add_message(conversation["id"], "user", "B private question", "b-message")
        assert b.get(f"/api/conversations/{conversation['id']}/messages").json()["items"]
        task = b_store.enqueue(
            "cv",
            "private-document",
            {
                "job_id": vacancy.fingerprint,
                "context": {
                    "template": b_store.template(template_id),
                    "job": b_store.get_job(vacancy.fingerprint),
                },
            },
            "private-document",
        )
        b_store.claim("worker-b")
        path = settings_b.data_dir / "artifacts" / task["id"] / "synthetic.pdf"
        path.parent.mkdir(parents=True)
        path.write_bytes(b"%PDF-synthetic-only-B")
        artifact = b_store.add_artifact(
            task["id"],
            {
                "filename": "synthetic.pdf",
                "format": "pdf",
                "path": str(path),
                "sha256": hashlib.sha256(path.read_bytes()).hexdigest(),
                "draft_hash": "a" * 64,
            },
        )
        b_store.finish_task(
            task["id"],
            "worker-b",
            "ready",
            result={"verified": True, "draft_hash": "a" * 64, "artifact_ids": [artifact["id"]]},
        )
        assert b.get(f"/api/artifacts/{artifact['id']}/download").status_code == 200
        assert b.get(f"/api/tasks/{task['id']}").status_code == 200
        assert a.get("/api/profile").json() == {"active": None, "drafts": []}
        assert a.get("/api/tasks").json()["items"] == []
        for route in [
            f"/api/jobs?snapshot_id={snapshot}",
            f"/api/tasks/{task['id']}",
            f"/api/tasks/{task['id']}/review",
            f"/api/tasks/{task['id']}/document-preview",
            f"/api/templates/{template_id}/source",
            f"/api/templates/{template_id}/pages/1",
            f"/api/conversations/{conversation['id']}/messages",
            f"/api/artifacts/{artifact['id']}/download",
            f"/api/artifacts/{artifact['id']}/preview",
        ]:
            assert a.get(route).status_code == 404, route
        mutations = [
            ("PATCH", f"/api/jobs/{vacancy.fingerprint}/state", {"applied": True}),
            ("POST", f"/api/templates/{template_id}/reparse", {}),
            (
                "PATCH",
                f"/api/template-drafts/{template_id}",
                {"facts": [{"id": "f1", "text": "forged", "source": "forged"}]},
            ),
            (
                "POST",
                f"/api/template-drafts/{template_id}/activate",
                {"confirmed": True, "expected_version": None},
            ),
            ("POST", "/api/conversations", {"template_id": template_id}),
            ("POST", "/api/conversations", {"job_id": vacancy.fingerprint}),
            (
                "POST",
                f"/api/conversations/{conversation['id']}/messages",
                {"text": "forged", "request_id": "foreign-chat"},
            ),
            ("POST", f"/api/tasks/{task['id']}/cancel", {}),
            ("DELETE", f"/api/tasks/{task['id']}", None),
            (
                "POST",
                f"/api/jobs/{vacancy.fingerprint}/documents",
                {"kind": "cv", "language": "en", "request_id": "foreign-cv"},
            ),
        ]
        for method, route, payload in mutations:
            assert a.request(method, route, json=payload).status_code == 404, route
        assert path.read_bytes() == b"%PDF-synthetic-only-B"
        assert b_store.get_job(vacancy.fingerprint)["applied_at"] is None
        assert len(b_store.messages(conversation["id"])) == 1
        assert b_store.task(task["id"])["status"] == "ready"
