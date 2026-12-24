import asyncio
import base64
import hashlib
import hmac
import os
import shutil
import time
from contextlib import asynccontextmanager
from dataclasses import asdict
from pathlib import Path
from typing import Annotated, Any, Literal
from uuid import uuid4

import uvicorn
from fastapi import Body, Depends, FastAPI, Query, Request, UploadFile
from fastapi.exceptions import RequestValidationError
from fastapi.responses import FileResponse, JSONResponse, Response
from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator
from sqlalchemy.exc import TimeoutError as PoolTimeout
from starlette.concurrency import run_in_threadpool

from qa_job_bot.account_routes import register_account_routes
from qa_job_bot.accounts import Accounts, account_changes
from qa_job_bot.auth_capacity import LoginAdmission
from qa_job_bot.auth_proxy import auth_client_ip, validate_auth_socket
from qa_job_bot.cv_match import assess_cv_match, prepare_cv_match
from qa_job_bot.document_files import MAX_UPLOAD_BYTES, DocumentFileError, parse_template
from qa_job_bot.document_policy import content_hash
from qa_job_bot.event_stream import EventConnections, EventStream
from qa_job_bot.form_validation import DOCUMENT_ISSUES, error_fields, field_error, validation_issue
from qa_job_bot.maintenance import active as maintenance_active
from qa_job_bot.matching import LEGACY_WEAK_MATCH_REASON
from qa_job_bot.operations import ready
from qa_job_bot.personal_files import allowed_file, checked_path, owner_root, private_directory
from qa_job_bot.pg_database import Database
from qa_job_bot.pg_store import PostgresStore
from qa_job_bot.posting_routes import register_posting_routes
from qa_job_bot.preferences_routes import register_preferences_routes
from qa_job_bot.search_models import clean_text
from qa_job_bot.storage import close_store, open_store
from qa_job_bot.web_security import Security, WebSettings
from qa_job_bot.web_store import StoreError, WebStore, digest, encode

COOKIE = "qa_session"
DEFAULT_INTERFACE_LOCALE = "en"
MAX_BODY = MAX_UPLOAD_BYTES + 1024 * 1024
Text = Annotated[str, Field(min_length=1, max_length=120, strict=True)]


def public_legacy_card(card: dict) -> None:
    card.pop("score", None)
    card["match_reasons"] = [
        reason for reason in card["match_reasons"] if reason != LEGACY_WEAK_MATCH_REASON
    ]


class MaintenanceMode(Exception):
    pass


def stage_task_directory(
    settings: WebSettings, task_id: str, user_id=None
) -> tuple[Path, Path] | None:
    if not task_id or task_id in {".", ".."} or Path(task_id).name != task_id or "\\" in task_id:
        raise StoreError("Каталог документа небезопасен для удаления.", 409)
    root = owner_root(settings, user_id) / "artifacts"
    if user_id is not None and not (root / task_id).exists() and not (root / task_id).is_symlink():
        root = settings.data_dir.absolute() / "artifacts"
    try:
        checked_path(settings.data_dir, root / task_id)
    except DocumentFileError:
        raise StoreError("Каталог документа небезопасен для удаления.", 409) from None
    root = root.resolve()
    source = root / task_id
    if source.is_symlink():
        raise StoreError("Каталог документа небезопасен для удаления.", 409)
    resolved = source.resolve()
    if resolved.parent != root:
        raise StoreError("Каталог документа небезопасен для удаления.", 409)
    if not resolved.exists():
        return None
    if not resolved.is_dir():
        raise StoreError("Каталог документа повреждён.", 409)
    staged = root / f".deleting-{task_id}-{uuid4()}"
    resolved.rename(staged)
    return resolved, staged


class Input(BaseModel):
    @model_validator(mode="before")
    @classmethod
    def valid_unicode(cls, value):
        def check(item):
            if isinstance(item, str):
                if "\0" in item:
                    raise ValueError("Invalid text")
                item.encode("utf-8")
            elif isinstance(item, dict):
                for key, child in item.items():
                    check(key)
                    check(child)
            elif isinstance(item, list):
                for child in item:
                    check(child)

        check(value)
        return value

    model_config = ConfigDict(extra="forbid", strict=True)


class Login(Input):
    login: Annotated[str, Field(max_length=100)] = ""
    password: Annotated[str, Field(min_length=1, max_length=256)]


class Setup(Login):
    token: Annotated[str, Field(min_length=1, max_length=256)]
    password: Annotated[str, Field(min_length=12, max_length=256)]


class State(Input):
    applied: bool | None = None
    archived: bool | None = None


class Fact(Input):
    id: Text
    text: Annotated[str, Field(min_length=1, max_length=6000)]
    source: Annotated[str, Field(min_length=1, max_length=400)]
    kind: Literal["body", "bullet", "entry", "role", "contact", "heading", "title"] = "body"

    @field_validator("text")
    @classmethod
    def nonblank_text(cls, value):
        if not value.strip():
            raise validation_issue("Введите факт или удалите строку.")
        return value


class TemplateChange(Input):
    facts: Annotated[list[Fact], Field(min_length=1, max_length=500)]
    instructions: Annotated[str, Field(max_length=6000)] = ""

    @model_validator(mode="after")
    def unique_facts(self):
        if len({fact.id for fact in self.facts}) != len(self.facts):
            raise ValueError("Duplicate fact identifiers")
        return self


class Activation(Input):
    expected_version: Text | None
    confirmed: Literal[True]


class Conversation(Input):
    snapshot_id: Text | None = None
    run_id: Text | None = None
    template_id: Text | None = None
    job_id: Text | None = None


class Message(Input):
    text: Annotated[str, Field(min_length=1, max_length=6000)]
    request_id: Text


class Generation(Input):
    snapshot_id: Text | None = None
    run_id: Text | None = None
    conversation_id: Text | None = None
    kind: Literal["cv", "cover_letter"]
    language: Literal["en", "auto"]
    request_id: Text
    posting_mode: Literal["verify", "saved"] | None = None


def public_template(template: dict | None) -> dict | None:
    if template is None:
        return None
    result = {
        key: value for key, value in template.items() if key not in {"path", "style", "reference"}
    }
    if reference := template.get("reference"):
        result["reference"] = {key: reference[key] for key in ("sha256", "page_count")}
    return result


def job_context(job: dict) -> dict:
    return {
        key: value
        for key, value in job.items()
        if key not in {"documents", "applied_at", "archived_at"}
    }


async def changes(request: Request, security: Security, token: str):
    previous = None
    heartbeat = 0.0
    while not await request.is_disconnected():
        if maintenance_active(security.settings.data_dir):
            yield "event: maintenance\ndata: {}\n\n"
            return
        if not security.session(token):
            return
        revision = security.store.get_setting("revision", 0)
        if revision != previous:
            yield f"event: change\ndata: {encode({'revision': revision})}\n\n"
            previous = revision
        elif time.monotonic() - heartbeat > 20:
            yield ": heartbeat\n\n"
            heartbeat = time.monotonic()
        await asyncio.sleep(1)


def request_store(request: Request):
    return request.state.store


ScopedStore = Annotated[Any, Depends(request_store)]


def create_app(
    settings: WebSettings | None = None,
    store: WebStore | PostgresStore | None = None,
    database: Database | None = None,
    *,
    trusted_auth_proxy: bool = False,
) -> FastAPI:
    settings = settings or WebSettings.from_env()
    if store is not None and database is not None:
        raise ValueError("Provide either a bound store or a shared database")
    owns_store = store is None and database is None
    accounts = None
    if database is not None or (store is None and os.getenv("DATABASE_URL")):
        database = database or Database.from_env()
        try:
            accounts = Accounts(database, settings)
        except Exception:
            if owns_store:
                database.close()
            raise
        security = accounts
    else:
        store = store or open_store(settings)
        store.initialize()
        security = Security(store, settings)

    @asynccontextmanager
    async def lifespan(application):
        try:
            yield
        finally:
            if owns_store:
                if accounts:
                    database.close()
                else:
                    close_store(store)

    app = FastAPI(docs_url=None, redoc_url=None, openapi_url=None, lifespan=lifespan)
    app.state.store, app.state.security, app.state.settings = store, security, settings
    app.state.database, app.state.accounts = database, accounts
    app.state.trusted_auth_proxy = trusted_auth_proxy
    event_connections = EventConnections()
    login_admission = LoginAdmission()

    @app.get("/health/live")
    def liveness():
        return {"alive": True}

    @app.get("/health/ready")
    def readiness():
        available = not maintenance_active(settings.data_dir) and (
            ready(database) if accounts else True
        )
        return JSONResponse({"ready": available}, status_code=200 if available else 503)

    def api_error(status, detail, fields=None, code=None):
        codes = {
            401: "session_expired",
            403: "forbidden",
            404: "not_found",
            409: "conflict",
            413: "content_too_large",
            422: "validation",
            429: "rate_limited",
            503: "unavailable",
        }
        return JSONResponse(
            {
                "detail": detail,
                "code": code or codes.get(status, "request_failed"),
                **({"fields": fields} if fields else {}),
            },
            status_code=status,
        )

    @app.exception_handler(StoreError)
    async def store_error(request: Request, error: StoreError):
        return api_error(error.status, error.detail, error.fields, error.code)

    @app.exception_handler(RequestValidationError)
    async def validation_error(request: Request, error: RequestValidationError):
        fields = error_fields(
            error.errors(),
            access_link=request.url.path
            in {"/api/invitations/accept", "/api/password-resets/accept"},
        )
        detail = next(iter(fields.values())) if len(fields) == 1 else "Проверьте поля запроса."
        return api_error(422, detail, fields)

    @app.exception_handler(DocumentFileError)
    async def document_error(request: Request, error: DocumentFileError):
        if error.code in {"parser_unavailable", "ocr_unavailable"}:
            return api_error(503, DOCUMENT_ISSUES[error.code], code=error.code)
        if error.code in DOCUMENT_ISSUES:
            message = DOCUMENT_ISSUES[error.code]
            return api_error(422, message, {"file": message}, error.code)
        message = "Не удалось прочитать файл. Загрузите исправный PDF или DOCX."
        return api_error(422, message, {"file": message}, "invalid_document")

    @app.middleware("http")
    async def protect(request: Request, call_next):
        try:
            host = request.headers.get("host", "")
            if host not in settings.hosts:
                raise StoreError("Недопустимый адрес приложения.", 400)
            if request.url.path.startswith("/api/") and maintenance_active(settings.data_dir):
                raise MaintenanceMode()
            mutation = request.method not in {"GET", "HEAD", "OPTIONS"}
            if mutation:
                if request.headers.get("origin", "") not in settings.origins:
                    raise StoreError("Недопустимый источник запроса.", 403)
                length = request.headers.get("content-length", "0")
                if (
                    not length.isdecimal()
                    or len(length) > len(str(MAX_BODY))
                    or int(length) > MAX_BODY
                ):
                    raise StoreError("Слишком большой запрос.", 413)
                total, parts = 0, []
                async for part in request.stream():
                    total += len(part)
                    if total > MAX_BODY:
                        raise StoreError("Слишком большой запрос.", 413)
                    parts.append(part)
                request._body = b"".join(parts)
            if request.url.path.startswith("/api/") and request.url.path not in {
                "/api/session",
                "/api/login",
                "/api/setup",
                *(
                    {"/api/invitations/accept", "/api/password-resets/accept"}
                    if accounts
                    else set()
                ),
            }:
                authorized = await run_in_threadpool(
                    security.authorize,
                    request.cookies.get(COOKIE, ""),
                    request.headers.get("x-csrf-token", "") if mutation else None,
                )
                if accounts:
                    request.state.current_user = authorized["user"]
                    request.state.store = PostgresStore(database, authorized["user"].id)
                else:
                    request.state.store = store
            response = await call_next(request)
        except MaintenanceMode:
            response = JSONResponse(
                {"authenticated": False, "setup_required": False, "maintenance": True}
                if request.url.path == "/api/session" and request.method == "GET"
                else {
                    "maintenance": True,
                    "detail": "Сервис временно на обслуживании. Попробуйте позже.",
                },
                status_code=200
                if request.url.path == "/api/session" and request.method == "GET"
                else 503,
                headers={"Retry-After": "60"},
            )
        except StoreError as error:
            response = api_error(error.status, error.detail, error.fields, error.code)
        except PoolTimeout:
            response = api_error(503, "Сервис временно перегружен. Повторите попытку чуть позже.")
            response.headers["Retry-After"] = "5"
        response.headers.update(
            {
                "Cache-Control": "no-store, no-transform"
                if response.headers.get("content-type", "").startswith("text/html")
                else "no-store",
                "X-Content-Type-Options": "nosniff",
                "Referrer-Policy": "no-referrer",
                "X-Frame-Options": "DENY",
                "Content-Security-Policy": (
                    "default-src 'self'; script-src 'self'; style-src 'self'; "
                    "img-src 'self' data:; connect-src 'self'; frame-ancestors 'none'; "
                    "base-uri 'none'; form-action 'self'"
                ),
                "Permissions-Policy": "camera=(), microphone=(), geolocation=()",
            }
        )
        return response

    def session_response(request: Request, issued=None):
        security.logout(request.cookies.get(COOKIE, ""))
        if accounts:
            token, csrf = issued["token"], issued["csrf_token"]
        else:
            token, csrf = security.new_session()
        body = {"authenticated": True, "setup_required": False, "csrf_token": csrf}
        if accounts:
            account = PostgresStore(database, issued["user"]["id"])
            body.update(
                account_mode=True,
                user=issued["user"],
                locale=account.get_setting("interface_locale", DEFAULT_INTERFACE_LOCALE),
            )
        response = JSONResponse(body)
        secure = f"https://{request.headers['host']}" in settings.origins
        response.set_cookie(
            COOKIE, token, max_age=86400, httponly=True, secure=secure, samesite="strict"
        )
        return response

    @app.get("/api/session")
    def session(request: Request):
        current = security.session(request.cookies.get(COOKIE, ""))
        if accounts:
            account = PostgresStore(database, current["user"].id) if current else None
            return {
                "authenticated": bool(current),
                "setup_required": accounts.setup_required(),
                "csrf_token": current["csrf"] if current else None,
                "account_mode": True,
                "user": asdict(current["user"]) if current else None,
                "locale": account.get_setting("interface_locale", DEFAULT_INTERFACE_LOCALE)
                if account
                else None,
            }
        return {
            "authenticated": bool(current),
            "setup_required": not bool(store.get_setting("password")),
            "csrf_token": current["csrf"] if current else None,
        }

    @app.post("/api/setup")
    def setup(data: Setup, request: Request):
        if not data.token.strip():
            raise field_error("token", "Укажите код первоначальной настройки.")
        if accounts:
            issued = accounts.setup(
                data.token.strip(),
                data.password,
                auth_client_ip(request),
            )
            return session_response(request, issued)
        security.setup(data.token.strip(), data.password)
        return session_response(request)

    @app.post("/api/login")
    async def login(data: Login, request: Request):
        if accounts:
            if not data.login.strip():
                raise field_error("login", "Введите логин.")
            address = auth_client_ip(request)
            async with login_admission.slot():
                issued = await run_in_threadpool(accounts.login, data.login, data.password, address)
            return await run_in_threadpool(session_response, request, issued)
        await run_in_threadpool(security.login, data.password, auth_client_ip(request))
        return await run_in_threadpool(session_response, request)

    @app.post("/api/logout")
    def logout(request: Request):
        security.logout(request.cookies.get(COOKIE, ""))
        response = JSONResponse({"authenticated": False})
        response.delete_cookie(COOKIE)
        return response

    if accounts:
        register_account_routes(app, accounts, session_response, COOKIE)
        from qa_job_bot.runtime_routes import register_runtime_routes

        register_runtime_routes(app, accounts)
        from qa_job_bot.workspace_routes import register_workspace_routes

        register_workspace_routes(app)

    if accounts or isinstance(store, PostgresStore):
        register_preferences_routes(app)
        register_posting_routes(app)

    @app.get("/api/jobs")
    def jobs(
        store: ScopedStore,
        tab: str = "active",
        page: int = 1,
        snapshot_id: str | None = None,
        run_id: str | None = None,
        page_size: Annotated[int, Query(ge=10, le=10)] = 10,
    ):
        if isinstance(store, PostgresStore):
            return store.list_jobs(tab, page, snapshot_id, run_id, include_cv_match=True)
        result = store.list_jobs(tab, page, snapshot_id)
        if result["items"]:
            candidate = prepare_cv_match(store.active_cv_facts())
            for item in result["items"]:
                public_legacy_card(item)
                item["match_assessment"] = assess_cv_match(
                    item["title"], item.get("description", ""), candidate
                )
        return result

    @app.patch("/api/jobs/{job_id}/state")
    def state(job_id: str, data: State, store: ScopedStore):
        card = store.change_state(job_id, data.model_dump(exclude_none=True))
        if isinstance(store, WebStore):
            public_legacy_card(card)
        return card

    @app.post("/api/search-runs", status_code=202)
    def search(store: ScopedStore, data: Annotated[dict | None, Body()] = None):
        if accounts:
            if data and (
                set(data) - {"request_id"}
                or not isinstance(data.get("request_id"), str)
                or not 1 <= len(data["request_id"]) <= 120
            ):
                raise StoreError("Некорректный ключ запроса.", 422)
            try:
                request_id = clean_text(data["request_id"]) if data else None
            except ValueError:
                raise StoreError("Некорректный ключ запроса.", 422) from None
            return store.enqueue_search(request_id)
        return store.enqueue("search", "search", {}, str(uuid4()))

    if accounts or isinstance(store, PostgresStore):

        @app.get("/api/search-runs")
        def search_history(store: ScopedStore, page: Annotated[int, Query(ge=1)] = 1):
            return store.search_runs(page)

        @app.get("/api/search-runs/{run_id}")
        def search_run(run_id: str, store: ScopedStore):
            return store.search_run(run_id)

    @app.get("/api/tasks")
    def tasks(store: ScopedStore):
        return {"items": store.tasks()}

    @app.get("/api/tasks/{task_id}")
    def task(task_id: str, store: ScopedStore):
        return store.task(task_id)

    @app.post("/api/tasks/{task_id}/cancel")
    def cancel(task_id: str, store: ScopedStore):
        return store.cancel_task(task_id)

    @app.delete("/api/tasks/{task_id}", status_code=204)
    def delete_task(task_id: str, store: ScopedStore):
        task = store.document_task_for_deletion(task_id)
        staged = stage_task_directory(settings, task["id"], getattr(store, "user_id", None))
        if staged:
            try:
                shutil.rmtree(staged[1])
            except OSError as error:
                if staged[1].exists():
                    staged[1].rename(staged[0])
                raise StoreError("Не удалось удалить файлы документа.", 500) from error
        store.delete_document_task(task_id)
        return Response(status_code=204)

    @app.get("/api/tasks/{task_id}/review")
    def review(task_id: str, store: ScopedStore):
        return store.task(task_id)["result"]

    @app.get("/api/tasks/{task_id}/document-preview")
    def document_preview(task_id: str, store: ScopedStore):
        task = store.task(task_id, internal=True)
        result = task["result"]
        draft = result.get("approved_draft")
        if task["status"] != "ready" or not result.get("verified") or not isinstance(draft, dict):
            raise StoreError("Проверенный черновик недоступен.", 404)
        if content_hash(draft) != result.get("draft_hash"):
            raise StoreError("Проверка целостности черновика не пройдена.", 409)
        try:
            used_ids = {
                fact_id
                for section in draft["sections"]
                for paragraph in section["paragraphs"]
                for fact_id in paragraph["fact_ids"]
            }
            pinned = task["payload"]["context"]["template"]["facts"]
            facts = [
                {key: fact[key] for key in ("id", "text", "source") if key in fact}
                for fact in pinned
                if fact["id"] in used_ids
            ]
            if {fact["id"] for fact in facts} != used_ids:
                raise StoreError("Подтверждённые факты документа недоступны.", 409)
        except (KeyError, TypeError) as error:
            raise StoreError("Подтверждённые факты документа недоступны.", 409) from error
        return {"draft": draft, "facts": facts}

    @app.get("/api/profile")
    def profile(store: ScopedStore):
        data = store.profile()
        return {
            "active": public_template(data["active"]),
            "drafts": [public_template(draft) for draft in data["drafts"]],
        }

    @app.post("/api/template-drafts", status_code=201)
    async def upload(file: UploadFile, store: ScopedStore):
        try:
            content = await file.read(MAX_UPLOAD_BYTES + 1)
        finally:
            await file.close()
        if len(content) > MAX_UPLOAD_BYTES:
            raise field_error("file", "Максимальный размер шаблона — 10 МБ.", 413)
        filename = Path(file.filename or "template").name
        if not content:
            raise field_error(
                "file", "Файл пуст. Выберите PDF или DOCX с текстом.", code="empty_file"
            )
        if Path(filename).suffix.casefold() not in {".pdf", ".docx"}:
            raise field_error("file", "Выберите файл PDF или DOCX.", code="unsupported_file")
        parsed = await asyncio.to_thread(parse_template, content, filename)
        directory = private_directory(settings, "templates", getattr(store, "user_id", None))
        path = directory / f"{uuid4()}{Path(filename).suffix.lower()}"
        descriptor = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
        with os.fdopen(descriptor, "wb") as stream:
            stream.write(content)
        return public_template(
            store.add_template(
                {
                    **parsed,
                    "filename": filename,
                    "path": str(path.resolve()),
                    "source_sha256": hashlib.sha256(content).hexdigest(),
                }
            )
        )

    def template_source(template: dict, store) -> Path:
        try:
            path = allowed_file(
                settings, template.get("path", ""), "templates", getattr(store, "user_id", None)
            )
        except DocumentFileError:
            raise StoreError("Исходный файл шаблона недоступен.", 404) from None
        if path.stat().st_size > MAX_UPLOAD_BYTES:
            raise StoreError("Недопустимый размер исходного файла.", 422)
        expected = template.get("source_sha256") or (template.get("reference") or {}).get("sha256")
        if expected and not hmac.compare_digest(
            hashlib.sha256(path.read_bytes()).hexdigest(), expected
        ):
            raise StoreError("Исходный файл шаблона изменён. Загрузите его заново.", 409)
        return path

    @app.get("/api/templates/{template_id}/source")
    def source(template_id: str, store: ScopedStore):
        template = store.template(template_id)
        return FileResponse(template_source(template, store), filename=template["filename"])

    @app.get("/api/templates/{template_id}/pages/{page}")
    def template_page(template_id: str, page: int, store: ScopedStore):
        template = store.template(template_id)
        pages = (template.get("reference") or {}).get("pages", [])
        if page < 1 or page > len(pages):
            raise StoreError("Страница эталона не найдена.", 404)
        return Response(
            base64.b64decode(pages[page - 1]["image_base64"], validate=True),
            media_type="image/png",
        )

    @app.post("/api/templates/{template_id}/reparse", status_code=201)
    async def reparse(template_id: str, store: ScopedStore):
        template = store.template(template_id)
        path = template_source(template, store)
        if path.suffix.lower() != ".pdf":
            raise StoreError("Повторное чтение доступно для PDF.", 422)
        content = path.read_bytes()
        parsed = await asyncio.to_thread(parse_template, content, template["filename"])
        return public_template(
            store.add_template(
                {
                    **parsed,
                    "filename": template["filename"],
                    "path": str(path.resolve()),
                    "source_sha256": hashlib.sha256(content).hexdigest(),
                    "instructions": template.get("instructions", ""),
                }
            )
        )

    @app.patch("/api/template-drafts/{template_id}")
    def update(template_id: str, data: TemplateChange, store: ScopedStore):
        return public_template(
            store.update_template(template_id, data.model_dump(exclude_unset=True))
        )

    @app.post("/api/template-drafts/{template_id}/activate")
    def activate(template_id: str, data: Activation, store: ScopedStore):
        return public_template(store.activate_template(template_id, data.expected_version))

    @app.post("/api/conversations")
    def conversation(data: Conversation, store: ScopedStore):
        if isinstance(store, PostgresStore):
            return store.conversation(data.template_id, data.job_id, data.snapshot_id, data.run_id)
        return store.conversation(data.template_id, data.job_id)

    @app.get("/api/conversations/{conversation_id}/messages")
    def messages(conversation_id: str, store: ScopedStore):
        return {"items": store.messages(conversation_id)}

    @app.post("/api/conversations/{conversation_id}/messages", status_code=202)
    def message(conversation_id: str, data: Message, store: ScopedStore):
        if not data.text.strip():
            raise field_error("text", "Введите сообщение.")
        if isinstance(store, PostgresStore):
            return store.enqueue_personal_message(
                conversation_id, data.text.strip(), data.request_id
            )
        request = {
            "operation": "chat",
            "conversation_id": conversation_id,
            "text": data.text.strip(),
        }
        existing = store.request_task(data.request_id, request)
        if existing:
            return existing
        conversation = store.get_conversation(conversation_id)
        template = (
            store.template(conversation["template_id"])
            if conversation["template_id"]
            else store.profile()["active"]
        )
        if template is None:
            raise StoreError("Сначала задайте эталонный шаблон.", 409)
        job = job_context(store.get_job(conversation["job_id"])) if conversation["job_id"] else {}
        return store.enqueue_message(
            conversation_id, {"job": job, "template": template}, data.text.strip(), data.request_id
        )

    @app.post("/api/jobs/{job_id}/documents", status_code=202)
    def generate(job_id: str, data: Generation, store: ScopedStore):
        if (data.kind == "cv" and data.language != "en") or (
            data.kind == "cover_letter" and data.language != "auto"
        ):
            raise StoreError(
                "CV создаётся на английском, сопроводительное письмо — на языке вакансии.", 422
            )
        if isinstance(store, PostgresStore):
            return store.enqueue_document(
                job_id,
                data.kind,
                data.language,
                data.request_id,
                data.snapshot_id,
                data.run_id,
                data.conversation_id,
                data.posting_mode,
            )
        request = {
            "operation": "document",
            "job_id": job_id,
            "kind": data.kind,
            "language": data.language,
        }
        existing = store.request_task(data.request_id, request)
        if existing:
            return existing
        saved_job = store.get_job(job_id)
        if saved_job.get("needs_refresh"):
            raise StoreError(
                "Историческая вакансия без описания. Обновите её перед генерацией.", 409
            )
        job = job_context(saved_job)
        template = store.profile()["active"]
        if template is None:
            raise StoreError("Сначала задайте и подтвердите эталонный шаблон.", 409)
        context = {
            "job": job,
            "template": template,
            "owner_messages": store.owner_messages(job_id),
            "conversation_messages": store.document_conversation(job_id),
        }
        return store.enqueue(
            data.kind,
            f"{data.kind}:{job_id}:{digest(context)}",
            {"job_id": job_id, "context": context},
            data.request_id,
            request=request,
        )

    def verified_artifact(artifact_id: str, store) -> tuple[dict, Path]:
        artifact = store.artifact(artifact_id)
        task = store.task(artifact["task_id"])
        try:
            path = allowed_file(
                settings, artifact["path"], "artifacts", getattr(store, "user_id", None), task["id"]
            )
        except DocumentFileError:
            raise StoreError("Файл недоступен.", 404) from None
        if (
            artifact_id not in task["result"].get("artifact_ids", [])
            or not hmac.compare_digest(artifact["draft_hash"], task["result"].get("draft_hash", ""))
            or not hmac.compare_digest(
                hashlib.sha256(path.read_bytes()).hexdigest(), artifact["sha256"]
            )
        ):
            raise StoreError("Проверка целостности документа не пройдена.", 409)
        return artifact, path

    @app.get("/api/artifacts/{artifact_id}/download")
    def download(artifact_id: str, store: ScopedStore):
        artifact, path = verified_artifact(artifact_id, store)
        return FileResponse(
            path,
            filename=artifact["filename"],
            media_type="application/pdf"
            if artifact["format"] == "pdf"
            else "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
        )

    @app.get("/api/artifacts/{artifact_id}/preview")
    def preview_artifact(artifact_id: str, store: ScopedStore):
        artifact, path = verified_artifact(artifact_id, store)
        if artifact["format"] != "pdf":
            raise StoreError("Просмотр доступен только для PDF.", 422)
        return FileResponse(
            path,
            filename=artifact["filename"],
            media_type="application/pdf",
            content_disposition_type="inline",
        )

    @app.get("/api/events")
    async def events(request: Request, store: ScopedStore):
        token = request.cookies[COOKIE]
        if accounts:
            return EventStream(
                account_changes(request, accounts, token, store.user_id),
                event_connections,
                store.user_id,
            )
        return EventStream(changes(request, security, token), event_connections, "owner")

    @app.get("/{path:path}")
    def frontend(path: str):
        public_page = f"{path}.html" if path in {"privacy", "terms", "security"} else path
        target = (settings.frontend_dir / (public_page or "index.html")).resolve()
        if target.is_relative_to(settings.frontend_dir.resolve()) and target.is_file():
            return FileResponse(target)
        return JSONResponse({"detail": "Страница не найдена."}, status_code=404)

    return app


def main() -> None:
    auth_socket = os.getenv("WEB_UNIX_SOCKET")
    if auth_socket:
        validate_auth_socket(auth_socket)
        uvicorn.run(
            create_app(trusted_auth_proxy=True),
            uds=auth_socket,
            proxy_headers=False,
            access_log=False,
        )
        return
    uvicorn.run(
        create_app(),
        host=os.getenv("WEB_HOST", "127.0.0.1"),
        port=int(os.getenv("WEB_PORT", "8000")),
        proxy_headers=False,
        access_log=False,
    )


if __name__ == "__main__":
    main()
