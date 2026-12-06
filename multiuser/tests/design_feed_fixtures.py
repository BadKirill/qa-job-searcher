import httpx

from qa_job_bot.models import utcnow
from qa_job_bot.source_links import DESIGN_FEED_PATH

OPEN_URL = "https://job-boards.greenhouse.io/design-fixture/jobs/405"
CLOSED_URL = "https://job-boards.greenhouse.io/design-fixture/jobs/406"
ADJACENT_URL = "https://job-boards.greenhouse.io/design-fixture/jobs/407"
UKRAINIAN_URL = "https://job-boards.greenhouse.io/design-fixture/jobs/408"


def design_feed_response(request):
    host, path = request.headers["host"], request.url.path
    day = utcnow().date().isoformat()
    if host == "raw.githubusercontent.com" and path == DESIGN_FEED_PATH + "latest.json":
        return httpx.Response(200, json={"date": day, "index": f"{day}/index.json"})
    if host == "raw.githubusercontent.com" and path == f"{DESIGN_FEED_PATH}{day}/index.json":
        return httpx.Response(
            200,
            json={
                "date": day,
                "jobs": 6,
                "files": [
                    {"path": "worldwide/remote.json", "region": "WORLDWIDE", "remote": True},
                    {"path": "europe/GE.json", "country": "GE"},
                    {"path": "na/US.json", "country": "US"},
                ],
            },
        )
    if host == "raw.githubusercontent.com" and path.endswith(f"/{day}/worldwide/remote.json"):
        return httpx.Response(
            200,
            json={
                "jobs": [
                    {
                        "title": "Senior Designer, Product",
                        "url": OPEN_URL,
                        "company": "Design Test",
                    },
                    {"title": "Product Designer", "url": CLOSED_URL, "company": "Design Test"},
                    {
                        "title": "Digital Designer",
                        "url": ADJACENT_URL,
                        "company": "Design Test",
                        "role": "ux-ui-designer",
                    },
                    {
                        "title": "Experience Designer",
                        "url": UKRAINIAN_URL,
                        "company": "Design Test",
                    },
                    {
                        "title": "Product Designer",
                        "url": "https://example.org/",
                        "company": "Other",
                    },
                ]
            },
        )
    if host == "raw.githubusercontent.com" and path.endswith(f"/{day}/europe/GE.json"):
        return httpx.Response(200, json={"jobs": []})
    if host == "boards-api.greenhouse.io" and path == "/v1/boards/design-fixture/jobs/405":
        return httpx.Response(
            200,
            json={
                "id": 405,
                "title": "Senior Designer, Product",
                "company_name": "Design Test",
                "workplaceType": "remote",
                "location": {"name": "Worldwide"},
                "content": (
                    "Working languages: English. Design dashboards and review UI prototypes."
                ),
            },
        )
    if host == "boards-api.greenhouse.io" and path == "/v1/boards/design-fixture/jobs/406":
        return httpx.Response(404)
    if host == "boards-api.greenhouse.io" and path == "/v1/boards/design-fixture/jobs/407":
        return httpx.Response(
            200,
            json={
                "id": 407,
                "title": "Digital Designer",
                "company_name": "Design Test",
                "workplaceType": "remote",
                "location": {"name": "Worldwide"},
                "content": (
                    "Working language: English.\nResponsibilities:\n"
                    "Map user journeys.\nCreate UI prototypes and run usability tests."
                ),
            },
        )
    if host == "boards-api.greenhouse.io" and path == "/v1/boards/design-fixture/jobs/408":
        return httpx.Response(
            200,
            json={
                "id": 408,
                "title": "Experience Designer",
                "company_name": "Design Test",
                "workplaceType": "remote",
                "location": {"name": "Worldwide"},
                "content": (
                    "Ищем дизайнера для развития продукта.\nЗадачи:\n"
                    "Поддерживать дизайн-системы.\nТребования:\n"
                    "Украинский B2 обязателен."
                ),
            },
        )
    return None
