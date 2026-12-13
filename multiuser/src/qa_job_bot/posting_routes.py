import asyncio
import re
from threading import BoundedSemaphore
from typing import Annotated
from urllib.parse import urlunsplit

import httpx
from fastapi import Request
from pydantic import Field
from starlette.concurrency import run_in_threadpool

from qa_job_bot.account_routes import InterfaceLocale
from qa_job_bot.form_validation import field_error
from qa_job_bot.openai_config import OpenAISettings
from qa_job_bot.openai_transport import OpenAITransportError, RateLimited
from qa_job_bot.posting_details import (
    MAX_DESCRIPTION,
    MIN_DESCRIPTION,
    check_result,
    description_text,
    fetch_public_posting,
)
from qa_job_bot.posting_translation import PostingTranslator, checked_values
from qa_job_bot.preferences_routes import PersonalStore
from qa_job_bot.runtime_limits import QuotaExceeded, RuntimeLimits
from qa_job_bot.search_models import StrictInput
from qa_job_bot.source_http import SourceClient
from qa_job_bot.source_links import https_parts, posting_link
from qa_job_bot.web_store import StoreError

POSTING_PREVIEW_TIMEOUT = 6
POSTING_PREVIEW_SLOTS = 4


class PostingPreview(StrictInput):
    url: Annotated[str, Field(max_length=2048)] = ""
    text: Annotated[str, Field(max_length=MAX_DESCRIPTION)] = ""


PASTED_FIELDS = {
    "title": r"название(?: вакансии)?|должность|job title|title|position",
    "company": r"компания|работодатель|company|employer",
    "location": r"локация|место работы|location",
}


def pasted_posting(value):
    description = description_text(value)
    fields = {}
    for key, labels in PASTED_FIELDS.items():
        match = re.search(rf"^(?:{labels})\s*[:：]\s*([^\n]+)", description, re.I | re.M)
        fields[key] = match[1].strip()[:240] if match else ""
    if not fields["title"] and not fields["company"]:
        first = description.partition("\n")[0]
        match = re.fullmatch(r"(.{2,100}?)\s+(?:at|в)\s+(.{2,100})", first, re.I)
        if match:
            fields["title"], fields["company"] = match.groups()
    return {**fields, "description": description}


class ManualContent(StrictInput):
    title: Annotated[str, Field(min_length=1, max_length=240)]
    company: Annotated[str, Field(min_length=1, max_length=240)]
    location: Annotated[str, Field(max_length=240)] = ""
    description: Annotated[str, Field(min_length=1, max_length=MAX_DESCRIPTION)]
    url: Annotated[str, Field(max_length=2048)] = ""

    def normalized(self):
        data = {
            key: " ".join(value.split())
            for key, value in self.model_dump().items()
            if key in {"title", "company", "location"}
        }
        data["description"] = description_text(self.description)
        for key, message in (
            ("title", "Введите название вакансии."),
            ("company", "Введите название компании."),
        ):
            if not data[key]:
                raise field_error(key, message)
        if not data["description"]:
            raise field_error("description", "Введите описание вакансии.")
        if len(data["description"]) < MIN_DESCRIPTION:
            raise field_error("description", f"Минимум {MIN_DESCRIPTION} символов.")
        data["url"] = ""
        if self.url.strip():
            try:
                url, _ = https_parts(self.url.strip())
                link = posting_link(self.url.strip())
                data["url"] = (
                    link.url
                    if link
                    else urlunsplit(("https", url.hostname, url.path or "/", url.query, ""))
                )
            except ValueError as error:
                raise field_error("url", str(error)) from None
        data["description_quality"] = "provided"
        return data


class ManualSave(ManualContent):
    request_id: Annotated[str, Field(min_length=1, max_length=120)]


class PostingCheck(StrictInput):
    request_id: Annotated[str, Field(min_length=1, max_length=120)]


class ManualEdit(ManualContent):
    expected_version: Annotated[int, Field(ge=1)]


class SummaryTranslation(InterfaceLocale):
    snapshot_id: Annotated[str, Field(min_length=1, max_length=128)] | None = None
    version: Annotated[str, Field(pattern=r"^[a-f0-9]{64}$")]


def translation_input(store, job_id, data):
    with store.read() as connection:
        job, _ = store.selected_job_card(connection, job_id, data.snapshot_id)
        if job["summary_version"] != data.version:
            raise StoreError("Краткая информация изменилась. Обновите страницу.", 409)
        key = f"1:{data.locale}:{data.version}"
        cached = dict(store.setting(connection, "posting_translations", [])).get(key)
        return key, [item["value"] for item in job["summary"]], cached


def save_translation(store, key, translated):
    with store.write() as connection:
        cache = store.setting(connection, "posting_translations", [])
        recent = [entry for entry in cache if entry[0] != key][-127:]
        store.put_setting(connection, "posting_translations", [*recent, (key, translated)])


async def translate_summary(request, store, key, locale, values):
    unavailable = "Перевод вакансии временно недоступен."
    try:
        translator = getattr(request.app.state, "posting_translator", None)
        if translator is None:
            translator = PostingTranslator(OpenAISettings.load(request.app.state.settings.data_dir))
        limits = RuntimeLimits(store.database)
        identifier = limits.reserve_translation(store.user_id)
        if identifier is None:
            raise StoreError(unavailable, 503)
    except (QuotaExceeded, ValueError) as error:
        raise StoreError(unavailable, 503) from error

    succeeded = False
    try:
        translated = await translator.translate(
            locale, values, lambda event, data: limits.progress(identifier, event, data)
        )
        translated = checked_values(translated, len(values))
        save_translation(store, key, translated)
        succeeded = True
        return translated
    except RateLimited as error:
        limits.progress(identifier, "rate_limit", {"retry_after": error.delay})
        limits.progress(identifier, "rejected", {})
        raise StoreError(unavailable, 503) from error
    except (
        OpenAITransportError,
        httpx.HTTPError,
        TimeoutError,
        ValueError,
        TypeError,
        KeyError,
        AttributeError,
        QuotaExceeded,
    ) as error:
        raise StoreError(unavailable, 503) from error
    finally:
        limits.finish(identifier, succeeded)


def source_factory(request):
    return getattr(
        request.app.state,
        "source_client_factory",
        lambda: SourceClient(max_requests=3, max_response=4 * 1024 * 1024),
    )


def register_posting_routes(app):
    preview_slots = BoundedSemaphore(POSTING_PREVIEW_SLOTS)

    @app.post("/api/manual-jobs/preview")
    async def preview_job(data: PostingPreview, request: Request, store: PersonalStore):
        url = data.url.strip()
        text = data.text.strip()
        if not (url or text):
            raise field_error("url", "Введите ссылку.")
        if url:
            try:
                https_parts(url)
            except ValueError as error:
                raise field_error("url", str(error)) from None
        if text:
            await run_in_threadpool(store.reserve_posting_preview)
            return {"posting": None, "job": {**pasted_posting(text), "url": url}}
        if not preview_slots.acquire(blocking=False):
            result = check_result("unconfirmed", "Проверка ссылок временно занята.", url)
            return {"posting": result.public_status(), "job": result.job}
        try:
            await run_in_threadpool(store.reserve_posting_preview)
            async with asyncio.timeout(POSTING_PREVIEW_TIMEOUT):
                result = await fetch_public_posting(url, source_factory(request))
        except TimeoutError:
            result = check_result("unconfirmed", "Страница объявления слишком долго отвечала.", url)
        finally:
            preview_slots.release()
        return {"posting": result.public_status(), "job": result.job}

    @app.post("/api/manual-jobs", status_code=201)
    def save_job(data: ManualSave, store: PersonalStore):
        return store.save_manual_job(data.normalized(), data.request_id)

    @app.patch("/api/manual-jobs/{job_id}")
    def edit_job(job_id: str, data: ManualEdit, store: PersonalStore):
        return store.revise_manual_job(job_id, data.normalized(), data.expected_version)

    @app.post("/api/jobs/{job_id}/check-posting", status_code=202)
    def check_posting(job_id: str, data: PostingCheck, store: PersonalStore):
        return store.enqueue_posting_check(job_id, data.request_id)

    @app.post("/api/jobs/{job_id}/summary-translation")
    async def summary_translation(
        job_id: str, data: SummaryTranslation, request: Request, store: PersonalStore
    ):
        key, values, cached = translation_input(store, job_id, data)
        if cached is not None:
            return {"values": cached}
        if not values:
            return {"values": []}
        translated = await translate_summary(request, store, key, data.locale, values)
        return {"values": translated}
