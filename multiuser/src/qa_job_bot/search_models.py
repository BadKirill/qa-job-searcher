import re
import unicodedata
from dataclasses import asdict
from typing import Annotated, Literal
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from qa_job_bot.config import SearchProfile
from qa_job_bot.form_validation import field_error, validation_issue
from qa_job_bot.geography import PLACES, preference_covers
from qa_job_bot.source_links import directory_link

KINDS = (
    "remotive",
    "himalayas",
    "weworkremotely",
    "remote_com",
    "hirify",
    "greenhouse",
    "lever",
    "ashby",
    "telegram",
    "directory",
    "design_feed",
    "remote_ok",
)
AGGREGATORS = KINDS[:5]
FIXED_SOURCES = (*AGGREGATORS, "design_feed", "remote_ok")
Kind = Literal[
    "remotive",
    "himalayas",
    "weworkremotely",
    "remote_com",
    "hirify",
    "greenhouse",
    "lever",
    "ashby",
    "telegram",
    "directory",
    "design_feed",
    "remote_ok",
]
Terms = Annotated[list[str], Field(max_length=40)]


def clean_text(value):
    if not isinstance(value, str):
        raise ValueError("Ожидается текст")
    value = unicodedata.normalize("NFKC", value).strip()
    if (
        not value
        or len(value) > 120
        or any(ord(c) < 32 or unicodedata.category(c) == "Cs" for c in value)
    ):
        raise ValueError("Недопустимый текст")
    return value


class StrictInput(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)


class Availability(StrictInput):
    zone: Annotated[str, Field(min_length=1, max_length=60)]
    start: Annotated[str, Field(pattern=r"^(?:[01]\d|2[0-3]):[0-5]\d$")]
    end: Annotated[str, Field(pattern=r"^(?:[01]\d|2[0-3]):[0-5]\d$")]

    @field_validator("zone")
    @classmethod
    def known_zone(cls, value):
        try:
            ZoneInfo(value)
        except (ValueError, ZoneInfoNotFoundError):
            raise validation_issue("Укажите часовой пояс, например Europe/Belgrade.") from None
        return value

    @model_validator(mode="after")
    def nonempty_window(self):
        if self.start == self.end:
            raise validation_issue("Начало и конец доступности должны различаться.", "end")
        return self


DEFAULT_MIN_CV_SCORE = 4


def cv_threshold_from_legacy_score(value: int) -> int:
    return max(1, min(10, (value + 5) // 10))


def public_search_profile(data):
    profile = dict(data)
    legacy_score = profile.pop("min_score", None)
    if "min_cv_score" not in profile:
        profile["min_cv_score"] = (
            DEFAULT_MIN_CV_SCORE
            if legacy_score is None
            else cv_threshold_from_legacy_score(legacy_score)
        )
    return profile


class SearchSpec(StrictInput):
    remote_place_ids: Terms | None = None
    hybrid_place_ids: Terms | None = None
    office_place_ids: Terms | None = None
    preferred_place_ids: Terms = []
    excluded_place_ids: Terms = []
    availability: Availability | None = None

    role_keywords: Annotated[list[str], Field(min_length=1, max_length=40)]
    source_queries: Annotated[list[str], Field(max_length=8)] = []
    excluded_title_keywords: Terms = []
    preferred_seniority: Terms = []
    focus_qa_keywords: Terms = []
    domain_keywords: Terms = []
    skill_keywords: Annotated[list[str], Field(max_length=200)] = []
    allowed_locations: Terms = []
    blocked_locations: Terms = []
    candidate_locations: Terms = []
    hybrid_locations: Terms = []
    workplace_types: Annotated[
        list[Literal["remote", "hybrid", "on-site"]], Field(min_length=1, max_length=3)
    ] = ["remote"]
    working_languages: Annotated[list[Literal["ru", "en", "uk"]], Field(max_length=3)] = []
    exclude_entry_level: bool = False
    qa_title_fallback: bool = False
    allow_unknown_remote_location: bool = False
    min_cv_score: Annotated[int, Field(ge=1, le=10)] = DEFAULT_MIN_CV_SCORE
    min_score: Annotated[int, Field(ge=0, le=100, exclude=True)] = 35
    matching_mode: Literal["universal"] = "universal"

    @field_validator(
        "role_keywords",
        "source_queries",
        "excluded_title_keywords",
        "preferred_seniority",
        "focus_qa_keywords",
        "domain_keywords",
        "skill_keywords",
        "allowed_locations",
        "blocked_locations",
        "candidate_locations",
        "hybrid_locations",
    )
    @classmethod
    def terms(cls, values):
        try:
            return list(dict.fromkeys(clean_text(item).casefold() for item in values))
        except ValueError:
            raise validation_issue(
                "Каждое значение: от 1 до 120 символов без управляющих знаков."
            ) from None

    @field_validator(
        "remote_place_ids",
        "hybrid_place_ids",
        "office_place_ids",
        "preferred_place_ids",
        "excluded_place_ids",
    )
    @classmethod
    def place_ids(cls, values, info):
        if values is None:
            return None
        for value in values:
            if value not in PLACES:
                raise validation_issue("Выберите локацию из подсказок.")
            if info.field_name in {"hybrid_place_ids", "office_place_ids"} and (
                PLACES[value].kind not in {"city", "country"}
            ):
                raise validation_issue("Выберите город или страну.")
            if info.field_name == "remote_place_ids" and value == "region:world":
                raise validation_issue("Выберите фактическую локацию.")
        return list(dict.fromkeys(values))

    @model_validator(mode="after")
    def consistent_places(self):
        if any(
            preference_covers(excluded, preferred)
            for excluded in self.excluded_place_ids
            for preferred in self.preferred_place_ids
        ):
            raise validation_issue("Локация уже включена в предпочтения.", "excluded_place_ids")
        return self

    @field_validator("workplace_types")
    @classmethod
    def modes(cls, values):
        return list(dict.fromkeys(values))

    @field_validator("working_languages")
    @classmethod
    def languages(cls, values):
        return sorted(set(values))

    @model_validator(mode="after")
    def convert_legacy_threshold(self):
        if "min_score" in self.model_fields_set and "min_cv_score" not in self.model_fields_set:
            self.min_cv_score = cv_threshold_from_legacy_score(self.min_score)
        return self

    def runtime(self):
        data = self.model_dump(exclude={"min_cv_score"})
        return SearchProfile(
            **{
                key: tuple(value) if isinstance(value, list) else value
                for key, value in data.items()
            }
        )


class SourceSpec(StrictInput):
    kind: Kind
    enabled: bool = True
    config: dict = {}

    def normalized(self):
        value = self.config
        if self.kind in FIXED_SOURCES:
            if value:
                raise ValueError("У агрегатора нет параметров подключения")
            return {}
        if self.kind == "telegram":
            if "handle" not in value or set(value) - {"handle", "tags"}:
                raise ValueError("Укажите имя публичного канала Telegram.")
            handle = source_text(value["handle"], "handle", "Введите имя канала Telegram.")
            handle = handle.removeprefix("@")
            if not re.fullmatch(r"[A-Za-z0-9_]{5,32}", handle):
                raise field_error(
                    "config.handle", "Имя канала: 5–32 латинских букв, цифр или подчёркиваний."
                )
            result = {"handle": handle}
            if "tags" in value:
                result["tags"] = source_tags(value)
            return result
        if self.kind == "directory":
            if set(value) - {"url", "name", "tags"}:
                raise ValueError("Недопустимые параметры каталога.")
            try:
                provider, url = directory_link(value.get("url"))
            except ValueError as error:
                raise field_error("config.url", str(error)) from None
            label = {"sheets": "Google Sheets", "airtable": "Airtable", "buildin": "Buildin"}[
                provider
            ]
            return {
                "url": url,
                "name": source_text(value.get("name", label), "name", "Введите название каталога."),
                "tags": source_tags(value),
            }
        if set(value) - {"name", "token", "region", "tags"} or "token" not in value:
            raise ValueError("Недопустимые параметры доски")
        token = source_text(value["token"], "token", "Введите идентификатор доски.")
        if not re.fullmatch(r"[A-Za-z0-9_-]{1,80}", token):
            raise field_error(
                "config.token",
                "До 80 латинских букв, цифр, дефисов или подчёркиваний.",
            )
        region = value.get("region", "global")
        if region not in ({"global", "eu"} if self.kind == "lever" else {"global"}):
            raise field_error("config.region", "Выберите регион источника из списка.")
        return {
            "name": source_text(value.get("name") or token, "name", "Введите название компании."),
            "token": token,
            "region": region,
            "tags": source_tags(value),
        }


def source_text(value, field, empty_message):
    if isinstance(value, str) and not value.strip():
        raise field_error(f"config.{field}", empty_message)
    try:
        return clean_text(value)
    except ValueError:
        message = {
            "name": "Название компании: максимум 120 символов без управляющих знаков.",
            "token": "До 80 латинских букв, цифр, дефисов или подчёркиваний.",
            "handle": "Имя канала: 5–32 латинских букв, цифр или подчёркиваний.",
            "tags": "Каждый тег: от 1 до 120 символов без управляющих знаков.",
        }[field]
        raise field_error(f"config.{field}", message) from None


def source_tags(value):
    tags = value.get("tags", [])
    if not isinstance(tags, list) or len(tags) > 12:
        raise field_error("config.tags", "Укажите не более 12 тегов.")
    return list(
        dict.fromkeys(source_text(tag, "tags", "Введите тег или удалите его.") for tag in tags)
    )


def source_identity(kind, config):
    if kind in FIXED_SOURCES:
        return kind
    if kind == "telegram":
        return kind + ":" + config["handle"].casefold()
    if kind == "directory":
        return kind + ":" + config["url"]
    return f"{kind}:{config.get('region', 'global')}:{config['token'].casefold()}"


def universal_profile(data):
    if data.get("matching_mode") == "universal":
        return SearchSpec.model_validate(data).model_dump()
    previous = SearchProfile(
        **{
            key: tuple(value) if isinstance(value, list) else value
            for key, value in data.items()
            if key in SearchProfile.__dataclass_fields__
        }
    )
    result = asdict(previous)
    result.update(
        matching_mode="universal",
        workplace_types=["remote", "hybrid"]
        if previous.require_remote
        else ["remote", "hybrid", "on-site"],
        hybrid_locations=["serbia", "belgrade", "сербия", "белград"],
        candidate_locations=["serbia", "belgrade", "сербия", "белград"],
    )
    result.pop("require_remote")
    if "min_cv_score" in data:
        result["min_cv_score"] = data["min_cv_score"]
    return SearchSpec.model_validate(
        {key: list(value) if isinstance(value, tuple) else value for key, value in result.items()}
    ).model_dump()


def profession_template(label, roles, focus, skills, *, qa_title_fallback=False):
    return label, SearchSpec(
        role_keywords=roles,
        source_queries=roles[:4],
        focus_qa_keywords=focus,
        skill_keywords=skills,
        qa_title_fallback=qa_title_fallback,
    ).model_dump()


def search_examples():
    templates = {
        "qa": profession_template(
            "QA · общий шаблон",
            ["qa engineer", "quality assurance engineer", "software tester", "тестировщик"],
            ["manual testing", "test automation", "api testing", "regression testing"],
            ["test design", "test cases", "bug reporting", "postman", "sql", "jira", "testrail"],
            qa_title_fallback=True,
        ),
        "manual_qa": profession_template(
            "Manual QA",
            ["manual qa", "manual tester", "manual test engineer", "ручной тестировщик"],
            ["exploratory testing", "regression testing", "functional testing", "api testing"],
            [
                "test design",
                "checklists",
                "bug reporting",
                "postman",
                "devtools",
                "sql",
                "jira",
                "testrail",
            ],
        ),
        "qa_automation": profession_template(
            "QA Automation / SDET",
            [
                "qa automation",
                "test automation engineer",
                "sdet",
                "software development engineer in test",
                "инженер по автоматизации тестирования",
            ],
            ["test automation", "end-to-end testing", "api testing", "test frameworks"],
            [
                "playwright",
                "selenium",
                "cypress",
                "pytest",
                "junit",
                "allure",
                "github actions",
                "docker",
            ],
        ),
        "developer": profession_template(
            "Backend и разработка ПО",
            ["backend engineer", "software engineer", "backend developer", "бэкенд-разработчик"],
            ["rest api", "microservices", "distributed systems", "backend development"],
            [
                "python",
                "java",
                "golang",
                "node.js",
                "postgresql",
                "redis",
                "docker",
                "git",
                "fastapi",
            ],
        ),
        "frontend": profession_template(
            "Frontend-разработка",
            [
                "frontend engineer",
                "frontend developer",
                "front-end developer",
                "фронтенд-разработчик",
            ],
            ["web accessibility", "web performance", "design systems", "responsive design"],
            [
                "typescript",
                "javascript",
                "react",
                "vue.js",
                "angular",
                "next.js",
                "html",
                "css",
                "vite",
                "playwright",
            ],
        ),
        "fullstack": profession_template(
            "Full-stack-разработка",
            [
                "full stack engineer",
                "full-stack developer",
                "fullstack developer",
                "фулстек-разработчик",
            ],
            ["full-stack development", "rest api", "system design", "web development"],
            ["typescript", "react", "next.js", "node.js", "python", "postgresql", "docker", "git"],
        ),
        "mobile": profession_template(
            "Мобильная разработка",
            [
                "mobile engineer",
                "ios developer",
                "android developer",
                "flutter developer",
                "react native developer",
                "мобильный разработчик",
            ],
            ["mobile development", "mobile architecture", "app performance", "mobile applications"],
            [
                "swift",
                "swiftui",
                "kotlin",
                "jetpack compose",
                "flutter",
                "react native",
                "xcode",
                "android studio",
            ],
        ),
        "designer": profession_template(
            "Продуктовый и UX/UI-дизайн",
            [
                "product designer",
                "ux designer",
                "ui/ux designer",
                "продуктовый дизайнер",
                "designer product",
                "ux/ui designer",
                "ui designer",
            ],
            ["design systems", "interaction design", "user flows", "ux research"],
            [
                "figma",
                "figjam",
                "prototyping",
                "wireframing",
                "usability testing",
                "accessibility",
                "maze",
            ],
        ),
        "ux_research": profession_template(
            "UX-исследования",
            ["ux researcher", "user researcher", "design researcher", "ux-исследователь"],
            ["user research", "generative research", "qualitative research", "research synthesis"],
            [
                "user interviews",
                "usability testing",
                "survey design",
                "dovetail",
                "maze",
                "figjam",
                "miro",
            ],
        ),
        "data_analyst": profession_template(
            "Аналитика данных и продукта",
            [
                "data analyst",
                "product analyst",
                "bi analyst",
                "аналитик данных",
                "продуктовый аналитик",
            ],
            ["product analytics", "business intelligence", "experimentation", "data visualization"],
            ["sql", "python", "excel", "tableau", "power bi", "looker", "amplitude", "a/b testing"],
        ),
        "business_analyst": profession_template(
            "Бизнес- и системный анализ",
            [
                "business analyst",
                "systems analyst",
                "business systems analyst",
                "бизнес-аналитик",
                "системный аналитик",
            ],
            [
                "requirements analysis",
                "business processes",
                "business analysis",
                "systems analysis",
            ],
            ["bpmn", "uml", "sql", "jira", "confluence", "miro", "user stories", "openapi"],
        ),
        "data_engineer": profession_template(
            "Data Engineering",
            ["data engineer", "analytics engineer", "etl developer", "инженер данных"],
            ["data pipelines", "data modeling", "data warehouse", "stream processing"],
            ["sql", "python", "dbt", "airflow", "spark", "kafka", "bigquery", "snowflake"],
        ),
        "devops": profession_template(
            "DevOps / SRE",
            [
                "devops engineer",
                "site reliability engineer",
                "platform engineer",
                "cloud infrastructure engineer",
            ],
            ["infrastructure as code", "observability", "incident response", "continuous delivery"],
            [
                "linux",
                "terraform",
                "kubernetes",
                "docker",
                "ansible",
                "prometheus",
                "grafana",
                "github actions",
            ],
        ),
        "product_manager": profession_template(
            "Product Management",
            ["product manager", "product owner", "продакт-менеджер", "менеджер продукта"],
            ["product discovery", "product strategy", "roadmap", "experimentation"],
            [
                "user interviews",
                "product metrics",
                "prioritization",
                "jira",
                "amplitude",
                "mixpanel",
                "figma",
            ],
        ),
    }
    return {
        "items": {key: profile for key, (_, profile) in templates.items()},
        "labels": {key: label for key, (label, _) in templates.items()},
    }
