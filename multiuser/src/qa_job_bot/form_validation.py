from pydantic_core import PydanticCustomError

from qa_job_bot.web_store import StoreError

REQUIRED = {
    "login": "Введите логин.",
    "password": "Введите пароль.",
    "current_password": "Введите текущий пароль.",
    "display_name": "Введите имя.",
    "name": "Введите имя варианта.",
    "token": "Укажите код первоначальной настройки.",
    "role_keywords": "Укажите хотя бы одну роль.",
    "workplace_types": "Выберите хотя бы один формат работы.",
    "title": "Введите название вакансии.",
    "company": "Введите название компании.",
    "description": "Введите описание вакансии.",
    "url": "Введите ссылку.",
    "file": "Выберите файл.",
    "text": "Введите сообщение.",
    "facts": "Добавьте хотя бы один факт.",
    "facts.text": "Введите факт или удалите строку.",
    "items": "Выберите хотя бы одну строку для импорта.",
    "availability.zone": "Укажите часовой пояс.",
}
NUMBERS = {
    "min_cv_score": (1, 10),
    "min_score": (0, 100),
    "interval_seconds": (15, 1440),
    "search_slots": (1, 16),
    "chat_slots": (1, 16),
    "document_slots": (1, 16),
    "api_slots": (1, 16),
    "per_user_documents": (1, 4),
    "daily_calls": (0, 1000000),
    "user_daily_calls": (0, 1000000),
}
CHOICES = {
    "kind": "Выберите поддерживаемый тип источника.",
    "workplace_types": "Выберите удалённую работу, гибрид или офис.",
    "working_languages": "Выберите русский или английский.",
    "confirmed": "Подтвердите достоверность фактов.",
    "enabled": "Укажите, включён ли автоматический поиск.",
    "availability": "Укажите часовой пояс, начало и конец доступности.",
}


def field_error(name, message, status=422, *, code=None):
    return StoreError(message, status, code=code, fields={name: message})


def validation_issue(message, field=""):
    return PydanticCustomError("form_value", "{message}", {"message": message, "field": field})


def issue_message(field, issue):
    kind = issue["type"]
    bounds = issue.get("ctx", {})
    if kind == "form_value":
        return bounds["message"]
    if field in NUMBERS:
        low, high = NUMBERS[field]
        return f"Введите целое число от {low} до {high}."
    if field in {"availability.start", "availability.end"}:
        return "Укажите время в формате ЧЧ:ММ."
    if kind == "string_too_short" and bounds["min_length"] > 1:
        return f"Минимум {bounds['min_length']} символов."
    if kind == "string_too_long":
        return f"Максимум {bounds['max_length']} символов."
    if kind in {"missing", "too_short", "string_too_short"}:
        return REQUIRED.get(field, "Заполните поле.")
    if kind == "too_long":
        return f"Максимум {bounds['max_length']} значений."
    if kind == "bool_type":
        return CHOICES.get(field, "Укажите, включена ли настройка.")
    if kind == "extra_forbidden":
        return "Этот параметр нельзя передавать."
    return CHOICES.get(field, "Проверьте формат значения.")


def error_fields(issues, *, access_link=False):
    fields = {}
    for issue in issues:
        path = list(issue["loc"][1:])
        if path[:1] == ["profile"]:
            path.pop(0)
        target = issue.get("ctx", {}).get("field") if issue["type"] == "form_value" else None
        names = [str(part) for part in path if not isinstance(part, int)]
        field = ".".join([*names, target] if target else names)
        if field:
            key = f"facts.{path[1]}.text" if names == ["facts", "text"] else field
            missing_token = (
                access_link
                and field == "token"
                and issue["type"]
                in {
                    "missing",
                    "string_too_short",
                }
            )
            fields.setdefault(
                key,
                "Одноразовая ссылка неполная. Попросите администратора выдать новую."
                if missing_token
                else issue_message(field, issue),
            )
    return fields
