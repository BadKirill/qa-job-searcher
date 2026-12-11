import re
from dataclasses import dataclass
from urllib.parse import parse_qs, unquote, urlencode, urlsplit

SOURCE_HOSTS = {
    "remotive.com": "remotive",
    "himalayas.app": "himalayas",
    "weworkremotely.com": "weworkremotely",
    "remote.com": "remote_com",
    "remoteok.com": "remote_ok",
    "hirify.me": "hirify",
    "boards.greenhouse.io": "greenhouse",
    "job-boards.greenhouse.io": "greenhouse",
    "jobs.lever.co": "lever",
    "jobs.eu.lever.co": "lever",
    "jobs.ashbyhq.com": "ashby",
    "t.me": "telegram",
    "telegram.me": "telegram",
}
DESIGN_FEED_REPO = "egor-krasnoperov/design-growth-skills"
DESIGN_FEED_PATH = f"/{DESIGN_FEED_REPO}/jobs-feed/"
DESIGN_FEED_ROOT = f"https://raw.githubusercontent.com{DESIGN_FEED_PATH}"
ATS_KINDS = frozenset({"greenhouse", "lever", "ashby"})
SLUG = re.compile(r"[A-Za-z0-9_-]{1,80}")
POSTING_ID = re.compile(r"[0-9a-fA-F]{8}(?:-[0-9a-fA-F]{4}){3}-[0-9a-fA-F]{12}")
AIRTABLE_PATH = re.compile(
    r"app[A-Za-z0-9]{14}/shr[A-Za-z0-9]{14}/tbl[A-Za-z0-9]{14}/viw[A-Za-z0-9]{14}"
)
WORKSPACE = re.compile(r"[A-Za-z0-9_-]{1,80}")

AIRTABLE_PATH = re.compile(
    r"app[A-Za-z0-9]{14}/shr[A-Za-z0-9]{14}/tbl[A-Za-z0-9]{14}/viw[A-Za-z0-9]{14}"
)
WORKSPACE = re.compile(r"[A-Za-z0-9_-]{1,80}")


@dataclass(frozen=True)
class PostingLink:
    kind: str
    board: str
    posting: str
    region: str
    url: str


def https_parts(value):
    if any(char.isspace() or ord(char) < 32 for char in value) or "\\" in value:
        raise ValueError("Укажите корректную публичную ссылку HTTPS.")
    try:
        url = urlsplit(value)
        port = url.port
    except ValueError:
        raise ValueError("Укажите корректную публичную ссылку HTTPS.") from None
    if (
        url.scheme != "https"
        or not url.hostname
        or url.username
        or url.password
        or port not in {None, 443}
    ):
        raise ValueError("Укажите публичную ссылку HTTPS без данных входа.")
    path = [unquote(part) for part in url.path.strip("/").split("/") if part]
    if any(part in {".", ".."} or "/" in part or "\\" in part for part in path):
        raise ValueError("Недопустимый путь ссылки.")
    return url, path


def source_link(value):
    if value.startswith("@"):
        return "telegram", {"handle": value[1:]}
    url, path = https_parts(value)
    host = url.hostname.removeprefix("www.")
    if (
        host == "github.com"
        and path == [*DESIGN_FEED_REPO.split("/"), "tree", "jobs-feed"]
        or host == "raw.githubusercontent.com"
        and url.path == f"{DESIGN_FEED_PATH}latest.json"
    ):
        return "design_feed", {}
    if host in {"docs.google.com", "airtable.com", "buildin.ai"}:
        return "directory", {"url": directory_link(value)[1]}
    kind = SOURCE_HOSTS.get(host)
    if not kind:
        raise ValueError("Эта площадка не поддерживается.")
    if kind in {"greenhouse", "lever", "ashby"} and path and SLUG.fullmatch(path[0]):
        return kind, {"token": path[0], "region": "eu" if host == "jobs.eu.lever.co" else "global"}
    if kind == "telegram":
        parts = path[1:] if path[:1] == ["s"] else path
        if (len(parts) == 1 or (len(parts) == 2 and parts[1].isdecimal())) and re.fullmatch(
            r"[A-Za-z0-9_]{5,32}", parts[0]
        ):
            return kind, {"handle": parts[0]}
        raise ValueError("Укажите ссылку на публичный канал Telegram.")
    if kind not in {"greenhouse", "lever", "ashby"}:
        return kind, {}
    raise ValueError("Укажите ссылку на карьерную доску компании.")


def posting_link(value):
    url, path = https_parts(value)
    host = url.hostname
    kind = SOURCE_HOSTS.get(host)
    if kind not in {"greenhouse", "lever", "ashby"} or not path or not SLUG.fullmatch(path[0]):
        return None
    if kind == "greenhouse":
        valid = len(path) == 3 and path[1] == "jobs" and bool(re.fullmatch(r"[0-9]{1,20}", path[2]))
        if valid:
            return PostingLink(
                kind,
                path[0],
                path[2],
                "global",
                f"https://job-boards.greenhouse.io/{path[0]}/jobs/{path[2]}",
            )
    elif (
        len(path) in (2, 3)
        and (len(path) == 2 or path[2] == "apply" or (kind == "ashby" and path[2] == "application"))
        and POSTING_ID.fullmatch(path[1])
    ):
        region = "eu" if host == "jobs.eu.lever.co" else "global"
        return PostingLink(
            kind, path[0], path[1].lower(), region, f"https://{host}/{path[0]}/{path[1].lower()}"
        )
    return None


def known_posting_link(url):
    try:
        return posting_link(url or "")
    except ValueError:
        return None


def sheets_parts(value):
    url, path = https_parts(value)
    if len(path) > 3 and path[1] == "u" and re.fullmatch(r"[0-9]{1,3}", path[2]):
        path = path[:1] + path[3:]
    if url.hostname != "docs.google.com" or path[:2] != ["spreadsheets", "d"]:
        raise ValueError("Укажите публичную ссылку Google Sheets.")
    published = len(path) == 5 and path[2] == "e" and path[4] in {"pub", "pubhtml"}
    if not published and (len(path) not in (3, 4) or path[2] == "e"):
        raise ValueError("Не удалось определить таблицу Google Sheets.")
    key = path[3] if published else path[2]
    if not re.fullmatch(r"[A-Za-z0-9_-]{8,160}", key):
        raise ValueError("Некорректный идентификатор таблицы.")
    query = parse_qs(url.query)
    gid = (query.get("gid") or parse_qs(url.fragment).get("gid") or [""])[0]
    gid = gid if re.fullmatch(r"-?[0-9]{1,12}", gid) else ""
    root = f"https://docs.google.com/spreadsheets/d/{'e/' if published else ''}{key}"
    return root, published, gid


def csv_export_url(value):
    root, published, gid = sheets_parts(value)
    params = {"output" if published else "format": "csv"}
    if gid:
        params["gid"] = gid
    return f"{root}/{'pub' if published else 'export'}?{urlencode(params)}"


def directory_link(value):
    if not isinstance(value, str) or len(value) > 2048:
        raise ValueError("Укажите корректную публичную ссылку на каталог.")
    url, path = https_parts(value)
    host = url.hostname.removeprefix("www.")
    if host == "docs.google.com":
        root, published, gid = sheets_parts(value)
        return "sheets", f"{root}/{'pubhtml' if published else 'htmlview'}" + (
            f"?gid={gid}" if gid else ""
        )
    if host == "airtable.com" and AIRTABLE_PATH.fullmatch("/".join(path)):
        return "airtable", "https://airtable.com/" + "/".join(path)
    if (
        host == "buildin.ai"
        and len(path) in {2, 3}
        and path[-2] in {"share", "s"}
        and POSTING_ID.fullmatch(path[-1])
        and (len(path) == 2 or WORKSPACE.fullmatch(path[0]))
    ):
        code = parse_qs(url.query).get("code", [""])[0]
        query = "?" + urlencode({"code": code}) if code and WORKSPACE.fullmatch(code) else ""
        return "buildin", f"https://buildin.ai/{'/'.join(path[:-1])}/{path[-1].lower()}{query}"
    raise ValueError("Укажите публичную ссылку на каталог Google Sheets, Airtable или Buildin.")
