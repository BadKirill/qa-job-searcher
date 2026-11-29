from __future__ import annotations

import httpx

from qa_job_bot.config import Board
from qa_job_bot.models import Job
from qa_job_bot.sources.base import JobSource, finish_fetch
from qa_job_bot.utils import html_to_text, parse_datetime
from qa_job_bot.workplace import infer_workplace


class GreenhouseSource(JobSource):
    def __init__(self, board: Board) -> None:
        self.board = board
        self.name = f"Greenhouse · {board.name}"

    async def fetch(self, client: httpx.AsyncClient) -> list[Job]:
        url = f"https://boards-api.greenhouse.io/v1/boards/{self.board.token}/jobs"
        response = await client.get(url, params={"content": "true"})
        response.raise_for_status()
        items = response.json().get("jobs", [])
        detail_items = [
            item
            for item in items
            if str(item.get("id", "")).isdecimal() and len(str(item["id"])) <= 30
        ]
        jobs: list[Job] = []
        failures = []
        for item in detail_items:
            if not isinstance(item.get("content"), str):
                failures.append(ValueError("missing_description"))
                continue
            location = str((item.get("location") or {}).get("name") or "Not specified")
            description = html_to_text(item.get("content"))
            workplace_type = infer_workplace(location, description)
            published_at = item.get("first_published")
            updated_at = item.get("updated_at")
            jobs.append(
                Job(
                    source=self.name,
                    source_id=str(item["id"]),
                    title=str(item.get("title") or "Untitled"),
                    company=self.board.name,
                    location=location,
                    url=str(item.get("absolute_url") or ""),
                    description_quality="full",
                    description=description,
                    published_at=parse_datetime(published_at)
                    if isinstance(published_at, str)
                    else None,
                    updated_at=parse_datetime(updated_at) if isinstance(updated_at, str) else None,
                    remote=workplace_type == "remote",
                    workplace_type=workplace_type,
                    tags=self.board.tags,
                )
            )
        return finish_fetch(jobs, failures)
