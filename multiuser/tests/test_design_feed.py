from dataclasses import replace

import httpx
import pytest
from design_feed_fixtures import (
    ADJACENT_URL,
    CLOSED_URL,
    OPEN_URL,
    UKRAINIAN_URL,
    design_feed_response,
)
from test_accounts import api_world as api_world

from qa_job_bot.models import utcnow
from qa_job_bot.search_models import SearchSpec, SourceSpec, search_examples
from qa_job_bot.search_pipeline import PersonalSearchPipeline
from qa_job_bot.source_catalog import probe_source
from qa_job_bot.source_http import PinnedTransport, SourceClient, SourceNetworkError
from qa_job_bot.source_links import DESIGN_FEED_PATH, DESIGN_FEED_REPO, source_link
from qa_job_bot.sources.design_feed import candidate_job, feed_index, shard_priority


def design_profile():
    return SearchSpec.model_validate(
        {
            **search_examples()["items"]["designer"],
            "remote_place_ids": ["city:ge-tbilisi"],
            "working_languages": ["en"],
        }
    )


def test_public_index_can_show_a_design_record_without_a_supported_original():
    indexed = candidate_job(
        {
            "url": "https://apply.workable.com/example/j/ABCD/",
            "role": "product-designer",
            "title": "Digital Designer",
            "company": "Example",
            "workMode": "remote",
            "skills": ["figma"],
        },
        design_profile().runtime(),
    )
    assert indexed.url == "https://apply.workable.com/example/j/ABCD/"
    assert indexed.description_quality == "missing"
    assert indexed.tags == ("product designer", "figma")


@pytest.mark.parametrize(
    ("url", "tags"),
    [("https://apply.workable.com/example/j/ABCD/", ("product designer", "Figma")), (OPEN_URL, ())],
)
def test_design_feed_considers_skill_tags_independently_of_the_role(url, tags):
    row = {
        "url": url,
        "role": "product-designer",
        "title": "Graphics Specialist",
        "company": "Example",
        "skills": ["Figma"],
    }
    assert candidate_job(row, SearchSpec(role_keywords=["data analyst"]).runtime()) is None
    candidate = candidate_job(
        row, SearchSpec(role_keywords=["data analyst"], skill_keywords=["figma"]).runtime()
    )
    assert candidate.title == row["title"] and candidate.tags == tags


def source_factory(requests, override=lambda _: None):
    async def resolve(_):
        return ["8.8.8.8"]

    def respond(request):
        requests.append(request)
        return override(request) or design_feed_response(request) or httpx.Response(404)

    def factory(**kwargs):
        return SourceClient(
            transport=PinnedTransport(resolve, lambda: httpx.MockTransport(respond)), **kwargs
        )

    return factory


def test_design_feed_opt_in_and_probe_use_personal_routes(api_world):
    admin, member, app, _, _ = api_world
    app.state.source_client_factory = source_factory([])
    catalog = member.get("/api/source-types").json()["items"]
    [feed] = [entry for entry in catalog if entry["kind"] == "design_feed"]
    assert feed["builtin"] and not feed["recommended"]
    link = f"https://github.com/{DESIGN_FEED_REPO}/tree/jobs-feed"
    resolved = member.post("/api/sources/resolve", json={"url": link}).json()
    assert resolved["existing"] is None
    created = member.post("/api/sources", json=resolved["spec"])
    assert created.status_code == 201
    source = created.json()
    endpoint = f"/api/sources/{source['id']}/check"
    assert admin.post(endpoint, json={"expected_version": 1}).status_code == 404
    check = member.post(endpoint, json={"expected_version": 1}).json()
    assert check["items"] == 6 and check["snapshot_date"] and not check["stale"]
    assert member.post("/api/sources", json=resolved["spec"]).status_code == 409


async def test_design_feed_is_personal_and_publishes_only_verified_matches(pg_store):
    profile = design_profile()
    pg_store.save_search_profile(profile, 0)
    source = pg_store.add_source(SourceSpec(kind="design_feed"))
    pg_store.enqueue_search()
    task = pg_store.claim("design-test")
    requests = []
    [batch] = await PersonalSearchPipeline(source_factory(requests)).fetch(
        task["payload"]["search_inputs"]
    )
    assert batch.source == source
    assert batch.error is None
    assert batch.closed_urls == {CLOSED_URL}
    assert batch.snapshot_date == utcnow().date().isoformat()
    assert [job.url for job in batch.jobs] == [OPEN_URL, ADJACENT_URL, UKRAINIAN_URL]
    assert all("/na/US.json" not in request.url.path for request in requests)
    assert all(not request.url.query and "cookie" not in request.headers for request in requests)
    assert pg_store.complete_search(task, "design-test", [batch])
    cards = {card["url"]: card for card in pg_store.list_jobs("active", 1)["items"]}
    assert UKRAINIAN_URL not in cards
    card, adjacent = cards[OPEN_URL], cards[ADJACENT_URL]
    assert adjacent["match_reasons"][0].startswith("смежная роль:")
    assert card["title"] == "Senior Designer, Product"
    assert card["description_quality"] == "full"
    assert card["posting"]["status"] == "open"
    assert pg_store.search_run(task["id"])["sources"][0]["snapshot_date"] == batch.snapshot_date

    pg_store.add_source(SourceSpec(kind="greenhouse", config={"token": "design-fixture"}))
    pg_store.enqueue_search()
    second = pg_store.claim("design-test")
    input_sources = second["payload"]["search_inputs"]["sources"]
    direct = replace(
        batch.jobs[0],
        source="Greenhouse · Design Test",
        source_id="405",
        description="Direct ATS content. Working languages: English. Design dashboards.",
    )
    batches = [
        replace(batch, source=item, jobs=[direct] if item["kind"] == "greenhouse" else batch.jobs)
        for item in input_sources
    ]
    assert pg_store.complete_search(second, "design-test", batches)
    merged = next(
        item for item in pg_store.list_jobs("active", 1)["items"] if item["url"] == OPEN_URL
    )
    assert (merged["id"], merged["description"]) == (card["id"], direct.description)


async def test_design_feed_partial_shard_failure_keeps_verified_jobs():
    def failed_shard(request):
        return httpx.Response(503) if request.url.path.endswith("/europe/GE.json") else None

    profile = design_profile().model_dump()
    source = {"id": "opt-in", "kind": "design_feed", "config": {}, "enabled": True}
    [batch] = await PersonalSearchPipeline(source_factory([], failed_shard)).fetch(
        {"profile": profile, "sources": [source]}
    )
    assert batch.error == "HTTP_503"
    assert [job.url for job in batch.jobs] == [OPEN_URL, ADJACENT_URL, UKRAINIAN_URL]


async def test_design_feed_probe_snapshot_and_stale_index():
    spec = SourceSpec(kind="design_feed")
    requests = []
    assert await probe_source(spec, [], source_factory(requests)) == {
        "status": "ok",
        "items": 6,
        "reason": None,
        "snapshot_date": utcnow().date().isoformat(),
    }
    assert len(requests) == 2
    factory = source_factory(
        [],
        lambda _: httpx.Response(
            200, json={"date": "2000-01-01", "index": "2000-01-01/index.json"}
        ),
    )
    assert (await probe_source(spec, [], factory))["reason"] == "design_feed_stale"


async def test_design_feed_cannot_load_links_from_pointer_or_unrelated_github_repos():
    factory = source_factory(
        [],
        lambda _: httpx.Response(
            200,
            json={"date": utcnow().date().isoformat(), "index": "https://example.org/index.json"},
        ),
    )
    async with factory() as client:
        with pytest.raises(ValueError, match="invalid_design_feed_index"):
            await feed_index(client)
        with pytest.raises(SourceNetworkError, match="blocked_address"):
            await client.get("https://raw.githubusercontent.com/different/feed/main/latest.json")
    with pytest.raises(ValueError, match="invalid_design_feed_shard"):
        shard_priority({"path": "../file.json"}, ())
    assert source_link(f"https://github.com/{DESIGN_FEED_REPO}/tree/jobs-feed") == (
        "design_feed",
        {},
    )
    assert source_link(f"https://raw.githubusercontent.com{DESIGN_FEED_PATH}latest.json") == (
        "design_feed",
        {},
    )
