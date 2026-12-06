import re
from typing import Annotated
from urllib.parse import urlunsplit

from fastapi import Request
from pydantic import Field

from qa_job_bot.form_validation import field_error
from qa_job_bot.posting_details import (
    MAX_DESCRIPTION,
    MIN_DESCRIPTION,
    description_text,
    fetch_public_posting,
)
from qa_job_bot.preferences_routes import PersonalStore
from qa_job_bot.search_models import StrictInput
from qa_job_bot.source_http import SourceClient
from qa_job_bot.source_links import https_parts, posting_link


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


def source_factory(request):
    return getattr(
        request.app.state,
        "source_client_factory",
        lambda: SourceClient(max_requests=3, max_response=4 * 1024 * 1024),
    )


def register_posting_routes(app):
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
        store.reserve_posting_preview()
        if text:
            return {"posting": None, "job": {**pasted_posting(text), "url": url}}
        result = await fetch_public_posting(url, source_factory(request))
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
