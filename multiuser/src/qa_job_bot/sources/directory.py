import asyncio
import json
from contextlib import suppress
from hashlib import sha256
from html.parser import HTMLParser
from urllib.parse import parse_qs, urljoin, urlsplit, urlunsplit

from qa_job_bot.config import Board
from qa_job_bot.directory_rows import (
    DIRECTORY_READ_ERRORS,
    MAX_DIRECTORY_ROWS,
    directory_rows,
    require_html,
)
from qa_job_bot.models import Job, utcnow
from qa_job_bot.source_http import CAREER_HOST, SourceNetworkError
from qa_job_bot.source_links import ATS_KINDS, SLUG, SOURCE_HOSTS, directory_link, https_parts
from qa_job_bot.sources.ashby import AshbySource
from qa_job_bot.sources.base import JobSource, PartialSourceError, finish_fetch
from qa_job_bot.sources.greenhouse import GreenhouseSource
from qa_job_bot.sources.lever import LeverSource
from qa_job_bot.utils import html_to_text, parse_datetime
from qa_job_bot.workplace import infer_workplace

ATS_ADAPTERS = {"greenhouse": GreenhouseSource, "lever": LeverSource, "ashby": AshbySource}
SOCIAL_HOSTS = {"linkedin.com", "facebook.com", "instagram.com", "t.me", "youtube.com", "x.com"}
DIRECTORY_DEADLINE = 90
CAREER_DEADLINE = 6
CAREER_SLOTS = 12
ATS_PER_COMPANY = 3


def career_url(value, base=""):
    if not isinstance(value, str) or not value or len(value) > 2048:
        return None
    try:
        parts, _ = https_parts(urljoin(base, value))
    except ValueError:
        return None
    if not CAREER_HOST.fullmatch(parts.hostname):
        return None
    if any(parts.hostname == host or parts.hostname.endswith("." + host) for host in SOCIAL_HOSTS):
        return None
    return urlunsplit(("https", parts.hostname, parts.path or "/", parts.query, ""))


def board_link(url, company):
    parts, path = https_parts(url)
    kind = SOURCE_HOSTS.get(parts.hostname)
    if kind not in ATS_KINDS or not path:
        return None
    token = path[0]
    if kind == "greenhouse" and path[:2] in (["embed", "job_board"], ["embed", "job_app"]):
        token = parse_qs(parts.query).get("for", [""])[0]
    if token != "embed" and SLUG.fullmatch(token):
        region = "eu" if parts.hostname == "jobs.eu.lever.co" else "global"
        return Board(kind, company, token, region)
    return None


class CareerPage(HTMLParser):
    def __init__(self):
        super().__init__()
        self.links = []
        self.postings = []
        self.script = None

    def handle_starttag(self, tag, attrs):
        values = dict(attrs)
        if tag in {"a", "iframe", "script"}:
            link = values.get("href" if tag == "a" else "src")
            if link:
                self.links.append(link)
        if tag == "script" and values.get("type") == "application/ld+json":
            self.script = []

    def handle_data(self, data):
        if self.script is not None:
            self.script.append(data)

    def handle_endtag(self, tag):
        if tag != "script" or self.script is None:
            return
        with suppress(ValueError, RecursionError):
            self.postings.extend(job_postings(json.loads("".join(self.script))))
        self.script = None


def job_postings(data):
    pending = [data]
    while pending:
        item = pending.pop()
        if isinstance(item, list):
            pending.extend(reversed(item))
        elif isinstance(item, dict):
            kind = item.get("@type")
            if kind == "JobPosting" or isinstance(kind, list) and "JobPosting" in kind:
                yield item
            else:
                pending.extend(item.get(key) for key in ("@graph", "itemListElement", "item"))


def text_value(value):
    return value if isinstance(value, str) else ""


def posting_location(item):
    values = []
    for key in ("jobLocation", "applicantLocationRequirements"):
        places = item.get(key)
        for place in places if isinstance(places, list) else [places]:
            if not isinstance(place, dict):
                continue
            address = place.get("address", place)
            if isinstance(address, dict):
                country = address.get("addressCountry")
                if isinstance(country, dict):
                    country = country.get("name")
                location = ", ".join(
                    value
                    for value in (
                        text_value(address.get("addressLocality")),
                        text_value(address.get("addressRegion")),
                        text_value(country),
                    )
                    if value
                )
                if location or isinstance(place.get("name"), str):
                    values.append(location or place["name"])
    return "; ".join(dict.fromkeys(values))


def page_job(item, url, company, *, single):
    title = text_value(item.get("title")).strip()
    description = html_to_text(text_value(item.get("description")))
    expiration = parse_datetime(text_value(item.get("validThrough")))
    raw_url = text_value(item.get("url"))
    link = career_url(raw_url, url) if raw_url else url if single else None
    if not title or not description or not link or expiration and expiration < utcnow():
        return None
    if urlsplit(link).hostname.removeprefix("www.") != urlsplit(url).hostname.removeprefix("www."):
        return None
    location = posting_location(item)
    remote = item.get("jobLocationType") == "TELECOMMUTE"
    workplace = "remote" if remote else infer_workplace(location, description)
    employer = item.get("hiringOrganization")
    employer_name = text_value(employer.get("name")).strip() if isinstance(employer, dict) else ""
    return Job(
        source="Карьерная страница",
        source_id=sha256(link.encode()).hexdigest(),
        title=title,
        company=employer_name or company,
        location=location,
        url=link,
        description=description,
        description_quality="full",
        published_at=parse_datetime(text_value(item.get("datePosted"))),
        remote=workplace == "remote",
        workplace_type=workplace,
        employment_type=text_value(item.get("employmentType")),
    )


async def read_career(client, url, company):
    origin = urlsplit(url).hostname.removeprefix("www.")
    for _ in range(3):
        board = board_link(url, company)
        if board:
            return [board], []
        request = client.build_request("GET", url, extensions={"career_page": True})
        request.headers.pop("cookie", None)
        response = await client.send(request)
        if not response.is_redirect:
            parser = CareerPage()
            parser.feed(require_html(response))
            boards = {}
            for link in parser.links:
                target = career_url(link, url)
                if target and (board := board_link(target, company)):
                    boards.setdefault((board.kind, board.region, board.token), board)
            jobs = [
                job
                for value in parser.postings
                if (job := page_job(value, url, company, single=len(parser.postings) == 1))
            ]
            return list(boards.values())[:ATS_PER_COMPANY], jobs
        target = career_url(response.headers.get("location", ""), url)
        if not target or (
            urlsplit(target).hostname.removeprefix("www.") != origin
            and not board_link(target, company)
        ):
            raise ValueError("career_redirect")
        url = target
    raise ValueError("career_redirect")


class DirectorySource(JobSource):
    name = "Публичный каталог компаний"

    def __init__(self, url):
        self.provider, self.url = directory_link(url)

    async def rows(self, client):
        rows = await directory_rows(client, self.provider, self.url)
        return {url: row.company for row in reversed(rows) if (url := career_url(row.url))}

    async def fetch(self, client):
        urls = await self.rows(client)
        failures = (
            [SourceNetworkError("directory_window")] if len(urls) > MAX_DIRECTORY_ROWS else []
        )
        jobs, seen_boards = [], set()
        slots = asyncio.Semaphore(CAREER_SLOTS)

        async def collect(url, company):
            async with slots:
                try:
                    async with asyncio.timeout(CAREER_DEADLINE):
                        boards, page_jobs = await read_career(client, url, company)
                        jobs.extend(page_jobs)
                        for board in boards:
                            key = board.kind, board.region, board.token.casefold()
                            if key not in seen_boards:
                                seen_boards.add(key)
                                try:
                                    jobs.extend(await ATS_ADAPTERS[board.kind](board).fetch(client))
                                except PartialSourceError as error:
                                    jobs.extend(error.jobs)
                                    failures.append(error.cause)
                except (*DIRECTORY_READ_ERRORS, AttributeError, KeyError, TypeError) as error:
                    failures.append(error)

        queue = list(reversed(urls.items()))[:MAX_DIRECTORY_ROWS]
        queue.sort(key=lambda item: board_link(*item) is None)
        try:
            async with asyncio.timeout(DIRECTORY_DEADLINE), asyncio.TaskGroup() as tasks:
                for item in queue:
                    tasks.create_task(collect(*item))
        except TimeoutError:
            failures.insert(0, SourceNetworkError("directory_window"))
        return finish_fetch(jobs, failures)
