import json
from urllib.parse import urlencode

import httpx

SHEET_ID = "SyntheticSheet123"
SHEET_URL = f"https://docs.google.com/spreadsheets/u/0/d/{SHEET_ID}/htmlview?pli=1"
AIR_APP = "appABCDEFGHIJKLMN"
AIR_SHARE = "shrABCDEFGHIJKLMN"
AIR_TABLE = "tblABCDEFGHIJKLMN"
AIR_VIEW = "viwABCDEFGHIJKLMN"
AIR_URL = f"https://airtable.com/{AIR_APP}/{AIR_SHARE}/{AIR_TABLE}/{AIR_VIEW}"
BUILD_DOC = "10000000-0000-0000-0000-000000000000"
BUILD_URL = f"https://buildin.ai/careers/share/{BUILD_DOC}"
BUILD_TABLE = "20000000-0000-0000-0000-000000000000"
CAREERS = {
    "sheet": ("Sheets Employer", "https://careers.example.org/sheet"),
    "airtable": ("Airtable Employer", "https://careers.example.org/airtable"),
    "buildin": ("Buildin Employer", "https://careers.example.org/buildin"),
}


def sheets_page():
    return '<script>items.push({pageUrl: "/htmlview/sheet?headers=true&gid=35"})</script>'


def sheets_grid():
    company, url = CAREERS["sheet"]
    return (
        '<table class="waffle"><tr><td>Список компаний</td></tr>'
        "<tr><th>2</th><td>Название компании</td><td>Ссылка на карьерный сайт</td></tr>"
        f'<tr><td><a href="https://example.org/">{company}</a></td>'
        f'<td><a href="https://www.google.com/url?q={url}&amp;source=editors">Карьера</a></td></tr>'
        '<tr><td>No current career link</td><td><a href="https://[bad"></a></td></tr></table>'
    )


def airtable_page(*, path=None, view=AIR_VIEW):
    params = {
        "stringifiedObjectParams": json.dumps(
            {"includeDataForTableIds": [AIR_TABLE], "includeDataForViewIds": [view]}
        ),
        "requestId": "reqABCDEFGHIJKLMN",
    }
    target = path or f"/v0.3/application/{AIR_APP}/read"
    headers = {"x-airtable-page-load-id": "pgl" + "0" * 14}
    return (
        f"<script>var headers = {json.dumps(headers)};"
        f"var urlWithParams = {json.dumps(target + '?' + urlencode(params))};</script>"
    )


def airtable_payload():
    company, url = CAREERS["airtable"]
    return {
        "msg": "SUCCESS",
        "data": {
            "tableSchemas": [
                {
                    "id": AIR_TABLE,
                    "columns": [
                        {"id": "name", "name": "Company"},
                        {"id": "link", "name": "Job site"},
                    ],
                }
            ],
            "tableDatas": [
                {
                    "id": AIR_TABLE,
                    "rows": [
                        {"id": "visible", "cellValuesByColumnId": {"name": company, "link": url}},
                        {
                            "id": "hidden",
                            "cellValuesByColumnId": {
                                "name": "Hidden Employer",
                                "link": "https://private.example.org/",
                            },
                        },
                    ],
                    "viewDatas": [
                        {
                            "id": AIR_VIEW,
                            "rowOrder": [
                                {"rowId": "hidden", "visibility": False},
                                {"rowId": "visible", "visibility": True},
                            ],
                        }
                    ],
                }
            ],
        },
    }


def buildin_payload():
    company, url = CAREERS["buildin"]
    return {
        "code": 200,
        "data": {
            "blocks": {
                BUILD_DOC: {"subNodes": [BUILD_TABLE], "type": 0},
                BUILD_TABLE: {
                    "type": 19,
                    "parentId": BUILD_DOC,
                    "uuid": BUILD_TABLE,
                    "data": {"schema": {"career": {"name": "Вакансии"}}},
                    "subNodes": ["row"],
                },
                "row": {
                    "parentId": BUILD_TABLE,
                    "title": company,
                    "status": 1,
                    "data": {"collectionProperties": {"career": [{"text": url}]}},
                },
            }
        },
    }


def job_markup(items):
    return f'<script type="application/ld+json">{json.dumps(items)}</script>'


def directory_response(request):
    host = request.headers["Host"]
    path = request.url.path
    if host == "docs.google.com" and SHEET_ID in path:
        if path.endswith("/export"):
            return httpx.Response(401)
        markup = sheets_grid() if path.endswith("/sheet") else sheets_page()
        return httpx.Response(200, headers={"content-type": "text/html"}, text=markup)
    if host == "airtable.com":
        if path.endswith("/read"):
            return httpx.Response(200, json=airtable_payload())
        return httpx.Response(200, headers={"content-type": "text/html"}, text=airtable_page())
    if host == "buildin.ai" and path.endswith(BUILD_DOC):
        return httpx.Response(200, json=buildin_payload())
    if host == "careers.example.org":
        provider = path.removeprefix("/")
        if provider not in CAREERS:
            return httpx.Response(404)
        company, url = CAREERS[provider]
        item = {
            "@type": "JobPosting",
            "url": url,
            "title": f"QA Engineer · {company}",
            "jobLocationType": "TELECOMMUTE",
            "applicantLocationRequirements": {"@type": "Country", "name": "Worldwide"},
            "description": "Test releases, automate API coverage and build reliable software.",
        }
        return httpx.Response(200, headers={"content-type": "text/html"}, text=job_markup(item))
    return None
