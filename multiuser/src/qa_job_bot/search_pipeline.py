import asyncio
import copy
from dataclasses import dataclass, replace
from datetime import datetime

from qa_job_bot.matching import match_job
from qa_job_bot.models import Job, MatchResult, utcnow
from qa_job_bot.search_models import SearchSpec
from qa_job_bot.source_catalog import build_personal_sources
from qa_job_bot.source_http import (
    MAX_BOARD_RESPONSE,
    MAX_RESPONSE,
    MAX_RUN_SOURCES,
    RunBudget,
    SourceClient,
    SourceNetworkError,
    source_error_code,
)
from qa_job_bot.sources.base import PartialSourceError
from qa_job_bot.sources.design_feed import MAX_ORIGINALS, MAX_SHARDS, DesignFeedSource
from qa_job_bot.sources.telegram_channel import is_telegram_vacancy
from qa_job_bot.web_store import digest

ADAPTER_VERSION = 2
SOURCE_REQUEST_LIMITS = {
    "remote_com": 1024,
    "directory": 1024,
    "design_feed": 2 + MAX_SHARDS + MAX_ORIGINALS,
}


def source_key(source, queries=None):
    config = {key: value for key, value in source["config"].items() if key not in {"name", "tags"}}
    return digest(
        {
            "adapter": source["kind"],
            "version": ADAPTER_VERSION,
            "config": config,
            **({"queries": queries} if queries is not None else {}),
        }
    )


def load_job(data):
    values = {key: value for key, value in data.items() if key in Job.__dataclass_fields__}
    for name in ("published_at", "updated_at"):
        values[name] = datetime.fromisoformat(values[name]) if values.get(name) else None
    return Job(**values)


def normalize_public_job(job):
    data = replace(
        job, score=0, match_reasons=[], location_status="unknown", resolved_fingerprint=None
    )
    values = [
        data.source,
        data.source_id,
        data.title,
        data.company,
        data.location,
        data.url,
        data.original_url,
        data.description,
        data.workplace_type,
        data.employment_type,
        data.salary,
        *data.tags,
        *data.location_restrictions,
        *data.excluded_locations,
    ]
    for value in values:
        if not isinstance(value, str) or "\0" in value:
            raise ValueError("invalid_source_text")
        value.encode("utf-8")
    return data


@dataclass
class SourceBatch:
    source: dict
    jobs: list[Job]
    fetched_at: str
    error: str | None = None
    snapshot_date: str | None = None
    closed_urls: frozenset[str] = frozenset()


class PersonalSearchPipeline:
    def __init__(self, client_factory=None, timeout=25):
        self.client_factory = client_factory
        self.timeout = timeout

    async def fetch(self, inputs):
        profile = SearchSpec.model_validate(inputs["profile"]).runtime()
        if len(inputs["sources"]) > MAX_RUN_SOURCES:
            raise SourceNetworkError("source_limit")
        factory = self.client_factory
        if factory is None:

            def factory():
                return SourceClient(timeout=self.timeout)

        budget, slots = RunBudget(), asyncio.Semaphore(4)

        async def collect(source):
            async with slots, factory() as client:
                bind = getattr(client, "bind_budget", None)
                if bind is not None:
                    bind(
                        budget,
                        SOURCE_REQUEST_LIMITS.get(source["kind"], 16),
                        MAX_BOARD_RESPONSE if source["kind"] == "greenhouse" else MAX_RESPONSE,
                    )
                public = copy.deepcopy(source)
                public["config"].pop("tags", None)
                if "token" in public["config"]:
                    public["config"]["name"] = public["config"]["token"]
                public_profile = (
                    replace(profile, role_keywords=(), qa_title_fallback=False)
                    if source["kind"] == "telegram"
                    else profile
                )
                adapter = build_personal_sources([public], public_profile)[0]
                try:
                    failure = None
                    raw = await adapter.fetch(client)
                except PartialSourceError as error:
                    raw, failure = error.jobs, source_error_code(error.cause)
                except Exception as error:
                    raw, failure = [], source_error_code(error)
                try:
                    jobs = [normalize_public_job(job) for job in raw]
                except ValueError as error:
                    jobs, failure = [], source_error_code(error)
                batch = SourceBatch(source, jobs, utcnow().isoformat(), failure)
                if isinstance(adapter, DesignFeedSource):
                    batch.snapshot_date = adapter.snapshot_date
                    batch.closed_urls = frozenset(adapter.closed_urls)
                return batch

        return await asyncio.gather(*(collect(source) for source in inputs["sources"]))


def personal_match(job, source, profile, *, day=None):
    if source["kind"] == "telegram" and not is_telegram_vacancy(
        job.title, job.description, job.original_url
    ):
        return MatchResult(False, 0, [], "unknown", rejection="not_vacancy")
    local = replace(job, tags=(*job.tags, *source["config"].get("tags", [])))
    return match_job(local, profile, day=day)
