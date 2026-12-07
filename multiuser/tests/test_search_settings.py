import json
from concurrent.futures import ThreadPoolExecutor
from dataclasses import asdict, replace
from unittest.mock import AsyncMock

import httpx
import pytest
from baseline_fixtures import BASELINE, baseline_job, baseline_profile
from directory_fixtures import AIR_URL, directory_response
from pg_fixtures import personal_store
from pydantic import ValidationError
from test_accounts import api_world as api_world

from qa_job_bot import pg_schema as s
from qa_job_bot.config import SearchProfile
from qa_job_bot.matching import match_job
from qa_job_bot.models import Job
from qa_job_bot.pg_store import PostgresStore
from qa_job_bot.search_models import (
    AGGREGATORS,
    FIXED_SOURCES,
    KINDS,
    SearchSpec,
    SourceSpec,
    clean_text,
    search_examples,
    universal_profile,
)
from qa_job_bot.source_catalog import build_personal_sources, shared_source_specs, source_queries
from qa_job_bot.source_http import SourceClient
from qa_job_bot.universal_matching import workplace
from qa_job_bot.web_store import StoreError
from qa_job_bot.worker import Worker, build_search


def spec(**changes):
    return SearchSpec(role_keywords=["backend engineer"], **changes)


def test_public_sources_are_connected_once_without_copying_personal_sources(api_world, monkeypatch):
    admin, member, _, _, _ = api_world
    path = "/api/sources"
    disabled = member.post(path, json={"kind": "remotive", "enabled": False})
    assert disabled.status_code == 201
    private = admin.post(path, json={"kind": "telegram", "config": {"handle": "only_admin_test"}})
    assert private.status_code == 201
    monkeypatch.setenv("PUBLIC_SEARCH_SOURCES", "1")
    existing = member.get(path).json()
    added = admin.get(path).json()
    assert len(existing["items"]) == len(shared_source_specs())
    assert len(added["items"]) == len(shared_source_specs()) + 1
    assert {item["config"].get("handle") for item in existing["items"]} >= {"forallqa", "qavacant"}
    assert "only_admin_test" not in {item["config"].get("handle") for item in existing["items"]}
    remotive = next(item for item in existing["items"] if item["kind"] == "remotive")
    assert remotive["enabled"] is False
    assert member.get(path).json() == existing


@pytest.mark.parametrize(
    "legacy,expected", [(0, 1), (5, 1), (14, 1), (15, 2), (34, 3), (35, 4), (95, 10), (100, 10)]
)
def test_legacy_search_threshold_converts_on_read_and_write(legacy, expected):
    profile = spec(min_score=legacy)
    assert profile.min_cv_score == expected
    assert "min_score" not in profile.model_dump()
    assert spec(min_cv_score=7, min_score=legacy).min_cv_score == 7


def vacancy(**changes):
    values = dict(
        source="Synthetic",
        source_id="backend",
        title="Junior Backend Engineer",
        company="Acme",
        location="Worldwide",
        url="https://example.test/backend",
        description="Python software development.",
        remote=True,
        workplace_type="remote",
    )
    return Job(**{**values, **changes})


@pytest.mark.parametrize("value", [None, 12, "", "  ", "a" * 121, "bad\nvalue", "\ud800"])
def test_terms_reject_malformed_input(value):
    with pytest.raises(ValueError):
        clean_text(value)


def test_search_spec_is_explicit_and_normalized():
    profile = SearchSpec(
        role_keywords=["  Ｂackend Engineer ", "backend engineer"],
        workplace_types=["hybrid", "hybrid"],
        working_languages=["ru", "ru"],
    )
    assert profile.role_keywords == ["backend engineer"]
    assert profile.workplace_types == ["hybrid"]
    runtime = profile.runtime()
    assert not runtime.exclude_entry_level and not runtime.qa_title_fallback
    assert runtime.excluded_title_keywords == () and runtime.allowed_locations == ()
    assert runtime.working_languages == ("ru",)
    assert spec(working_languages=["ru", "en"]).working_languages == ["en", "ru"]
    for changes in (
        {"role_keywords": []},
        {"role_keywords": "backend"},
        {"source_queries": ["a"] * 9},
        {"min_score": True},
        {"min_score": 101},
        {"workplace_types": []},
        {"workplace_types": ["office"]},
        {"working_languages": ["de"]},
        {"working_languages": "ru"},
        {"working_languages": ["ru", "en", "uk", "en"]},
        {"extra": "x"},
    ):
        with pytest.raises(ValidationError):
            SearchSpec.model_validate({"role_keywords": ["backend"], **changes})


@pytest.mark.parametrize(
    "kind,config",
    [
        ("remotive", {"url": "http://127.0.0.1"}),
        ("telegram", {}),
        ("telegram", {"handle": "https://t.me/test"}),
        ("telegram", {"handle": "bad"}),
        ("telegram", {"handle": "test_channel", "url": "x"}),
        ("lever", {}),
        ("ashby", {"token": "../private"}),
        ("greenhouse", {"token": "company?x=1"}),
        ("lever", {"token": "company", "region": "us"}),
        ("ashby", {"token": "company", "region": "eu"}),
        ("lever", {"token": "company", "tags": "text"}),
        ("lever", {"token": "company", "tags": ["tag"] * 13}),
        ("lever", {"token": "company", "name": "\ud800"}),
        ("lever", {"token": "company", "url": "https://example.test"}),
    ],
)
def test_sources_accept_identifiers_instead_of_arbitrary_urls(kind, config):
    with pytest.raises(ValueError):
        SourceSpec(kind=kind, config=config).normalized()


def test_personal_factory_uses_only_enabled_sources_and_personal_queries():
    rows = [
        {
            "kind": kind,
            "enabled": True,
            "config": {}
            if kind in FIXED_SOURCES
            else {"handle": "@test_channel"}
            if kind == "telegram"
            else {"url": AIR_URL}
            if kind == "directory"
            else {"token": "company"},
        }
        for index, kind in enumerate(KINDS)
    ]
    rows.append({"kind": "lever", "enabled": False, "config": {}})
    sources = build_personal_sources(rows, spec(source_queries=["engineer"]).runtime())
    assert len(sources) == len(KINDS)
    queries = ("engineer", "backend engineer", "backend", "backend services")
    assert sources[1].queries == sources[3].queries == queries
    assert sources[KINDS.index("telegram")].role_keywords == ("backend engineer",)
    assert sources[KINDS.index("directory")].url == AIR_URL
    assert sources[KINDS.index("design_feed")].profile.role_keywords == ("backend engineer",)
    templates = search_examples()["items"]
    qa = build_personal_sources(rows, SearchSpec.model_validate(templates["qa"]).runtime())
    assert "sdet" in qa[KINDS.index("telegram")].role_keywords
    assert build_personal_sources([], spec().runtime()) == []
    assert build_personal_sources(rows, spec().runtime())[1].queries == (
        "backend engineer",
        "backend",
        "backend services",
    )
    assert universal_profile(templates["developer"]) == templates["developer"]


def test_aggregators_prioritize_user_titles_and_keep_skills_local():
    explicit = [f"explicit query {index}" for index in range(8)]
    original = SearchSpec(role_keywords=["manual qa"], source_queries=explicit)
    expanded = original.model_copy(
        update={"role_keywords": ["manual qa", "data analyst"], "skill_keywords": ["python"]}
    )
    assert source_queries(original.runtime()) == (*explicit, "manual qa", "qa")
    assert source_queries(expanded.runtime()) == (*explicit, "manual qa", "data analyst")


def test_aggregators_use_free_queries_for_specific_qa_skills_once():
    profile = SearchSpec(
        role_keywords=["manual qa"],
        source_queries=["swagger"],
        skill_keywords=[
            "Swagger UI",
            "регрессионное тестирование",
            "regression tests",
            "Python",
            "DevTools",
            "Cypress",
        ],
    )
    assert source_queries(profile.runtime()) == (
        "swagger",
        "manual qa",
        "qa",
        "tester",
        "software testing",
        "quality assurance",
        "тестировщик",
        "regression testing",
        "devtools",
    )
    full_budget = profile.model_copy(update={"source_queries": [f"source {i}" for i in range(8)]})
    assert source_queries(full_budget.runtime()) == (*full_budget.source_queries, "manual qa", "qa")


def test_non_qa_skill_queries_use_the_shared_budget_without_sending_custom_skills():
    profile = SearchSpec(
        role_keywords=["product manager"],
        source_queries=["digital products"],
        skill_keywords=[
            "spectral topology mapping",
            "дослідження продукту",
            "product discovery",
            "дизайн системы",
            "ReactJS",
        ],
    ).runtime()
    expected = ("digital products", "product manager", "product discovery", "design systems")
    rows = [{"kind": kind, "enabled": True, "config": {}} for kind in ("himalayas", "remote_com")]
    assert source_queries(profile) == expected
    assert [source.queries for source in build_personal_sources(rows, profile)] == [expected] * 2
    crowded = replace(profile, source_queries=tuple(f"custom query {index}" for index in range(8)))
    assert source_queries(crowded) == (
        *crowded.source_queries,
        "product manager",
        "product discovery",
    )


def test_preferences_api_round_trips_it_roles_and_skills_outside_the_catalog(api_world):
    _, member, _, _, _ = api_world
    roles = ["Product Manager", "Cognitive Infrastructure Cartographer"]
    skills = ["Product Discovery", "spectral topology mapping"]
    response = member.put(
        "/api/search-profile",
        json={
            "expected_version": 0,
            "profile": {"role_keywords": roles, "skill_keywords": skills},
        },
    )
    assert response.status_code == 200
    saved = member.get("/api/search-settings").json()["search_profile"]["profile"]
    assert saved["role_keywords"] == [role.lower() for role in roles]
    assert saved["skill_keywords"] == [skill.lower() for skill in skills]
    assert saved["qa_title_fallback"] is False


@pytest.mark.parametrize(
    "case", [c for c in BASELINE["cases"] if c["profile"] == "qa"], ids=lambda c: c["id"]
)
def test_explicit_qa_preset_preserves_owner_baseline(case):
    profile = SearchSpec.model_validate(universal_profile(asdict(baseline_profile("qa")))).runtime()
    result = match_job(baseline_job(case), profile)
    assert result.accepted == case["baseline"]["accepted"]


def test_profession_junior_and_workplace_are_personal_choices():
    job = vacancy()
    assert match_job(job, spec().runtime()).accepted
    assert not match_job(job, spec(exclude_entry_level=True).runtime()).accepted
    assert not match_job(vacancy(title="Senior QA Engineer"), spec().runtime()).accepted
    assert match_job(
        vacancy(title="Senior QA Engineer"), spec(qa_title_fallback=True).runtime()
    ).accepted
    hybrid = vacancy(location="Berlin, Germany", remote=False, workplace_type="hybrid")
    assert not match_job(hybrid, spec().runtime()).accepted
    profile = spec(workplace_types=["hybrid"], hybrid_locations=["berlin"]).runtime()
    assert match_job(hybrid, profile).accepted
    assert not match_job(replace(hybrid, location="Belgrade"), profile).accepted
    assert match_job(
        replace(hybrid, workplace_type="on-site"), spec(workplace_types=["on-site"]).runtime()
    ).accepted


@pytest.mark.parametrize(
    "job,settings,expected",
    [
        (
            {"description": "Remote worldwide except Germany."},
            {"candidate_locations": ["germany"]},
            False,
        ),
        ({"description": "Germany is not supported."}, {"candidate_locations": ["germany"]}, False),
        ({"excluded_locations": ("Germany",)}, {"candidate_locations": ["germany"]}, False),
        (
            {"location_restrictions": ("United States",)},
            {"candidate_locations": ["germany"]},
            False,
        ),
        (
            {"location_restrictions": ("Europe",)},
            {"candidate_locations": ["germany"], "allowed_locations": ["europe"]},
            True,
        ),
        (
            {"description": "Candidates must reside in Germany."},
            {"candidate_locations": ["serbia"], "allowed_locations": ["europe"]},
            False,
        ),
        ({"location": "India"}, {"allowed_locations": ["europe"]}, True),
        ({"location": "India"}, {"allowed_locations": ["india"]}, True),
        ({"location": "United States"}, {"blocked_locations": ["united states"]}, False),
        (
            {"location": "Worldwide", "description": "US-based team."},
            {"allowed_locations": ["worldwide"], "blocked_locations": ["us"]},
            True,
        ),
        (
            {"location": "Remote", "description": "No details."},
            {"allowed_locations": ["europe"]},
            True,
        ),
        (
            {"location": "Remote", "description": "No details."},
            {"allowed_locations": ["europe"], "allow_unknown_remote_location": True},
            True,
        ),
    ],
)
def test_universal_geography_uses_full_restrictions(job, settings, expected):
    assert match_job(vacancy(**job), spec(**settings).runtime()).accepted is expected


@pytest.mark.parametrize(
    "data,expected",
    [
        ({"workplace_type": "office"}, "on-site"),
        ({"workplace_type": "onsite"}, "on-site"),
        ({"workplace_type": "", "description": "Hybrid role"}, "hybrid"),
        ({"workplace_type": "", "remote": None, "description": "Fully remote role"}, "remote"),
        ({"workplace_type": "", "remote": None, "location": "Remote"}, "remote"),
        ({"workplace_type": "", "remote": False, "location": "Berlin"}, "on-site"),
        (
            {
                "workplace_type": "",
                "remote": None,
                "location": "Berlin",
                "description": "Office work",
            },
            "on-site",
        ),
        ({"workplace_type": "", "remote": None, "location": "Not specified"}, "unknown"),
    ],
)
def test_workplace_inference(data, expected):
    assert workplace(vacancy(**data)) == expected


def test_pg_preferences_history_ownership_and_compare_and_swap(pg_store):
    other = personal_store(pg_store.database, "another")
    assert (
        pg_store.preferences()
        == other.preferences()
        == {
            "search_profile": {
                "version": 0,
                "generation": 0,
                "editor_version": 0,
                "configured": False,
                "profile": None,
            },
            "sources": {"version": 0, "items": []},
        }
    )
    for action in [
        lambda: pg_store.search_configuration(),
        lambda: pg_store.save_search_profile(spec(), 1),
    ]:
        with pytest.raises(StoreError) as error:
            action()
        assert error.value.status == 409
    saved = pg_store.save_search_profile(spec(), 0)
    assert saved["version"] == 1
    with pytest.raises(StoreError):
        pg_store.search_configuration()
    source = pg_store.add_source(SourceSpec(kind="lever", config={"token": "company"}))
    assert pg_store.search_configuration()[0].role_keywords == ("backend engineer",)
    assert source["version"] == 1
    assert pg_store.update_source(source["id"], 1, enabled=False)["version"] == 2
    with pytest.raises(StoreError):
        pg_store.update_source(source["id"], 1, enabled=True)
    pg_store.update_source(source["id"], 2, config={"token": "renamed", "region": "eu"})
    for action in [
        lambda: other.update_source(source["id"], 3),
        lambda: other.delete_source(source["id"], 3),
        lambda: other.source_history(source["id"]),
    ]:
        with pytest.raises(StoreError) as error:
            action()
        assert error.value.status == 404
    pg_store.save_search_profile(spec(workplace_types=["hybrid"]), 1)
    history = pg_store.search_profile_history()
    assert [r["version"] for r in history] == [1, 2]
    assert [r["active"] for r in history] == [False, True]
    pg_store.delete_source(source["id"], 3)
    history = pg_store.source_history(source["id"])
    assert [r["version"] for r in history] == [1, 2, 3, 4]
    assert history[-1]["deleted"] and history[0]["payload"]["config"]["token"] == "company"
    assert other.search_profile_history() == [] and not other.preferences()["sources"]["items"]


def test_pg_recommended_sources_are_idempotent_and_do_not_enable_existing_sources(pg_store):
    board = pg_store.add_source(SourceSpec(kind="ashby", config={"token": "mine"}))
    disabled = pg_store.add_source(SourceSpec(kind="remotive", enabled=False))
    recommended = [SourceSpec(kind=kind) for kind in AGGREGATORS]
    assert len(pg_store.add_source_set(recommended)["items"]) == 4
    state = pg_store.preferences()
    assert len(state["sources"]["items"]) == 6
    assert (
        next(r for r in state["sources"]["items"] if r["id"] == disabled["id"])["enabled"] is False
    )
    assert (
        next(r for r in state["sources"]["items"] if r["id"] == board["id"])["config"]["token"]
        == "mine"
    )
    assert pg_store.add_source_set(recommended)["items"] == []
    assert pg_store.preferences()["sources"]["version"] == 3
    assert not pg_store.preferences()["search_profile"]["configured"]
    with pytest.raises(StoreError):
        pg_store.add_source(SourceSpec(kind="ashby", config={"token": "MINE"}))
    assert (
        PostgresStore(pg_store.database, pg_store.user_id).preferences()["sources"]["items"][0][
            "enabled"
        ]
        is not None
    )


def test_parallel_profile_and_source_edits_have_one_winner(pg_store):
    source = pg_store.add_source(SourceSpec(kind="remotive"))

    def save(index):
        try:
            pg_store.save_search_profile(spec(min_score=index), 0)
            return 200
        except StoreError as error:
            return error.status

    def toggle(index):
        try:
            pg_store.update_source(source["id"], 1, enabled=bool(index))
            return 200
        except StoreError as error:
            return error.status

    with ThreadPoolExecutor(max_workers=4) as pool:
        assert sorted(pool.map(save, range(4))) == [200, 409, 409, 409]
        assert sorted(pool.map(toggle, range(4))) == [200, 409, 409, 409]


def test_imported_settings_remain_editable_with_original_history(pg_store):
    original_profile = asdict(SearchProfile())
    del original_profile["working_languages"]
    with pg_store.write() as connection:
        connection.execute(
            s.search_profiles.insert().values(
                id="old-profile",
                user_id=pg_store.user_id,
                version=1,
                active=True,
                payload=original_profile,
            )
        )
        connection.execute(s.source_definitions.insert().values(kind="lever", payload={}))
        connection.execute(
            s.user_sources.insert().values(
                id="old-source",
                user_id=pg_store.user_id,
                kind="lever",
                enabled=True,
                version=1,
                payload={"kind": "lever", "name": "Old", "token": "old", "tags": []},
            )
        )
    active_profile = pg_store.preferences()["search_profile"]["profile"]
    assert active_profile["qa_title_fallback"] and active_profile["working_languages"] == []
    assert len(pg_store.source_history("old-source")) == 1
    pg_store.update_source("old-source", 1, enabled=False)
    assert len(pg_store.source_history("old-source")) == 2
    pg_store.save_search_profile(spec(), 1)
    history = pg_store.search_profile_history()
    assert history[0]["profile"]["matching_mode"] == "legacy"
    assert "working_languages" not in history[0]["profile"]


def test_preferences_api_isolated_and_validated(api_world):
    admin, other, app, admin_id, _ = api_world
    assert other.get("/api/search-settings").json()["sources"]["items"] == []
    assert other.post("/api/search-runs").status_code == 409
    assert {item["kind"] for item in other.get("/api/source-types").json()["items"]} == set(KINDS)
    catalog = other.get("/api/search-presets").json()
    assert len(catalog["items"]) == 14
    assert {"qa", "developer", "designer", "manual_qa", "qa_automation", "frontend"} <= set(
        catalog["items"]
    )
    assert catalog["items"].keys() == catalog["labels"].keys()
    assert len(set(catalog["labels"].values())) == len(catalog["items"])
    for profile in catalog["items"].values():
        template = SearchSpec.model_validate(profile)
        assert len(template.role_keywords) >= 4 and template.source_queries
        assert template.focus_qa_keywords and template.skill_keywords
        assert not template.candidate_locations and not template.excluded_title_keywords
        assert not template.working_languages and not template.exclude_entry_level
        assert profile["min_cv_score"] == 4 and "min_score" not in profile
    assert "playwright" in catalog["items"]["qa_automation"]["skill_keywords"]
    assert "figma" in catalog["items"]["designer"]["skill_keywords"]
    assert not other.get("/api/search-profile/history").json()["items"]
    assert (
        other.put(
            "/api/search-profile", json={"expected_version": 0, "profile": spec().model_dump()}
        ).status_code
        == 200
    )
    source = other.post("/api/sources", json={"kind": "lever", "config": {"token": "mine"}}).json()
    path = "/api/sources/" + source["id"]
    assert other.post("/api/search-runs").status_code == 202
    assert admin.get(path + "/history").status_code == 404
    assert admin.patch(path, json={"expected_version": 1, "enabled": False}).status_code == 404
    assert admin.request("DELETE", path, json={"expected_version": 1}).status_code in {404, 422}
    assert other.patch(path, json={"expected_version": 1, "enabled": False}).status_code == 200
    assert other.patch(path, json={"expected_version": 1, "enabled": True}).status_code == 409
    assert (
        other.put(
            "/api/search-profile", json={"expected_version": 0, "profile": spec().model_dump()}
        ).status_code
        == 409
    )
    assert len(other.get("/api/search-profile/history").json()["items"]) == 1
    assert admin.get("/api/search-profile").json()["configured"] is False
    for body in (
        {"kind": "lever", "config": {"token": "https://127.0.0.1"}},
        {"kind": "telegram", "config": {"handle": "\ud800"}},
        {"kind": "remotive", "enabled": "true"},
        {"kind": "remotive", "user_id": admin_id},
        {"kind": "custom"},
    ):
        assert (
            other.post(
                "/api/sources",
                content=json.dumps(body),
                headers={"content-type": "application/json"},
            ).status_code
            == 422
        )
    assert (
        other.put(
            "/api/search-profile",
            content=json.dumps({"expected_version": 1, "profile": {"role_keywords": ["\ud800"]}}),
            headers={"content-type": "application/json"},
        ).status_code
        == 422
    )
    preset = other.get("/api/search-presets").json()["items"]["qa"]
    assert not preset["candidate_locations"]
    assert other.get("/api/search-settings").json()["search_profile"]["version"] == 1
    assert len(other.get("/api/sources").json()["items"]) == 1
    assert other.request("DELETE", path, json={"expected_version": 2}).status_code == 204
    assert other.get(path + "/history").json()["items"][-1]["deleted"]


def test_saved_legacy_threshold_is_projected_without_rewriting_the_revision(api_world):
    _, member, app, _, owner_id = api_world
    legacy = {"role_keywords": ["backend engineer"], "require_remote": True, "min_score": 75}
    engine = app.state.database.engine
    with engine.begin() as connection:
        connection.execute(
            s.search_profiles.insert().values(
                id="legacy-search-threshold",
                user_id=owner_id,
                version=1,
                active=True,
                payload=legacy,
            )
        )

    path = "/api/search-profile"
    current = member.get(path).json()
    assert current["version"] == 1 and current["profile"]["min_cv_score"] == 8
    assert "min_score" not in current["profile"]
    for projection in ("history", "versions"):
        [revision] = member.get(f"{path}/{projection}").json()["items"]
        assert revision["profile"] == {
            "role_keywords": ["backend engineer"],
            "require_remote": True,
            "min_cv_score": 8,
        }
        assert revision["editable_profile"]["min_cv_score"] == 8

    updated = member.put(
        path,
        json={
            "expected_version": 1,
            "profile": {**current["profile"], "min_cv_score": 6},
        },
    )
    assert updated.status_code == 200
    assert updated.json()["profile"]["min_cv_score"] == 6
    with engine.connect() as connection:
        [old, new] = connection.execute(
            s.search_profiles.select()
            .where(s.search_profiles.c.user_id == owner_id)
            .order_by(s.search_profiles.c.version)
        ).mappings()
    assert old["payload"] == legacy
    assert new["payload"]["min_cv_score"] == 6 and "min_score" not in new["payload"]


def test_working_language_profile_api_defaults_validates_and_versions(api_world):
    admin, member, _, _, _ = api_world
    path = "/api/search-profile"
    previous_profile = {"role_keywords": ["backend engineer"]}
    first = member.put(path, json={"expected_version": 0, "profile": previous_profile})
    assert first.status_code == 200 and first.json()["profile"]["working_languages"] == []

    def revise(languages):
        return member.put(
            path,
            json={
                "expected_version": 1,
                "profile": {**previous_profile, "working_languages": languages},
            },
        )

    assert revise(["fr"]).status_code == 422
    saved = revise(["ru", "en", "uk"])
    assert saved.status_code == 200
    assert member.get(path).json()["profile"]["working_languages"] == ["en", "ru", "uk"]
    assert admin.get(path).json()["profile"] is None
    history = member.get(path + "/history").json()["items"]
    assert [item["profile"]["working_languages"] for item in history] == [[], ["en", "ru", "uk"]]


def test_search_profile_api_saves_the_expanded_skill_list_and_rejects_overflow(api_world):
    _, member, _, _, _ = api_world
    path = "/api/search-profile"
    skills = [f"QA skill {index}" for index in range(199)] + ["Swagger"]
    profile = {"role_keywords": ["manual qa"], "skill_keywords": skills}
    saved = member.put(path, json={"expected_version": 0, "profile": profile})
    assert saved.status_code == 200
    expected = [skill.lower() for skill in skills]
    assert saved.json()["profile"]["skill_keywords"] == expected
    rejected = member.put(
        path,
        json={
            "expected_version": 1,
            "profile": {**profile, "skill_keywords": [*skills, "DevTools"]},
        },
    )
    assert rejected.status_code == 422
    assert rejected.json()["fields"]["skill_keywords"] == "Максимум 200 значений."
    stored = member.get(path).json()
    assert stored["version"] == 1 and stored["profile"]["skill_keywords"] == expected
    assert "swagger" in SearchSpec.model_validate(stored["profile"]).runtime().skill_keywords


def test_source_check_api_never_publishes_and_marks_concurrent_edits_stale(api_world):
    admin, other, app, _, member_id = api_world
    source = other.post("/api/sources", json={"kind": "remotive"}).json()
    path = "/api/sources/" + source["id"]
    calls = []

    def response(request):
        calls.append(request)
        if len(calls) == 1:
            PostgresStore(app.state.database, member_id).update_source(
                source["id"], 1, enabled=False
            )
        return httpx.Response(200, json={"jobs": [{"title": "Backend Engineer"}]})

    from qa_job_bot.source_http import SourceClient

    app.state.source_client_factory = lambda **kwargs: SourceClient(
        transport=httpx.MockTransport(response), **kwargs
    )
    assert admin.post(path + "/check", json={"expected_version": 1}).status_code == 404
    result = other.post(path + "/check", json={"expected_version": 1})
    assert result.status_code == 200 and result.json()["stale"] and result.json()["items"] == 1
    assert len(calls) == 1 and other.get("/api/jobs").json()["total"] == 0
    assert other.post(path + "/check", json={"expected_version": 1}).status_code == 409
    for _ in range(4):
        assert other.post(path + "/check", json={"expected_version": 2}).status_code == 200
    assert other.post(path + "/check", json={"expected_version": 2}).status_code == 429


async def test_worker_uses_profile_pinned_when_each_search_is_enqueued(pg_store, tmp_path):
    from qa_job_bot.search_pipeline import SourceBatch
    from qa_job_bot.web_security import WebSettings

    template = SearchSpec.model_validate(search_examples()["items"]["developer"])
    pg_store.save_search_profile(template, 0)
    pg_store.add_source_set([SourceSpec(kind=kind) for kind in AGGREGATORS])
    search, interval = build_search(pg_store)
    assert search.profile.role_keywords == tuple(template.role_keywords) and interval > 0
    built = []

    async def fetch(inputs):
        built.append(tuple(inputs["profile"]["role_keywords"]))
        return [
            SourceBatch(source, [], "2026-11-11T00:00:00+00:00") for source in inputs["sources"]
        ]

    pipeline = type("Pipeline", (), {"fetch": AsyncMock(side_effect=fetch)})()
    worker = Worker(pg_store, WebSettings(tmp_path), search_pipeline=pipeline)
    first = pg_store.enqueue_search("first")
    pg_store.save_search_profile(SearchSpec(role_keywords=["designer"]), 1)
    assert await worker.once()
    assert pg_store.search_run(first["id"])["published"] is False
    second = pg_store.enqueue_search("second")
    assert await worker.once()
    assert pg_store.search_run(second["id"])["published"] is True
    assert built == [tuple(template.role_keywords), ("designer",)]


def test_upgrade_four_backfills_existing_sources_without_changing_configuration(pg_store):
    from alembic import command
    from sqlalchemy import select

    source = pg_store.add_source(SourceSpec(kind="remotive", enabled=False))
    with pg_store.database.engine.begin() as connection:
        command.downgrade(pg_store.database.migration_config(connection), "0003_accounts")
    pg_store.database.migrate()
    assert pg_store.preferences()["sources"]["items"][0] == source
    with pg_store.read() as connection:
        rows = connection.execute(select(s.source_versions)).mappings().all()
    assert len(rows) == 1 and rows[0]["source_id"] == source["id"]
    assert rows[0]["payload"] == {"kind": "remotive", "enabled": False, "config": {}}


async def test_personal_search_pipeline_preserves_profession_and_ownership(pg_store, monkeypatch):
    from qa_job_bot.service import JobSearchService
    from qa_job_bot.source_http import SourceClient

    other = personal_store(pg_store.database, "designer")
    pg_store.save_search_profile(spec(), 0)
    other.save_search_profile(SearchSpec(role_keywords=["product designer"]), 0)
    for store in (pg_store, other):
        store.add_source(SourceSpec(kind="remotive"))
    requests = []

    def response(request):
        requests.append(request)
        return httpx.Response(
            200,
            json={
                "jobs": [
                    {
                        "id": role,
                        "title": role,
                        "candidate_required_location": "Worldwide",
                        "company_name": "Acme",
                        "description": "Python product development.",
                        "url": "https://example.test/" + str(index),
                    }
                    for index, role in enumerate(
                        ["Junior Backend Engineer", "Product Designer", "QA Engineer"]
                    )
                ]
            },
        )

    def client(**kwargs):
        return SourceClient(transport=httpx.MockTransport(response), **kwargs)

    monkeypatch.setattr("qa_job_bot.service.SourceClient", client)
    for store, title in [(pg_store, "Junior Backend Engineer"), (other, "Product Designer")]:
        search, _ = build_search(store)
        report = await search.refresh()
        assert [job.title for job in report.jobs] == [title] and not report.errors
        store.publish_search(report.jobs, [])
        assert store.list_jobs("active", 1)["items"][0]["title"] == title
    assert len(requests) == 2
    assert pg_store.list_jobs("active", 1)["items"][0]["title"] == "Junior Backend Engineer"
    assert isinstance(build_search(pg_store)[0], JobSearchService)


def test_sources_reject_bad_edits_without_history_changes_and_profile_uses_api_versions(api_world):
    admin, member, app, _, member_id = api_world
    added = member.post(
        "/api/sources", json={"kind": "lever", "config": {"token": "company"}}
    ).json()
    path = "/api/sources/" + added["id"]
    assert (
        member.patch(path, json={"expected_version": 1, "config": {"token": "../bad"}}).status_code
        == 422
    )
    assert len(member.get(path + "/history").json()["items"]) == 1
    presets = member.get("/api/search-presets").json()["items"]
    first = member.put(
        "/api/search-profile", json={"expected_version": 0, "profile": presets["designer"]}
    )
    assert first.status_code == 200
    stale = member.put(
        "/api/search-profile", json={"expected_version": 0, "profile": presets["developer"]}
    )
    assert stale.status_code == 409
    assert member.get("/api/search-profile").json()["version"] == 1
    store = PostgresStore(app.state.database, member_id)
    with store.write() as connection:
        connection.execute(
            s.user_sources.update()
            .where(s.user_sources.c.id == added["id"])
            .values(payload={"token": "../legacy"})
        )
    assert store.preferences()["sources"]["items"][0]["valid"] is False
    with pytest.raises(StoreError):
        store.search_configuration()
    assert (
        member.patch(path, json={"expected_version": 1, "config": {"token": "fixed"}}).status_code
        == 200
    )
    assert store.preferences()["sources"]["items"][0]["valid"] is True


def test_telegram_titles_do_not_promote_role_mentions_into_job_titles():
    from qa_job_bot.sources import TelegramChannelSource

    source = TelegramChannelSource("test_channel", ("qa",))
    assert (
        source._title(["Backend Engineer", "Collaborate with QA engineers"]) == "Backend Engineer"
    )
    assert source._title(["We are hiring", "Senior QA Engineer"]) == "Senior QA Engineer"
    assert (
        source._location(["Локация: Сербия", "Work from our office"])
        == "Location · Serbia · Локация: Сербия"
    )


def test_shared_directory_preview_persists_owner_scope_and_checks_the_career_links(api_world):
    admin, other, app, _, _ = api_world
    app.state.source_client_factory = lambda **kwargs: SourceClient(
        transport=httpx.MockTransport(directory_response), **kwargs
    )
    invalid = other.post("/api/sources/resolve", json={"url": "https://airtable.com/appPrivate"})
    assert invalid.status_code == 422
    preview = other.post("/api/sources/import/link", json={"url": AIR_URL})
    assert preview.status_code == 200
    (row,) = preview.json()["items"]
    assert row["status"] == "new"
    imported = other.post("/api/sources/import", json={"items": [row["spec"]]})
    assert imported.status_code == 200
    (source,) = imported.json()["items"]
    assert source["name"] == "Airtable"
    assert source["config"]["url"] == AIR_URL
    assert (
        other.post("/api/sources/import/link", json={"url": AIR_URL}).json()["items"][0]["status"]
        == "duplicate"
    )
    assert admin.post("/api/sources/resolve", json={"url": AIR_URL}).json()["existing"] is None
    check = other.post(
        f"/api/sources/{source['id']}/check", json={"expected_version": source["version"]}
    )
    assert check.status_code == 200
    assert check.json()["items"] == 1
