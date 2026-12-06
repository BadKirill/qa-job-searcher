from functools import cache
from pathlib import Path

import httpx
from defusedxml import ElementTree as ET

from qa_job_bot.config import Board, load_boards, load_telegram_channels
from qa_job_bot.matching import discovery_aliases, qa_skill_queries
from qa_job_bot.search_models import AGGREGATORS, FIXED_SOURCES, KINDS, SourceSpec
from qa_job_bot.source_http import SourceClient, SourceNetworkError
from qa_job_bot.sources import (
    AshbySource,
    GreenhouseSource,
    HimalayasSource,
    HirifySource,
    LeverSource,
    RemoteComSource,
    RemotiveSource,
    TelegramChannelSource,
    WeWorkRemotelySource,
)
from qa_job_bot.sources.base import MAX_AGGREGATOR_QUERIES
from qa_job_bot.sources.design_feed import DesignFeedSource, feed_index
from qa_job_bot.sources.directory import DirectorySource
from qa_job_bot.sources.remote_ok import RemoteOKSource, valid_postings

LABELS = dict(
    zip(
        KINDS,
        (
            "Remotive",
            "Himalayas",
            "We Work Remotely",
            "Remote.com",
            "Hirify",
            "Greenhouse",
            "Lever",
            "Ashby",
            "Публичный Telegram",
            "Публичный каталог компаний",
            DesignFeedSource.name,
            RemoteOKSource.name,
        ),
        strict=True,
    )
)
LIMITATIONS = {
    "remotive": "Публичная выгрузка агрегатора; не все вакансии рынка.",
    "himalayas": "Первая страница по каждому из максимум десяти запросов.",
    "weworkremotely": "Текущее окно RSS; вакансии вне ленты не доступны.",
    "remote_com": "До 100 результатов по каждому из максимум десяти запросов.",
    "hirify": "Первые три страницы API; выдача может быть неполной.",
    "remote_ok": "Недавние вакансии из открытого API Remote OK.",
    "greenhouse": "Одна карьерная доска; недоступные детали пропускаются.",
    "lever": "Одна доска в выбранном регионе API.",
    "ashby": "Только опубликованные вакансии одной доски.",
    "telegram": (
        "Две страницы публичного канала; это не полный архив "
        "и не подтверждение подлинности объявления."
    ),
    "directory": (
        "Google Sheets, Airtable или Buildin. Вакансии с доступных карьерных страниц "
        "и досок Greenhouse, Lever, Ashby. До 700 карьерных ссылок за запуск."
    ),
    "design_feed": (
        "Ежедневный список вакансий в дизайне и UX от Design Growth Skills на данных Stapply. "
        "Карточки с доступным оригиналом дополнены его текстом."
    ),
}


DESCRIPTIONS = {
    "remotive": "Удалённые вакансии из открытой подборки Remotive для разных профессий.",
    "himalayas": "Удалённые вакансии по вашим запросам. Доступны первые результаты каждой фразы.",
    "weworkremotely": "Недавние удалённые вакансии в разработке, дизайне и поддержке.",
    "remote_com": "Объявления компаний, нанимающих удалённо. До 100 вакансий на поисковую фразу.",
    "hirify": "Вакансии технологических компаний. Доступны три первые страницы.",
    "remote_ok": "Публичная лента удалённых вакансий Remote OK со ссылками на объявления.",
}


def catalog():
    return [
        {
            "kind": kind,
            "name": LABELS[kind],
            "limitations": LIMITATIONS[kind],
            "builtin": kind in FIXED_SOURCES,
            "recommended": kind in AGGREGATORS,
            "description": DESCRIPTIONS.get(kind),
            "actions": ["enable", "check"]
            if kind in FIXED_SOURCES
            else ["enable", "check", "edit", "delete"],
        }
        for kind in KINDS
    ]


@cache
def shared_source_specs():
    config = Path("config")
    return (
        *(SourceSpec(kind=kind) for kind in FIXED_SOURCES),
        *(
            SourceSpec(
                kind=board.kind,
                config={
                    "name": board.name,
                    "token": board.token,
                    "region": board.region,
                    "tags": list(board.tags),
                },
            )
            for board in load_boards(config / "job_boards.toml")
        ),
        *(
            SourceSpec(kind="telegram", config={"handle": handle})
            for handle in load_telegram_channels(config / "telegram_channels.toml")
        ),
    )


def source_queries(profile):
    terms = dict.fromkeys(
        (*profile.source_queries, *profile.role_keywords, *discovery_aliases(profile))
    )
    if len(terms) < MAX_AGGREGATOR_QUERIES:
        candidates = qa_skill_queries(profile.skill_keywords)
        terms.update(dict.fromkeys(tuple(query for query in candidates if query not in terms)[:2]))
    return tuple(terms)[:MAX_AGGREGATOR_QUERIES] or ("",)


def build_personal_sources(rows, profile):
    sources = []
    queries = source_queries(profile)
    for row in rows:
        if not row["enabled"]:
            continue
        spec = SourceSpec(kind=row["kind"], config=row["config"])
        config = spec.normalized()
        kind = spec.kind
        if kind == "remotive":
            source = RemotiveSource()
        elif kind == "himalayas":
            source = HimalayasSource(queries)
        elif kind == "weworkremotely":
            source = WeWorkRemotelySource()
        elif kind == "remote_com":
            source = RemoteComSource(queries)
        elif kind == "remote_ok":
            source = RemoteOKSource()
        elif kind == "hirify":
            source = HirifySource()
        elif kind == "telegram":
            terms = profile.role_keywords + (
                ("qa", "sdet", "тестировщик") if profile.qa_title_fallback else ()
            )
            source = TelegramChannelSource(config["handle"], terms)
        elif kind == "directory":
            source = DirectorySource(config["url"])
        elif kind == "design_feed":
            source = DesignFeedSource(profile)
        else:
            board = Board(
                kind, config["name"], config["token"], config["region"], tuple(config["tags"])
            )
            source = {"greenhouse": GreenhouseSource, "lever": LeverSource, "ashby": AshbySource}[
                kind
            ](board)
        sources.append(source)
    return sources


def probe_request(kind, config, queries):
    query = queries[0] if queries else ""
    endpoints = {
        "remotive": (RemotiveSource.endpoint, {}),
        "himalayas": (HimalayasSource.endpoint, {"q": query, "page": 1}),
        "weworkremotely": (WeWorkRemotelySource.endpoint, {}),
        "remote_com": (RemoteComSource.endpoint, {"query": query, "page_size": 1}),
        "remote_ok": (RemoteOKSource.endpoint, {}),
        "hirify": (HirifySource.endpoint, {"page": 1}),
    }
    if kind in endpoints:
        return endpoints[kind]
    if kind == "telegram":
        return f"https://t.me/s/{config['handle']}", {}
    token = config["token"]
    if kind == "greenhouse":
        return f"https://boards-api.greenhouse.io/v1/boards/{token}/jobs", {}
    if kind == "ashby":
        return f"https://api.ashbyhq.com/posting-api/job-board/{token}", {}
    host = "api.eu.lever.co" if config["region"] == "eu" else "api.lever.co"
    return f"https://{host}/v0/postings/{token}", {"mode": "json"}


def probe_count(kind, response):
    if kind == "remote_ok":
        return sum(1 for _ in valid_postings(response))
    if kind == "weworkremotely":
        root = ET.fromstring(response.content)
        if root.tag != "rss" or root.find("channel") is None:
            raise ValueError("invalid_feed")
        return len(root.findall("./channel/item"))
    if kind == "telegram":
        if "tgme_channel_info" not in response.text and "tgme_widget_message" not in response.text:
            raise ValueError("not_public_channel")
        return response.text.count('data-post="')
    data = response.json()
    values = (
        data.get("data", {}).get("jobs")
        if kind == "remote_com"
        else data.get("data")
        if kind == "hirify"
        else data
        if kind == "lever"
        else data.get("jobs")
    )
    if not isinstance(values, list):
        raise ValueError("invalid_response")
    return len(values)


async def probe_source(spec, queries, client_factory=SourceClient):
    try:
        config = spec.normalized()
        directory = spec.kind == "directory"
        requests = 3 if directory or spec.kind == "design_feed" else 1
        async with client_factory(max_requests=requests) as client:
            if directory:
                count = len(await DirectorySource(config["url"]).rows(client))
            elif spec.kind == "design_feed":
                snapshot, index = await feed_index(client)
                count = index["jobs"]
                return {
                    "status": "ok" if count else "empty",
                    "items": count,
                    "reason": None,
                    "snapshot_date": snapshot,
                }
            else:
                url, params = probe_request(spec.kind, config, queries)
                response = await client.get(url, params=params)
                response.raise_for_status()
                count = probe_count(spec.kind, response)
        return {"status": "ok" if count else "empty", "items": count, "reason": None}
    except httpx.HTTPStatusError as error:
        reason = (
            "redirect"
            if error.response.is_redirect
            else "rate_limited"
            if error.response.status_code == 429
            else "http_error"
        )
    except (httpx.RequestError, TimeoutError, OSError):
        reason = "unavailable"
    except (ValueError, TypeError, KeyError, AttributeError, ET.ParseError) as error:
        reason = str(error) if isinstance(error, SourceNetworkError) else "invalid_response"
    return {"status": "unavailable", "items": 0, "reason": reason}
