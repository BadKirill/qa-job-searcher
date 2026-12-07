from pathlib import Path

from test_accounts import PASSWORD
from test_accounts import api_world as api_world

HTTPS_REQUIRED = "Укажите публичную ссылку HTTPS без данных входа."
LONG_TERM = "Каждое значение: от 1 до 120 символов без управляющих знаков."


def rejects(client, method, path, payload, field, message, status=422):
    result = client.request(method, path, json=payload)
    assert result.status_code == status, result.text
    assert result.json()["fields"][field] == message
    if len(result.json()["fields"]) == 1:
        assert result.json()["detail"] == message
    return result.json()


def test_access_and_credentials_validation(api_world):
    admin, member, _, _, _ = api_world
    for login, secret, key, message in (
        ("", PASSWORD, "login", "Введите логин."),
        (" ", PASSWORD, "login", "Введите логин."),
        ("x" * 101, PASSWORD, "login", "Максимум 100 символов."),
        ("admin", "", "password", "Введите пароль."),
        ("admin", "x" * 257, "password", "Максимум 256 символов."),
    ):
        rejects(admin, "POST", "/api/login", {"login": login, "password": secret}, key, message)
    result = rejects(
        admin,
        "POST",
        "/api/login",
        {"login": "admin", "password": "incorrect-fixture-password"},
        "password",
        "Неверный логин или пароль.",
        401,
    )
    assert result["code"] == "invalid_credentials"
    for path in ("/api/invitations/accept", "/api/password-resets/accept"):
        rejects(
            member,
            "POST",
            path,
            {"token": "sample", "password": "abc"},
            "password",
            "Минимум 12 символов.",
        )
        rejects(
            member,
            "POST",
            path,
            {"token": "", "password": PASSWORD},
            "token",
            "Одноразовая ссылка неполная. Попросите администратора выдать новую.",
        )
        rejects(
            member,
            "POST",
            path,
            {"token": "sample", "password": PASSWORD},
            "token",
            "Ссылка недействительна или срок её действия истёк.",
            403,
        )
    rejects(
        admin,
        "POST",
        "/api/setup",
        {"token": " ", "password": PASSWORD},
        "token",
        "Укажите код первоначальной настройки.",
    )
    rejects(
        admin,
        "POST",
        "/api/setup",
        {"token": "invalid", "password": "abc"},
        "password",
        "Минимум 12 символов.",
    )


def test_account_and_runtime_validation(api_world):
    admin, member, _, _, member_id = api_world
    rejects(member, "PATCH", "/api/account", {"display_name": " "}, "display_name", "Введите имя.")
    rejects(
        member,
        "POST",
        "/api/account/password",
        {"current_password": "incorrect", "password": PASSWORD},
        "current_password",
        "Текущий пароль неверен.",
        403,
    )
    rejects(
        member,
        "POST",
        "/api/account/password",
        {"current_password": PASSWORD, "password": "abc"},
        "password",
        "Минимум 12 символов.",
    )
    for login, name, key, text in (
        ("ab", "Имя", "login", "Минимум 3 символов."),
        ("audit user", "Имя", "login", "Логин: 3–100 букв, цифр или символов . @ + - _."),
        ("new-user", " ", "display_name", "Введите имя."),
        ("new-user", "x" * 121, "display_name", "Максимум 120 символов."),
    ):
        rejects(
            admin,
            "POST",
            "/api/admin/invitations",
            {"login": login, "display_name": name},
            key,
            text,
        )
    previous = member.get("/api/schedule").json()
    for interval in (840, 86460, 901, 901.5):
        rejects(
            member,
            "PUT",
            "/api/schedule",
            {"enabled": False, "interval_seconds": interval},
            "interval_seconds",
            "Введите целое число от 15 до 1440.",
        )
    assert member.get("/api/schedule").json() == previous
    for key, bound, low, high in (
        ("search_slots", 17, 1, 16),
        ("chat_slots", 0, 1, 16),
        ("document_slots", 17, 1, 16),
        ("api_slots", 0, 1, 16),
        ("per_user_documents", 5, 1, 4),
        ("daily_calls", 1000001, 0, 1000000),
        ("user_daily_calls", -1, 0, 1000000),
    ):
        rejects(
            admin,
            "PUT",
            "/api/admin/runtime",
            {key: bound},
            key,
            f"Введите целое число от {low} до {high}.",
        )
    rejects(
        admin,
        "PUT",
        f"/api/admin/users/{member_id}/limits",
        {"daily_calls": -1},
        "daily_calls",
        "Введите целое число от 0 до 1000000.",
    )
    assert member.put("/api/schedule", json={"enabled": False, "interval_seconds": 900}).is_success


def test_search_fields_and_cross_field_errors(api_world):
    _, member, _, _, _ = api_world
    url = "/api/search-profile"
    existing = member.get(url).json()
    original = {"role_keywords": ["QA engineer"]}
    payload = {"expected_version": existing["version"]}
    cases = [
        ({"role_keywords": []}, "role_keywords", "Укажите хотя бы одну роль."),
        ({"source_queries": [str(i) for i in range(9)]}, "source_queries", "Максимум 8 значений."),
        ({"workplace_types": []}, "workplace_types", "Выберите хотя бы один формат работы."),
        ({"working_languages": ["XX"]}, "working_languages", "Выберите русский или английский."),
        ({"min_cv_score": 0}, "min_cv_score", "Введите целое число от 1 до 10."),
        ({"min_cv_score": 11}, "min_cv_score", "Введите целое число от 1 до 10."),
        ({"min_cv_score": 3.5}, "min_cv_score", "Введите целое число от 1 до 10."),
        ({"min_score": None}, "min_score", "Введите целое число от 0 до 100."),
        ({"min_score": 101}, "min_score", "Введите целое число от 0 до 100."),
        ({"min_score": 34.5}, "min_score", "Введите целое число от 0 до 100."),
        (
            {"availability": {"zone": "Europe/Sample", "start": "09:00", "end": "10:00"}},
            "availability.zone",
            "Укажите часовой пояс, например Europe/Belgrade.",
        ),
        (
            {"availability": {"zone": "UTC", "start": "", "end": "10:00"}},
            "availability.start",
            "Укажите время в формате ЧЧ:ММ.",
        ),
        (
            {"availability": {"zone": "UTC", "start": "09:00", "end": "25:00"}},
            "availability.end",
            "Укажите время в формате ЧЧ:ММ.",
        ),
        (
            {"availability": {"zone": "UTC", "start": "09:00", "end": "09:00"}},
            "availability.end",
            "Начало и конец доступности должны различаться.",
        ),
        (
            {"preferred_place_ids": ["country:DE"], "excluded_place_ids": ["country:DE"]},
            "excluded_place_ids",
            "Локация уже включена в предпочтения.",
        ),
    ]
    for field in (
        "role_keywords",
        "excluded_title_keywords",
        "preferred_seniority",
        "focus_qa_keywords",
        "domain_keywords",
        "skill_keywords",
    ):
        cases.append(({field: ["x" * 121]}, field, LONG_TERM))
    for field in (
        "remote_place_ids",
        "hybrid_place_ids",
        "office_place_ids",
        "preferred_place_ids",
        "excluded_place_ids",
    ):
        cases.append(
            ({field: ["city:validation-fixture"]}, field, "Выберите локацию из подсказок.")
        )
    for data, field, message in cases:
        rejects(member, "PUT", url, {**payload, "profile": {**original, **data}}, field, message)
    rejects(
        member,
        "PUT",
        url,
        {**payload, "profile": original, "create": True, "name": " "},
        "name",
        "Введите имя варианта.",
    )
    assert member.get(url).json() == existing
    saved = member.put(url, json={**payload, "profile": {**original, "min_score": 0}})
    assert saved.is_success
    assert saved.json()["profile"]["min_cv_score"] == 1


def test_sources_and_csv_validation(api_world):
    _, member, _, _, _ = api_world
    route = "/api/sources"
    board = {"token": "test-board", "region": "global", "name": "Компания"}
    for config, key, message in (
        ({"token": ""}, "token", "Введите идентификатор доски."),
        (
            {"token": "https://jobs.lever.co/board"},
            "token",
            "До 80 латинских букв, цифр, дефисов или подчёркиваний.",
        ),
        ({"region": "other"}, "region", "Выберите регион источника из списка."),
        (
            {"name": "x" * 121},
            "name",
            "Название компании: максимум 120 символов без управляющих знаков.",
        ),
        ({"tags": ["x"] * 13}, "tags", "Укажите не более 12 тегов."),
        ({"tags": ["x" * 121]}, "tags", "Каждый тег: от 1 до 120 символов без управляющих знаков."),
    ):
        rejects(
            member,
            "POST",
            route,
            {"kind": "lever", "config": {**board, **config}},
            f"config.{key}",
            message,
        )
    rejects(
        member, "POST", route, {"kind": "unknown"}, "kind", "Выберите поддерживаемый тип источника."
    )
    rejects(
        member,
        "POST",
        route,
        {"kind": "telegram", "config": {"handle": "@abc"}},
        "config.handle",
        "Имя канала: 5–32 латинских букв, цифр или подчёркиваний.",
    )
    rejects(member, "POST", f"{route}/resolve", {"url": " "}, "url", "Введите ссылку.")
    rejects(
        member,
        "POST",
        route,
        {"kind": "directory", "config": {"url": "https://airtable.com/appPrivate"}},
        "config.url",
        "Укажите публичную ссылку на каталог Google Sheets, Airtable или Buildin.",
    )
    rejects(
        member,
        "POST",
        f"{route}/import/link",
        {"url": "https://example.test/source"},
        "url",
        "Укажите публичную ссылку на каталог Google Sheets, Airtable или Buildin.",
    )
    added = member.post(route, json={"kind": "lever", "config": board}).json()
    rejects(
        member,
        "PATCH",
        f"{route}/{added['id']}",
        {"expected_version": added["version"], "config": {**board, "token": " "}},
        "config.token",
        "Введите идентификатор доски.",
    )
    rejects(
        member,
        "POST",
        f"{route}/import",
        {"items": []},
        "items",
        "Выберите хотя бы одну строку для импорта.",
    )
    valid_csv = b"Company,URL\nExample,https://jobs.lever.co/fixture"
    for name, content, message in (
        ("rows.txt", valid_csv, "Выберите файл CSV."),
        ("rows.csv", b"", "Файл CSV пуст."),
        ("rows.csv", b"x" * (256 * 1024 + 1), "Максимальный размер CSV — 256 КБ."),
        ("rows.csv", b"Company\nExample", "В CSV нужны колонки «Компания» и «Ссылка»."),
    ):
        result = member.post(f"{route}/import/file", files={"file": (name, content)})
        assert result.status_code == 422
        assert result.json()["fields"] == {"file": message}
    data = b"Company,URL\nBroken,\n,https://jobs.lever.co/fixture"
    result = member.post(f"{route}/import/file", files={"file": ("rows.csv", data)})
    assert result.status_code == 200
    assert [(x["status"], x["message"]) for x in result.json()["items"]] == [
        ("invalid", "Укажите карьерную страницу."),
        ("new", "Готов к добавлению."),
    ]


def test_vacancy_preview_and_save_validate_same_url(api_world):
    _, member, _, _, _ = api_world
    route = "/api/manual-jobs"
    base = {
        "title": "QA",
        "company": "Компания",
        "description": "Описание задач тестировщика и требования к роли.",
        "request_id": "validation-test",
    }
    for url in ("not-a-url", "http://example.test/job"):
        rejects(member, "POST", f"{route}/preview", {"url": url}, "url", HTTPS_REQUIRED)
        rejects(member, "POST", route, {**base, "url": url}, "url", HTTPS_REQUIRED)
    rejects(member, "POST", f"{route}/preview", {"url": ""}, "url", "Введите ссылку.")
    for key, value, message in (
        ("description", "Кратко", "Минимум 40 символов."),
        ("description", " ", "Введите описание вакансии."),
        ("description", "x" * 60001, "Максимум 60000 символов."),
        ("title", " ", "Введите название вакансии."),
        ("company", " ", "Введите название компании."),
        ("title", "x" * 241, "Максимум 240 символов."),
        ("company", "x" * 241, "Максимум 240 символов."),
        ("location", "x" * 241, "Максимум 240 символов."),
        ("url", "x" * 2049, "Максимум 2048 символов."),
    ):
        rejects(member, "POST", route, {**base, key: value}, key, message)
    assert member.post(route, json={**base, "location": " "}).status_code == 201


def test_cv_and_chat_field_errors_preserve_draft(api_world):
    _, member, _, _, _ = api_world
    route = "/api/template-drafts"
    for name in ("invalid.pdf", "invalid.docx"):
        invalid = member.post(route, files={"file": (name, b"plain text")})
        assert invalid.status_code == 422
        assert invalid.json()["fields"] == {
            "file": "Не удалось прочитать файл. Загрузите исправный PDF или DOCX."
        }
    path = Path(__file__).parent / "fixtures/candidate.docx"
    valid = member.post(route, files={"file": (path.name, path.read_bytes())})
    draft = valid.json()
    endpoint = f"{route}/{draft['id']}"
    source = draft["facts"][0]
    for text, message in (
        (" ", "Введите факт или удалите строку."),
        ("x" * 6001, "Максимум 6000 символов."),
    ):
        rejects(
            member,
            "PATCH",
            endpoint,
            {"facts": [{**source, "text": text}]},
            "facts.0.text",
            message,
        )
    assert member.patch(endpoint, json={"facts": [{**source, "text": "x" * 6000}]}).is_success
    rejects(
        member,
        "PATCH",
        endpoint,
        {"facts": [source], "instructions": "x" * 6001},
        "instructions",
        "Максимум 6000 символов.",
    )
    rejects(
        member,
        "POST",
        f"{endpoint}/activate",
        {"expected_version": None, "confirmed": False},
        "confirmed",
        "Подтвердите достоверность фактов.",
    )
    assert member.get("/api/profile").json()["active"] is None
    convo = member.post("/api/conversations", json={"template_id": draft["id"]}).json()
    for text, message in (
        ("", "Введите сообщение."),
        (" ", "Введите сообщение."),
        ("x" * 6001, "Максимум 6000 символов."),
    ):
        rejects(
            member,
            "POST",
            f"/api/conversations/{convo['id']}/messages",
            {"text": text, "request_id": "invalid"},
            "text",
            message,
        )
