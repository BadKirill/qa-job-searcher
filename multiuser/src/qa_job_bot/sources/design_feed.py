import asyncio
import re
from contextlib import asynccontextmanager
from dataclasses import replace
from datetime import date

from qa_job_bot.geography import PLACES, preference_covers
from qa_job_bot.matching import (
    neutral_design_title,
    related_design_role,
    role_text,
    skill_evidence,
    universal_role_matches,
    wants_product_design,
)
from qa_job_bot.models import Job, utcnow
from qa_job_bot.posting_details import fetch_posting
from qa_job_bot.source_http import SourceNetworkError
from qa_job_bot.source_links import DESIGN_FEED_ROOT, known_posting_link
from qa_job_bot.sources.base import JobSource, finish_fetch
from qa_job_bot.sources.directory import career_url
from qa_job_bot.utils import parse_datetime

MAX_SHARDS = 32
MAX_ORIGINALS = 40
ORIGINAL_TIMEOUT = 35
PRODUCT_DESIGN_FEED_ROLES = ("product-designer", "ux-ui-designer")
DESIGN_CATEGORIES = ("product designer", "ux ui designer")
SHARD = re.compile(
    r"(?:na|latam|europe|uk|mena|worldwide|other)/"
    r"(?:[A-Z]{2}(?:-[a-z0-9-]{1,64})?|remote|not-stated(?:-[a-z0-9-]{1,64})?)\.json"
)
SCOPE = {
    "WORLDWIDE": "region:world",
    "EUROPE": "region:europe",
    "UK": "country:GB",
    "LATAM": "region:latam",
    "MENA": "region:mena",
}


async def feed_json(client, path):
    response = await client.get(DESIGN_FEED_ROOT + path)
    response.raise_for_status()
    data = response.json()
    if not isinstance(data, dict):
        raise ValueError("invalid_design_feed")
    return data


async def feed_index(client):
    latest = await feed_json(client, "latest.json")
    snapshot = date.fromisoformat(latest["date"])
    index = f"{snapshot}/index.json"
    if latest.get("index") != index:
        raise ValueError("invalid_design_feed_index")
    if not 0 <= (utcnow().date() - snapshot).days <= 3:
        raise SourceNetworkError("design_feed_stale")
    data = await feed_json(client, index)
    if (
        data.get("date") != str(snapshot)
        or type(data.get("jobs")) is not int
        or not 0 <= data["jobs"] <= 100_000
        or not isinstance(data.get("files"), list)
        or len(data["files"]) > 500
    ):
        raise ValueError("invalid_design_feed")
    return str(snapshot), data


def shard_priority(shard, places):
    path = shard["path"]
    if not SHARD.fullmatch(path):
        raise ValueError("invalid_design_feed_shard")
    if shard.get("remote") is True:
        region = shard.get("region")
        if region == "WORLDWIDE":
            return 0
        if not places:
            return 1
        if region == "NA":
            return (
                1
                if any(
                    preference_covers(country, place)
                    for country in ("country:US", "country:CA")
                    for place in places
                )
                else 3
            )
        scope = SCOPE.get(region)
        return (
            1
            if scope and any(scope == place or preference_covers(scope, place) for place in places)
            else 3
        )
    country = f"country:{shard.get('country')}"
    if country in PLACES:
        return (
            2
            if not places
            or any(
                preference_covers(place, country) or preference_covers(country, place)
                for place in places
            )
            else 3
        )
    return 3


async def shard_jobs(client, path):
    data = await feed_json(client, path)
    jobs = data.get("jobs")
    if not isinstance(jobs, list) or len(jobs) > 150:
        raise ValueError("invalid_design_feed_rows")
    return jobs


def candidate_job(row, profile):
    if not isinstance(row, dict) or not all(
        isinstance(row.get(field), str) and 0 < len(row[field]) <= limit and row[field].strip()
        for field, limit in (("title", 240), ("company", 240), ("url", 2048))
    ):
        return None
    link = known_posting_link(row["url"])
    url = link.url if link else career_url(row["url"])
    if not url or not link and row.get("role") not in PRODUCT_DESIGN_FEED_ROLES:
        return None
    published = row.get("publishedAt")
    mode = row.get("workMode")
    skills = row.get("skills")
    category = row.get("role")
    tags = (
        [DESIGN_CATEGORIES[PRODUCT_DESIGN_FEED_ROLES.index(category)]]
        if (category in PRODUCT_DESIGN_FEED_ROLES)
        else []
    )
    if isinstance(skills, list):
        tags.extend(
            skill for skill in skills[:20] if isinstance(skill, str) and 0 < len(skill) <= 100
        )
    job = Job(
        source=DesignFeedSource.name,
        source_id=url,
        title=row["title"],
        company=row["company"],
        location=row["place"][:240] if isinstance(row.get("place"), str) else "",
        url=url,
        published_at=parse_datetime(published) if isinstance(published, str) else None,
        workplace_type=mode if mode in ("remote", "hybrid", "on-site") else "",
        description_quality="missing",
        tags=tuple(tags) if link is None else (),
    )
    if (
        universal_role_matches(job, job.title.casefold(), profile)
        or related_design_role(job, profile)
        or skill_evidence(replace(job, tags=tuple(tags)), profile.skill_keywords)
        or (
            row.get("role") in (*PRODUCT_DESIGN_FEED_ROLES, None)
            and wants_product_design(profile)
            and neutral_design_title(role_text(job.title))
        )
    ):
        return job
    return None


def original_job(candidate, original):
    company = original["company"]
    board = known_posting_link(candidate.url).board
    return replace(
        candidate,
        title=original["title"],
        company=candidate.company if company == board else company,
        location=original["location"] or candidate.location,
        description=original["description"],
        description_quality=original["description_quality"],
        workplace_type=original["workplace_type"],
    )


class DesignFeedSource(JobSource):
    name = "Дизайн и UX · Stapply"

    def __init__(self, profile):
        self.profile = profile
        self.snapshot_date = None
        self.closed_urls = set()

    async def fetch(self, client):
        self.snapshot_date, index = await feed_index(client)
        places_by_mode = {
            "remote": self.profile.remote_place_ids,
            "hybrid": self.profile.hybrid_place_ids,
            "on-site": self.profile.office_place_ids,
        }
        active_scopes = [places_by_mode[mode] for mode in self.profile.workplace_types]
        places = (
            tuple(place for scope in active_scopes for place in (scope or ()))
            if all(active_scopes)
            else ()
        )
        files = []
        for shard in index["files"]:
            priority = shard_priority(shard, places)
            if priority < 3:
                files.append((priority, shard["path"]))
        paths = [path for _, path in sorted(set(files))[:MAX_SHARDS]]
        batches = await asyncio.gather(
            *(shard_jobs(client, f"{self.snapshot_date}/{path}") for path in paths),
            return_exceptions=True,
        )
        failures = [batch for batch in batches if isinstance(batch, Exception)]
        candidates = {}
        for batch in batches:
            if isinstance(batch, list):
                for row in batch:
                    if job := candidate_job(row, self.profile):
                        candidates.setdefault(job.url, job)
        jobs = {}

        @asynccontextmanager
        async def shared_client():
            yield client

        slots = asyncio.Semaphore(4)

        async def fetch_original(candidate):
            async with slots:
                return candidate, await fetch_posting(candidate.url, shared_client)

        originals = sorted(
            (job for job in candidates.values() if known_posting_link(job.url)),
            key=lambda job: job.published_at.isoformat() if job.published_at else "",
            reverse=True,
        )
        ordered = originals[:MAX_ORIGINALS]
        try:
            async with asyncio.timeout(ORIGINAL_TIMEOUT), asyncio.TaskGroup() as group:
                tasks = [group.create_task(fetch_original(candidate)) for candidate in ordered]
                for task in asyncio.as_completed(tasks):
                    candidate, result = await task
                    if result.status == "closed":
                        self.closed_urls.add(candidate.url)
                    elif result.job and result.job["description_quality"] == "full":
                        jobs[candidate.url] = original_job(candidate, result.job)
                    elif result.status == "unconfirmed":
                        failures.append(SourceNetworkError("design_feed_originals"))
        except TimeoutError:
            failures.append(SourceNetworkError("design_feed_originals"))
        available = [jobs[candidate.url] for candidate in ordered if candidate.url in jobs]
        available.extend(
            candidate
            for url, candidate in candidates.items()
            if url not in jobs and url not in self.closed_urls and not known_posting_link(url)
        )
        return finish_fetch(available, failures)
