from urllib.parse import parse_qs, urlsplit

import httpx
import pytest
from directory_fixtures import (
    AIR_APP,
    AIR_TABLE,
    AIR_URL,
    AIR_VIEW,
    BUILD_DOC,
    BUILD_URL,
    CAREERS,
    SHEET_ID,
    SHEET_URL,
    airtable_page,
    buildin_payload,
    directory_response,
    job_markup,
)

from qa_job_bot.directory_rows import airtable_request, buildin_rows, sheets_table
from qa_job_bot.search_models import SourceSpec, source_identity
from qa_job_bot.source_catalog import probe_source
from qa_job_bot.source_http import PinnedTransport, SourceClient, SourceNetworkError
from qa_job_bot.source_links import csv_export_url, directory_link
from qa_job_bot.sources.base import PartialSourceError
from qa_job_bot.sources.directory import DirectorySource, board_link, career_url, read_career


async def public_resolver(host):
    assert not host.endswith("invalid")
    return ["1.1.1.1"]


@pytest.mark.parametrize(
    ("url", "provider"), [(SHEET_URL, "sheet"), (AIR_URL, "airtable"), (BUILD_URL, "buildin")]
)
async def test_directory_pipeline_reads_sources_and_yields_only_verified_postings(url, provider):
    requests = []

    def respond(request):
        requests.append(request)
        return directory_response(request) or httpx.Response(404)

    def factory(**kwargs):
        return SourceClient(
            transport=PinnedTransport(public_resolver, lambda: httpx.MockTransport(respond)),
            **kwargs,
        )

    spec = SourceSpec(kind="directory", config={"url": url})
    assert await probe_source(spec, [], factory) == {"status": "ok", "items": 1, "reason": None}
    async with factory() as client:
        jobs = await DirectorySource(spec.normalized()["url"]).fetch(client)
    company, career = CAREERS[provider]
    assert [(job.company, job.url, job.title) for job in jobs] == [
        (company, career, f"QA Engineer · {company}")
    ]
    assert all(item.url.host == "1.1.1.1" and "cookie" not in item.headers for item in requests)
    assert not any(item.url.path.startswith("/hidden") for item in requests)


def test_source_link_preserves_sheets_tab_and_discards_google_account_selector():
    _, url = directory_link(SHEET_URL + "#gid=35")
    assert url.endswith(f"/{SHEET_ID}/htmlview?gid=35")
    assert csv_export_url(url).endswith(f"/{SHEET_ID}/export?format=csv&gid=35")
    assert source_identity("directory", {"url": url}) == "directory:" + url
    for bad in (
        None,
        "https://airtable.com/appPrivate",
        "https://buildin.ai/careers",
        "http://a.io",
    ):
        with pytest.raises(ValueError):
            directory_link(bad)


def test_airtable_reuses_only_the_requested_view_on_the_expected_public_endpoint():
    path, headers = airtable_request(airtable_page(), AIR_APP, AIR_TABLE, AIR_VIEW)
    assert urlsplit(path).hostname == "airtable.com"
    assert headers["x-airtable-application-id"] == AIR_APP
    assert AIR_VIEW in parse_qs(urlsplit(path).query)["stringifiedObjectParams"][0]
    for page in (
        "",
        airtable_page(path="//host.example/public"),
        airtable_page(path="/v0.3/users/read"),
        airtable_page(view="viwZYXWVUTSRQPONM"),
    ):
        with pytest.raises(ValueError):
            airtable_request(page, AIR_APP, AIR_TABLE, AIR_VIEW)


def test_malformed_or_unrelated_documents_do_not_generate_vacancies():
    with pytest.raises(ValueError, match="directory_columns_missing"):
        sheets_table("<table><tr><td>Компания</td><td>Ссылка</td></tr></table>")
    with pytest.raises(ValueError, match="buildin_public_page_unavailable"):
        buildin_rows({"code": 403}, BUILD_DOC)
    payload = buildin_payload()
    payload["data"]["blocks"][BUILD_DOC]["subNodes"] = []
    with pytest.raises(ValueError, match="directory_columns_missing"):
        buildin_rows(payload, BUILD_DOC)


@pytest.mark.parametrize(
    "host", ["127.0.0.1", "169.254.169.254", "name.github..com", "foo.linkedin.com"]
)
def test_non_career_urls_fail_validation(host):
    assert career_url(f"https://{host}/") is None


async def test_only_an_explicit_career_request_may_use_public_dns_and_private_dns_is_rejected():
    called = []

    async def resolve(host):
        called.append(host)
        return ["1.1.1.1", "127.0.0.1"]

    async with SourceClient(transport=PinnedTransport(resolve)) as client:
        url = "https://careers.example.org/"
        with pytest.raises(SourceNetworkError, match="blocked_address"):
            await client.get(url)
        with pytest.raises(SourceNetworkError, match="blocked_resolution"):
            await read_career(client, url, "Example")
    assert called == ["careers.example.org"]


async def test_career_parser_discovers_ats_and_skips_expired_or_foreign_postings():
    def response(request):
        markup = (
            '<script src="https://boards.greenhouse.io/embed/job_board/js?for=demo"></script>'
            '<a href="https://jobs.eu.lever.co/another">Jobs</a>'
            '<iframe src="https://jobs.eu.lever.co/another"></iframe>'
            '<a href="https://[malformed">Bad link</a>'
            + job_markup(
                {
                    "@graph": [
                        {"@type": "Organization", "title": "Company listing"},
                        {
                            "@type": "JobPosting",
                            "title": "Expired",
                            "description": "QA",
                            "url": "/expired",
                            "validThrough": "2000-01-01",
                        },
                        {
                            "@type": "JobPosting",
                            "title": "Foreign",
                            "description": "QA",
                            "url": "https://other.example/job",
                        },
                        {
                            "@type": ["Thing", "JobPosting"],
                            "title": "Open",
                            "description": "<p>QA</p>",
                            "url": "/open",
                            "jobLocation": {
                                "address": {
                                    "addressLocality": "Belgrade",
                                    "addressCountry": {"name": "Serbia"},
                                }
                            },
                        },
                        {"@type": "JobPosting", "title": "No separate URL", "description": "QA"},
                    ]
                }
            )
        )
        return httpx.Response(200, headers={"content-type": "text/html"}, text=markup)

    async with SourceClient(transport=httpx.MockTransport(response)) as client:
        boards, jobs = await read_career(client, "https://careers.example.org/", "Example")
    assert [(board.kind, board.token, board.region) for board in boards] == [
        ("greenhouse", "demo", "global"),
        ("lever", "another", "eu"),
    ]
    assert [(job.title, job.location, job.description) for job in jobs] == [
        ("Open", "Belgrade, Serbia", "QA")
    ]
    assert jobs[0].location_restrictions == ()
    assert board_link("https://boards.greenhouse.io/embed/job_board/js", "Example") is None


async def test_remote_applicant_requirements_are_separate_from_the_office_address():
    markup = job_markup(
        {
            "@type": "JobPosting",
            "title": "Product Designer",
            "description": "Design mobile apps.",
            "jobLocationType": "TELECOMMUTE",
            "jobLocation": {"address": {"addressCountry": "Serbia"}},
            "applicantLocationRequirements": [
                {"@type": "Country", "name": "Ukraine"},
                {"address": {"addressCountry": {"name": "Bulgaria"}}},
                {"@type": "Country", "name": "Ukraine"},
            ],
        }
    )
    response = httpx.Response(200, headers={"content-type": "text/html"}, text=markup)
    async with SourceClient(transport=httpx.MockTransport(lambda _: response)) as client:
        _, [job] = await read_career(client, "https://careers.example.org/", "Example")
    assert job.remote
    assert job.location == "Serbia; Ukraine; Bulgaria"
    assert job.location_restrictions == ("Ukraine", "Bulgaria")


async def test_partial_collection_retains_jobs_and_does_not_follow_foreign_redirect(monkeypatch):
    from qa_job_bot.directory_rows import CareerRow

    async def rows(client, provider, url):
        return [CareerRow(*CAREERS["sheet"]), CareerRow("Bad", "https://redirect.example.org/")]

    monkeypatch.setattr("qa_job_bot.sources.directory.directory_rows", rows)
    requests = []

    def respond(request):
        requests.append(request)
        if request.url.host == "redirect.example.org":
            return httpx.Response(302, headers={"location": "https://other.example.org/metadata"})
        return directory_response(request)

    async with SourceClient(transport=httpx.MockTransport(respond)) as client:
        with pytest.raises(PartialSourceError) as error:
            await DirectorySource(SHEET_URL).fetch(client)
    assert [job.company for job in error.value.jobs] == [CAREERS["sheet"][0]]
    assert str(error.value.cause) == "career_redirect"
    assert {request.url.host for request in requests} == {
        "careers.example.org",
        "redirect.example.org",
    }
