from __future__ import annotations

from typing import Any

import httpx

from qa_job_bot.models import Job
from qa_job_bot.sources.base import JobSource, collect_responses, finish_fetch
from qa_job_bot.utils import parse_datetime


class HirifySource(JobSource):
    name = "Hirify"
    endpoint = "https://api.hirify.me/api/vacancies"
    pages = (1, 2, 3)

    async def fetch(self, client: httpx.AsyncClient) -> list[Job]:
        responses, failures = await collect_responses(
            [
                client.get(
                    self.endpoint,
                    params={
                        "page": page,
                    },
                )
                for page in self.pages
            ]
        )
        jobs: dict[str, Job] = {}
        for response in responses:
            try:
                data = response.json()
            except ValueError as error:
                failures.append(error)
                continue
            for item in data.get("data", []):
                if item.get("is_scam") or item.get("is_potential_scam"):
                    continue
                source_id = str(item.get("id") or item.get("slug") or "")
                if not source_id:
                    continue
                formats = [str(value).casefold() for value in item.get("work_format") or []]
                workplace = "remote" if "remote" in formats else formats[0] if formats else ""
                slug = str(item.get("slug") or source_id)
                tags = tuple(
                    str(tag.get("name") or "") for tag in item.get("tags") or [] if tag.get("name")
                )
                stack = " ".join(str(value) for value in item.get("main_stack") or [])
                description = " ".join(
                    value
                    for value in (
                        str(item.get("description") or item.get("full_description") or ""),
                        str(item.get("tldr") or ""),
                        stack,
                    )
                    if value
                )
                company = str(item.get("company_title") or "")
                if not company or company.startswith("%"):
                    company = "Company hidden"
                location, restrictions = self._location_fields(item)
                jobs[source_id] = Job(
                    source=self.name,
                    source_id=source_id,
                    title=str(item.get("title") or "Untitled"),
                    company=company,
                    location=location,
                    location_restrictions=restrictions,
                    url=f"https://hirify.me/jobs/{slug}",
                    description=description,
                    published_at=parse_datetime(item.get("updated_at") or item.get("created_at")),
                    remote=workplace == "remote",
                    workplace_type=workplace,
                    employment_type=str(item.get("work_type") or ""),
                    salary=self._salary(item.get("salary")),
                    tags=tags,
                )
        return finish_fetch(list(jobs.values()), failures)

    @classmethod
    def _location(cls, item: dict[str, Any]) -> str:
        return cls._location_fields(item)[0]

    @classmethod
    def _location_fields(cls, item: dict[str, Any]) -> tuple[str, tuple[str, ...]]:
        restrictions = item.get("remote_restrictions") or item.get("allowed_locations") or []
        if restrictions:
            values = tuple(cls._display_location(str(value)) for value in restrictions)
            return ", ".join(values), values

        remote_type = str(item.get("remote_type") or "").casefold()
        if remote_type:
            location = cls._display_location(remote_type)
            return location, (location,)

        regions = [
            str(region.get("name_en") or region.get("name") or region.get("code") or "")
            for region in item.get("regions") or []
        ]
        return ", ".join(value for value in regions if value) or "Remote", ()

    @staticmethod
    def _display_location(value: str) -> str:
        aliases = {
            "global": "Worldwide",
            "worldwide": "Worldwide",
            "anywhere": "Anywhere",
            "cis": "CIS",
            "usa": "United States",
            "uk": "United Kingdom",
            "russia": "Russia",
        }
        return aliases.get(value.casefold(), value.replace("_", " ").title())

    @staticmethod
    def _salary(value: dict[str, Any] | None) -> str:
        if not value:
            return ""
        minimum = value.get("min")
        maximum = value.get("max")
        if minimum is None and maximum is None:
            return ""
        low = f"{minimum:,.0f}" if isinstance(minimum, int | float) else "?"
        high = f"{maximum:,.0f}" if isinstance(maximum, int | float) else "?"
        currency = str(value.get("currency") or "")
        period = str(value.get("salary_period") or "")
        return f"{low}–{high} {currency}/{period}".strip("/")
