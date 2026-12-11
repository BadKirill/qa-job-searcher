from dataclasses import replace
from functools import partial

import httpx
import pytest
from directory_fixtures import job_markup
from test_accounts import api_world as api_world
from test_personal_documents import FixtureGateway, seed, template, vacancy
from test_personal_search_runs import batch, started

from qa_job_bot import worker as worker_module
from qa_job_bot.models import Job
from qa_job_bot.openai_config import OpenAISettings
from qa_job_bot.posting_details import PublicPostingSearch
from qa_job_bot.search_models import SearchSpec, SourceSpec, search_examples
from qa_job_bot.search_pipeline import PersonalSearchPipeline
from qa_job_bot.source_http import PinnedTransport, SourceClient
from qa_job_bot.web_security import WebSettings
from qa_job_bot.worker import Worker


def posting_source(status=200, title="Backend Engineer"):
    async def resolve(_):
        return ["8.8.8.8"]

    def respond(request):
        assert request.url.host == "8.8.8.8"
        assert request.method == "GET" and "cookie" not in request.headers
        return httpx.Response(
            status,
            text=job_markup(
                {
                    "@type": "JobPosting",
                    "title": title,
                    "hiringOrganization": {"name": "Acme"},
                    "description": "<p>Build and test Python services for our public product.</p>",
                }
            ),
            headers={"content-type": "text/html"},
        )

    def factory():
        return SourceClient(
            transport=PinnedTransport(resolve, lambda: httpx.MockTransport(respond))
        )

    return factory


def test_public_preview_and_pasted_fields_stay_in_the_authenticated_cabinet(api_world):
    _, member, app, _, _ = api_world
    app.state.source_client_factory = posting_source()
    path = "/api/manual-jobs/preview"
    original = member.post(path, json={"url": "https://careers.example.test/job"})
    assert original.status_code == 200
    assert original.json()["job"]["company"] == "Acme"
    assert original.json()["job"]["description_quality"] == "full"
    context = "Title: Product Designer\nCompany: Example Studio\nLocation: Tbilisi\nDesign."
    pasted = member.post(path, json={"text": context}).json()
    assert pasted["posting"] is None and pasted["job"]["title"] == "Product Designer"
    assert pasted["job"]["location"] == "Tbilisi"
    assert member.post(path, json={}).status_code == 422
    invalid = member.post(path, json={"url": "http://127.0.0.1/private"})
    assert invalid.status_code == 422 and "url" in invalid.json()["fields"]


def test_search_diagnostics_count_unique_rejections_and_unknown_language(pg_store):
    spec = SearchSpec(role_keywords=["product designer"], working_languages=["ru", "en"])
    pg_store.save_search_profile(spec, 0)
    pg_store.add_source(SourceSpec(kind="remotive"))
    task = started(pg_store)
    found = Job(
        "Test",
        "1",
        "Senior Product Designer",
        "Acme",
        "Worldwide",
        "https://example.test/1",
        description="Working language: English.",
        remote=True,
    )
    unknown = replace(found, source_id="2", url="https://example.test/2", description="Figma")
    other = replace(found, source_id="3", url="https://example.test/3", title="Backend Engineer")
    assert pg_store.complete_search(task, "worker", [batch(task, [found, unknown, unknown, other])])
    run = pg_store.search_run(task["id"])
    assert run["count"] == 2
    assert run["diagnostics"] == {
        "fetched": 4,
        "duplicates": 1,
        "rejected": {"role": 1},
        "retained": 0,
        "archived": 0,
        "applied": 0,
    }


def test_preset_survives_edit_and_deleting_last_version_keeps_run(api_world):
    _, member, _, _, _ = api_world
    path = "/api/search-profile"
    spec = search_examples()["items"]["designer"]
    first = member.put(
        path,
        json={
            "expected_version": 0,
            "expected_editor_version": 0,
            "profile": spec,
            "preset_id": "designer",
        },
    ).json()
    member.post("/api/sources", json={"kind": "remotive"})
    run = member.post("/api/search-runs", json={"request_id": "retained-search"}).json()
    edited = member.put(
        path,
        json={
            "expected_version": first["version"],
            "expected_editor_version": first["editor_version"],
            "variant_id": first["variant_id"],
            "profile": {**spec, "min_cv_score": 6},
        },
    ).json()
    current_profile = member.get(path).json()
    assert current_profile["preset_id"] == "designer"
    assert current_profile["profile"]["min_cv_score"] == 6
    [current] = member.get(path + "/versions").json()["items"]
    assert current["active"] and current["version"] == edited["version"]
    deleted = member.post(
        path + f"/history/{edited['version']}",
        json={
            "action": "delete",
            "expected_editor_version": edited["editor_version"],
        },
    ).json()
    assert not deleted["configured"] and not member.get(path + "/history").json()["items"]
    assert member.get(f"/api/search-runs/{run['id']}").status_code == 200


async def test_document_verifies_original_and_saved_fallback_is_explicit(pg_store, tmp_path):
    job_id, _ = seed(pg_store)
    gateway = FixtureGateway()
    worker = Worker(pg_store, WebSettings(tmp_path), gateway=gateway)
    worker.search_pipeline = PersonalSearchPipeline(posting_source(503))
    failed = pg_store.enqueue_document(job_id, "cv", "en", "needs-original", posting_mode="verify")
    assert await worker.once()
    outcome = pg_store.task(failed["id"])
    assert outcome["status"] == "needs_input" and outcome["result"]["posting_confirmation"]
    assert not outcome["artifacts"]
    saved = pg_store.enqueue_document(job_id, "cv", "en", "explicit-saved", posting_mode="saved")
    assert await worker.once()
    assert pg_store.task(saved["id"])["input_summary"]["document_source"]["kind"] == "saved"
    worker.search_pipeline = PersonalSearchPipeline(posting_source())
    verified = pg_store.enqueue_document(job_id, "cv", "en", "new-original", posting_mode="verify")
    assert await worker.once()
    result = pg_store.task(verified["id"], internal=True)
    assert result["status"] == "ready"
    assert result["input_summary"]["document_source"]["kind"] == "original"
    assert "public product" in result["payload"]["context"]["job"]["description"]


@pytest.mark.parametrize("outcome", ["matching", "different", "missing"])
async def test_document_discovers_exact_employer_posting_for_himalayas(
    pg_store, tmp_path, monkeypatch, outcome
):
    listing = "https://himalayas.app/companies/example-studio/jobs/backend-engineer?utm_source=api"
    posting_id = "12345678-9abc-def0-1234-56789abcdef0"
    original = f"https://jobs.ashbyhq.com/examplestudio/{posting_id}"
    description = (
        "Build Python services that help our customers run reliable integrations. "
        "Own test automation and improve service delivery with the platform team."
    )
    job = replace(
        vacancy(description),
        source="Himalayas",
        company="Example Studio",
        location="Germany",
        url=listing,
    )
    pg_store.upsert_jobs([job])
    pg_store.publish_search([job], [])
    confirmed = template(pg_store)
    calls = []

    def web_search(request):
        calls.append(request.url.path)
        assert confirmed["id"].encode() not in request.content
        assert description.encode() not in request.content
        annotations = [] if outcome == "missing" else [{"type": "url_citation", "url": original}]
        return httpx.Response(
            200,
            json={
                "status": "completed",
                "usage": {"input_tokens": 25},
                "output": [
                    {
                        "type": "message",
                        "content": [{"type": "output_text", "annotations": annotations}],
                    }
                ],
            },
        )

    def ashby(request):
        assert request.url == "https://api.ashbyhq.com/posting-api/job-board/examplestudio"
        calls.append(request.url.host)
        return httpx.Response(
            200,
            json={
                "jobs": [
                    {
                        "id": posting_id,
                        "title": job.title,
                        "jobUrl": original,
                        "location": "Berlin, Germany",
                        "descriptionPlain": (
                            f"{description} We also train new team members."
                            if outcome == "matching"
                            else "Design interfaces and write documentation for an unrelated team."
                        ),
                    }
                ]
            },
        )

    monkeypatch.setattr(
        OpenAISettings,
        "load",
        lambda _: OpenAISettings("sk-" + "x" * 25, "agent_A123456"),
    )
    monkeypatch.setattr(
        worker_module,
        "PublicPostingSearch",
        partial(PublicPostingSearch, transport=httpx.MockTransport(web_search)),
    )
    pipeline = PersonalSearchPipeline(lambda: SourceClient(transport=httpx.MockTransport(ashby)))
    worker = Worker(
        pg_store, WebSettings(tmp_path), gateway=FixtureGateway(), search_pipeline=pipeline
    )
    task = pg_store.enqueue_document(
        job.fingerprint, "cv", "en", "himalayas-cv", posting_mode="verify"
    )
    assert await worker.once()
    result = pg_store.task(task["id"], internal=True)
    assert calls == ["/v1/responses", "api.ashbyhq.com"][: 1 if outcome == "missing" else 2]
    if outcome == "matching":
        assert result["status"] == "ready" and result["artifacts"]
        assert result["input_summary"]["document_source"]["url"] == original
        assert "train new team members" in result["payload"]["context"]["job"]["description"]
    else:
        assert result["status"] == "needs_input" and result["result"]["posting_confirmation"]
        assert not result["artifacts"]
