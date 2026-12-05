from urllib.parse import urlsplit

from qa_job_bot.models import Job
from qa_job_bot.sources.base import JobSource
from qa_job_bot.utils import html_to_text, parse_datetime


def valid_postings(response):
    data = response.json()
    if not isinstance(data, list):
        raise ValueError("invalid_remote_ok_feed")
    for row in data:
        if not isinstance(row, dict) or not all(
            isinstance(row.get(field), str) and row[field].strip()
            for field in ("url", "position", "company")
        ):
            continue
        try:
            url = urlsplit(row["url"])
        except ValueError:
            continue
        if (
            url.scheme == "https"
            and url.netloc.casefold() == "remoteok.com"
            and url.path.startswith("/remote-jobs/")
        ):
            yield row


class RemoteOKSource(JobSource):
    name = "Remote OK"
    endpoint = "https://remoteok.com/api"

    async def fetch(self, client):
        response = await client.get(self.endpoint)
        response.raise_for_status()
        return [
            Job(
                source=self.name,
                source_id=str(row.get("id") or row["url"]),
                title=row["position"],
                company=row["company"],
                location=str(row.get("location") or ""),
                url=row["url"],
                description=html_to_text(str(row.get("description") or "")),
                published_at=parse_datetime(str(row.get("date") or "")),
                remote=True,
                workplace_type="remote",
                tags=tuple(str(tag) for tag in (row.get("tags") or [])),
            )
            for row in valid_postings(response)
        ]
