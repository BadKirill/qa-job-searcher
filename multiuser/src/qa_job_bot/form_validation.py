from pydantic_core import PydanticCustomError

from qa_job_bot.web_store import StoreError

DOCUMENT_ISSUES = {
    "pdf_ocr_limit": "Для распознавания оставьте до трёх страниц или загрузите PDF с текстом.",
    "pdf_ocr_unreadable": (
        "Не удалось надёжно распознать текст. Загрузите PDF с выделяемым текстом или DOCX."
    ),
    "ocr_unavailable": "Распознавание недоступно. Повторите позже или загрузите DOCX.",
    "pdf_columns": "В PDF несколько колонок. Загрузите одноколоночный PDF или DOCX.",
    "pdf_font": "Не удалось распознать часть символов. Смените шрифт в PDF или загрузите DOCX.",
    "pdf_text_required": (
        "Не на всех страницах PDF есть текст. Удалите пустые страницы "
        "или загрузите CV с выделяемым текстом."
    ),
    "docx_text_required": "В DOCX нет текста. Загрузите CV с выделяемым текстом.",
    "encrypted_pdf": "PDF зашифрован. Загрузите копию без защиты паролем.",
    "active_pdf": "В PDF есть неподдерживаемые действия или вложения. Сохраните копию без них.",
    "unsafe_docx": (
        "В DOCX есть скрытое или небезопасное содержимое. Загрузите копию без него "
        "или экспортируйте CV в PDF."
    ),
    "pdf_page_limit": "Загрузите PDF, в котором не больше 20 страниц.",
    "document_text_limit": "Сократите CV до 100 000 символов и 500 текстовых блоков.",
    "document_complexity": (
        "Файл слишком сложный для обработки. Упростите оформление или уменьшите размер изображений."
    ),
    "parser_unavailable": "Сервис чтения CV временно недоступен. Попробуйте ещё раз позже.",
}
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
