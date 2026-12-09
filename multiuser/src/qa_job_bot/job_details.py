from __future__ import annotations

import re


def extract_details(
    description: str, title: str = "", *, max_section_items: int | None = 12
) -> dict[str, list[str]]:
    details: dict[str, list[str]] = {
        "languages": [],
        "programming_languages": [],
        "qa_types": [],
        "responsibilities": [],
        "requirements": [],
    }
    headings = {
        "responsibilities": r"^(?:(?:(?:key|main|core|primary)\s+)?responsibilities|"
        r"what you(?:'ll| will) do|your (?:tasks|role)|"
        r"обязанности|задачи|что (?:делать|предстоит делать)|"
        r"обов['’]язки|завдання|що ви будете робити)\s*$",
        "requirements": r"^(?:(?:(?:key|technical|essential)\s+)?requirements|"
        r"(?:(?:required|minimum|basic|essential)\s*)?qualifications|"
        r"what (?:we(?:'re| are) looking for|you bring)|"
        r"требования|что (?:нужно|ожидаем)|навыки|must[ -]have|required skills|вимоги|навички)\s*$",
        "preferred_requirements": r"^(?:nice[ -]to[ -]have|"
        r"(?:preferred|desired)\s*qualifications|хорошо,? если есть|будет плюсом|"
        r"буде (?:перевагою|плюсом)|бажані вимоги)\s*$",
    }
    current = ""
    separated = False
    for raw_line in description.splitlines():
        line = raw_line.strip(" \t•*–—-#")
        if not line:
            separated = True
            continue
        label, *body = re.split(r"[:：]", line, maxsplit=1)
        label = label.strip(" *")
        heading = next(
            (key for key, pattern in headings.items() if re.match(pattern, label, re.I)),
            "",
        )
        if heading:
            current = heading
            details.setdefault(heading, [])
            separated = False
            line = body[0].strip(" \t•*") if body else ""
            if not line:
                continue
        if separated and not re.match(r"^\s*(?:[•*–—-]\s|\d+[.)]\s)", raw_line):
            current = ""
        separated = False
        if re.match(
            r"^(?:(?:benefits|culture(?:\s*(?:&|and)\s*benefits)?|"
            r"hiring process|recruitment process|about (?:us|(?:the )?company)|"
            r"we offer|what we offer|"
            r"compensation|salary|perks|(?:how to|ready to) apply|equal[ -]opportunity|"
            r"условия|культура и преимущества|этапы (?:найма|отбора)|"
            r"о компании|мы предлагаем|про компанію|ми пропонуємо|умови)\b|"
            r"apply(?: now| today)?\s*[:：]?\s*$)",
            line,
            re.I,
        ):
            current = ""
        elif current and (max_section_items is None or len(details[current]) < max_section_items):
            details[current].append(line[:1200])
        if re.search(
            r"\b(?:English|German|French|Spanish|Serbian|Russian|Ukrainian)\b|"
            r"английск|немецк|французск|испанск|сербск|русск|украинск|українськ",
            line,
            re.I,
        ):
            details["languages"].append(line[:350])
    text = f"{title}\n{description}"
    stack_text = re.sub(r"\bgo\s+(?:to|through|ahead|back|on|live|into)\b", "", text, flags=re.I)
    for language in (
        "Python",
        "TypeScript",
        "JavaScript",
        "Java",
        "C#",
        "C++",
        "Kotlin",
        "Go",
        "SQL",
    ):
        if re.search(rf"(?<!\w){re.escape(language)}(?!\w)", stack_text) or (
            language == "Go" and re.search(r"\bGolang\b", text, re.I)
        ):
            details["programming_languages"].append(language)
    for label, pattern in {
        "Manual": r"\bmanual (?:qa|test(?:ing|er)?)\b|ручн\w* тестирован",
        "Auto": r"\b(?:test automation|automation (?:qa|test)|automated test|sdet)\b|"
        r"автоматизац\w* тест",
        "Fullstack": r"\bfull[ -]?stack (?:qa|test)\b",
        "AI": r"\b(?:ai|llm|genai|machine learning) (?:test(?:ing|er)?|quality|eval\w*)\b|"
        r"тестирован\w* (?:ии|ai|llm)",
    }.items():
        if re.search(pattern, text, re.I):
            details["qa_types"].append(label)
    return {key: list(dict.fromkeys(values)) for key, values in details.items()}
