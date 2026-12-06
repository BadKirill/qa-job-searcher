import csv
import io
import json
import re
from contextlib import suppress
from dataclasses import dataclass
from html.parser import HTMLParser
from urllib.parse import parse_qs, urlencode, urlsplit, urlunsplit

import httpx

from qa_job_bot.source_links import csv_export_url, sheets_parts

MAX_DIRECTORY_ROWS = 700
COMPANY_COLUMNS = ("компания", "название компании", "company", "company name")
CAREER_COLUMNS = (
    "вакансии",
    "ссылка на карьерный сайт",
    "карьерный сайт",
    "job site",
    "career site",
    "careers",
    "vacancies",
    "ссылка",
    "url",
    "link",
)
AIRTABLE_AGENT = (
    "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"
)
HTML_TYPES = {"text/html", "application/xhtml+xml"}


@dataclass(frozen=True)
class CareerRow:
    company: str
    url: str


def media_type(response):
    return response.headers.get("content-type", "").partition(";")[0].strip().casefold()


def require_html(response):
    response.raise_for_status()
    if media_type(response) not in HTML_TYPES:
        raise ValueError("invalid_directory_html")
    return response.text


def matching_column(columns, names):
    index = {name.strip().casefold(): key for key, name in columns if isinstance(name, str)}
    return next((index[name] for name in names if name in index), None)


def company_row(company, url):
    if isinstance(company, str) and isinstance(url, str) and 0 < len(url.strip()) <= 2048:
        company = " ".join(company.split()).strip()
        if company and len(company) <= 120:
            return CareerRow(company, url.strip())
    return None


def tabular_rows(rows, links=None):
    for row in rows:
        columns = list(enumerate(row))
        company = matching_column(columns, COMPANY_COLUMNS)
        link = matching_column(columns, CAREER_COLUMNS)
        if links is not None:
            next(links)
        if company is not None and link is not None:
            break
    else:
        raise ValueError("directory_columns_missing")
    result = []
    for values in rows:
        urls = next(links) if links is not None else {}
        if len(values) > max(company, link) and (
            entry := company_row(values[company], urls.get(link, values[link]))
        ):
            result.append(entry)
    return result


class SheetsTable(HTMLParser):
    def __init__(self):
        super().__init__()
        self.grid = False
        self.rows = []
        self.links = []
        self.row = None
        self.cell = None
        self.href = None

    def handle_starttag(self, tag, attrs):
        attrs = dict(attrs)
        if tag == "table" and "waffle" in (attrs.get("class") or "").split():
            self.grid = True
        elif self.grid and tag == "tr":
            self.row = []
            self.links.append({})
        elif self.row is not None and tag == "td":
            self.cell, self.href = [], None
        elif self.cell is not None and tag == "a" and not self.href:
            self.href = attrs.get("href")

    def handle_data(self, data):
        if self.cell is not None:
            self.cell.append(data)

    def handle_endtag(self, tag):
        if tag == "td" and self.cell is not None:
            self.row.append("".join(self.cell).strip())
            self.cell = None
            if self.href:
                with suppress(ValueError):
                    href = urlsplit(self.href)
                    self.links[-1][len(self.row) - 1] = (
                        parse_qs(href.query).get("q", [self.row[-1]])[0]
                        if href.hostname in {"google.com", "www.google.com"} and href.path == "/url"
                        else self.href
                    )
        elif tag == "tr" and self.row is not None:
            self.rows.append(self.row)
            self.row, self.cell = None, None
        elif tag == "table":
            self.grid = False


def sheets_table(text):
    page = SheetsTable()
    page.feed(text)
    return tabular_rows(iter(page.rows), iter(page.links))


async def sheets_rows(client, url):
    root, published, gid = sheets_parts(url)
    if not published:
        if not gid:
            page = require_html(await client.get(f"{root}/htmlview"))
            match = re.search(
                r"/htmlview(?:\\)?/sheet\?headers(?:\\x3d|=)(?:true|false)&gid=(-?[0-9]{1,12})",
                page,
            )
            gid = match[1] if match else ""
            if not gid:
                return sheets_table(page)
        response = await client.get(
            f"{root}/htmlview/sheet", params={"headers": "false", "gid": gid}
        )
        return sheets_table(require_html(response))

    response = await client.get(url)
    page = require_html(response)
    try:
        return sheets_table(page)
    except ValueError:
        response = await client.get(csv_export_url(url))
        response.raise_for_status()
        if media_type(response) not in {"text/csv", "text/plain", "application/octet-stream"}:
            raise ValueError("invalid_directory_csv") from None
        return tabular_rows(
            csv.reader(io.StringIO(response.content.decode("utf-8-sig")), strict=True)
        )


def airtable_request(page, app, table, view):
    path = re.search(r'var urlWithParams = ("[^"\n]+");', page)
    headers = re.search(r"var headers = ({[^\n]+});", page)
    page_load_id = json.loads(headers[1]).get("x-airtable-page-load-id", "") if headers else ""
    match = re.fullmatch(r"pgl[A-Za-z0-9]{14}", page_load_id)
    if not path or not match:
        raise ValueError("airtable_public_view_unavailable")
    target = urlsplit(json.loads(path[1]))
    if target.scheme or target.netloc or target.path != f"/v0.3/application/{app}/read":
        raise ValueError("invalid_airtable_endpoint")
    query = parse_qs(target.query)
    original = json.loads(query.get("stringifiedObjectParams", ["{}"])[0])
    if original.get("includeDataForTableIds") != [table] or original.get(
        "includeDataForViewIds"
    ) != [view]:
        raise ValueError("invalid_airtable_view")
    query = {key: query[key][0] for key in ("requestId", "accessPolicy") if key in query}
    params = {
        "includeDataForTableIds": [table],
        "includeDataForViewIds": [view],
        "shouldIncludeSchemaChecksum": True,
        "mayOnlyIncludeRowAndCellDataForIncludedViews": True,
        "mayExcludeCellDataForLargeViews": False,
        "allowMsgpackOfResult": False,
        "canClientSupportPreviewMode": True,
    }
    query["stringifiedObjectParams"] = json.dumps(params, separators=(",", ":"))
    return urlunsplit(("https", "airtable.com", target.path, urlencode(query), "")), {
        "User-Agent": AIRTABLE_AGENT,
        "X-Requested-With": "XMLHttpRequest",
        "x-airtable-application-id": app,
        "x-airtable-page-load-id": match[0],
        "x-early-prefetch": "true",
        "x-user-locale": "en",
        "x-time-zone": "UTC",
        "x-airtable-client-document-visibility-state": "visible",
    }


def by_id(values, key):
    selected = next((value for value in values if value["id"] == key), None)
    if selected is None:
        raise ValueError("directory_selection_missing")
    return selected


def airtable_rows(payload, table, view):
    data = payload["data"]
    schema = by_id(data["tableSchemas"], table)
    records = by_id(data["tableDatas"], table)
    columns = {column["id"]: column["name"] for column in schema["columns"]}
    name_key = matching_column(columns.items(), COMPANY_COLUMNS)
    career_key = matching_column(columns.items(), CAREER_COLUMNS)
    if name_key is None or career_key is None:
        raise ValueError("directory_columns_missing")
    shared_view = by_id(records["viewDatas"], view)
    row_order = [row["rowId"] for row in shared_view["rowOrder"] if row.get("visibility") is True]
    rows = {row["id"]: row["cellValuesByColumnId"] for row in records["rows"]}
    return [
        record
        for row_id in row_order
        if (row := rows.get(row_id))
        and (record := company_row(row.get(name_key), row.get(career_key)))
    ]


async def read_airtable(client, url):
    app, _, table, view = urlsplit(url).path.strip("/").split("/")
    page = require_html(await client.get(url, headers={"User-Agent": AIRTABLE_AGENT}))
    target, headers = airtable_request(page, app, table, view)
    response = await client.get(target, headers={**headers, "Referer": url})
    response.raise_for_status()
    if media_type(response) != "application/json":
        raise ValueError("invalid_airtable_response")
    return airtable_rows(response.json(), table, view)


def buildin_table(table, blocks):
    schema = table["data"]["schema"]
    career_key = matching_column(
        ((key, column["name"]) for key, column in schema.items()), CAREER_COLUMNS
    )
    if career_key is None:
        return []
    rows = []
    for row_id in table["subNodes"]:
        item = blocks.get(row_id, {})
        if item.get("parentId") != table["uuid"] or item.get("status") != 1:
            continue
        value = item["data"].get("collectionProperties", {}).get(career_key, [])
        if value and (row := company_row(item.get("title"), value[0].get("text"))):
            rows.append(row)
    return rows


def buildin_rows(payload, doc_id):
    if payload.get("code") != 200:
        raise ValueError("buildin_public_page_unavailable")
    blocks = payload["data"]["blocks"]
    root = blocks[doc_id]
    tables = (
        [root]
        if root["type"] == 19
        else [
            blocks[key]
            for key in root["subNodes"]
            if key in blocks and blocks[key]["type"] == 19 and blocks[key]["parentId"] == doc_id
        ]
    )
    if not tables:
        raise ValueError("directory_columns_missing")
    return [row for table in tables for row in buildin_table(table, blocks)]


async def read_buildin(client, url):
    link = urlsplit(url)
    doc_id = link.path.rsplit("/", 1)[-1]
    response = await client.get(
        f"https://buildin.ai/api/docs/{doc_id}", params=parse_qs(link.query)
    )
    response.raise_for_status()
    if media_type(response) != "application/json":
        raise ValueError("invalid_buildin_response")
    return buildin_rows(response.json(), doc_id)


async def directory_rows(client, provider, url):
    loader = {"sheets": sheets_rows, "airtable": read_airtable, "buildin": read_buildin}[provider]
    try:
        rows = await loader(client, url)
    except (AttributeError, KeyError, IndexError, TypeError, csv.Error):
        raise ValueError("invalid_directory_response") from None
    return list(dict.fromkeys(rows))


DIRECTORY_READ_ERRORS = (httpx.HTTPError, TimeoutError, OSError, ValueError)
