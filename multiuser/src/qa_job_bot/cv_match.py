import re
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass
from datetime import date
from decimal import Decimal
from fractions import Fraction
from typing import Literal, TypedDict

from qa_job_bot.job_details import extract_details
from qa_job_bot.job_language import OPTIONAL_WORDS, REQUIRED_WORDS, team_language_declarations
from qa_job_bot.matching import SKILL_ALIASES, affirmed_terms
from qa_job_bot.models import utcnow
from qa_job_bot.qa_skills import SCOPE_START, normalize_skill, skill_segments
from qa_job_bot.search_models import search_examples

MatchKey = Literal["role", "experience", "skills", "languages"]
RequiredStatus = Literal["met", "below", "unconfirmed"]


class MatchBlock(TypedDict):
    key: MatchKey
    score: int | None
    cv: list[str]
    vacancy: list[str]
    explanation: str
    required_status: RequiredStatus | None


class MatchAssessment(TypedDict):
    score: int | None
    blocks: list[MatchBlock]
    unchecked_requirements: list[str]


@dataclass(frozen=True)
class Evidence:
    text: str
    kind: str = ""
    section: str = ""


@dataclass(frozen=True)
class PreparedCv:
    evidence: list[Evidence]
    skills: dict[str, str]
    skill_quotes: list[str]
    languages: dict[str, tuple[int | None, str]]


CLAUSES = re.compile(r"[;\n•]+|(?<!\b[A-Z][a-z]{2}\.)(?<=[.!?])\s+(?=[A-ZА-ЯЁІЇЄ0-9])")
DENIAL = re.compile(
    r"\b(?:without|never|no(?![ -]code\b)|not(?!\s+only\b)|lack\w*|без|нет|"
    r"не\s+(?:использу\w*|знаю|владею|потріб\w*|работал\w*|требу\w*))\b",
    re.I,
)
EXPERIENCE_SECTION = re.compile(
    r"^(?:(?:professional\s+|work\s+)?experience|employment(?: history)?|"
    r"(?:профессиональный\s+)?опыт(?: работы)?|досвід(?: роботи)?)$",
    re.I,
)
LANGUAGE_SECTION = re.compile(r"^(?:languages?|языки?|мови)\b", re.I)
INLINE_LANGUAGE_LIST = re.compile(r"^(?:languages?|языки?|мови)\s*:\s*(?=\S)", re.I)
SECTION_BOUNDARIES = re.compile(
    r"^(?:languages?|education|(?:technical\s+)?skills|certifications?|training|projects|"
    r"publications|summary|profile|about me|языки?|образование|навыки|сертификаты|"
    r"проекты|обо мне|мови|освіта|навички|сертифікати|проєкти|про мене)$",
    re.I,
)
SENIORITY = {
    "junior": 1,
    "jr": 1,
    "младший": 1,
    "младшая": 1,
    "молодший": 1,
    "mid": 2,
    "mid level": 2,
    "middle": 2,
    "medior": 2,
    "средний": 2,
    "senior": 3,
    "sr": 3,
    "старший": 3,
    "старшая": 3,
    "lead": 4,
    "staff": 4,
    "principal": 4,
    "ведущий": 4,
    "ведущая": 4,
    "head": 5,
    "director": 5,
    "руководитель": 5,
    "директор": 5,
}
SENIORITY_PATTERN = re.compile(
    r"\b(?:"
    + "|".join(re.escape(level) for level in sorted(SENIORITY, key=len, reverse=True))
    + r")\b"
)
ROLE_GROUPS = {
    "product designer": (
        "product designer",
        "digital product designer",
        "designer product",
        "продуктовый дизайнер",
        "дизайнер продукта",
        "продуктовий дизайнер",
    ),
    "ux designer": (
        "ux designer",
        "ui designer",
        "ui ux designer",
        "ux ui designer",
        "interaction designer",
        "user experience designer",
        "user interface designer",
        "design system designer",
        "ux дизайнер",
        "ui дизайнер",
        "дизайнер интерфейсов",
        "дизайнер взаимодействия",
    ),
    "qa": (
        "qa",
        "qa engineer",
        "quality assurance engineer",
        "software tester",
        "test engineer",
        "тестировщик",
        "инженер по тестированию",
        "тестувальник",
        "software qa",
    ),
    "manual qa": (
        "manual qa",
        "manual tester",
        "manual test engineer",
        "manual qa engineer",
        "ручной тестировщик",
        "мануальный тестировщик",
    ),
    "qa automation": (
        "qa automation",
        "automation qa",
        "qa automation engineer",
        "test automation engineer",
        "automation test engineer",
        "sdet",
        "software development engineer in test",
        "инженер по автоматизации тестирования",
    ),
    "fullstack qa": ("fullstack qa", "full stack qa", "full stack qa engineer"),
    "backend": ("backend engineer", "backend developer", "back end engineer", "back end developer"),
    "frontend": (
        "frontend engineer",
        "frontend developer",
        "front end engineer",
        "front end developer",
    ),
    "software engineer": (
        "software engineer",
        "software developer",
        "разработчик программного обеспечения",
    ),
    "fullstack developer": ("fullstack developer", "full stack developer", "full stack engineer"),
}
ROLE_FAMILIES = {
    role: family
    for family, roles in {
        "design": ("product designer", "ux designer"),
        "qa": ("qa", "manual qa", "qa automation", "fullstack qa"),
        "software": ("backend", "frontend", "software engineer", "fullstack developer"),
    }.items()
    for role in roles
}
ROLE_ALIASES = {term: role for role, terms in ROLE_GROUPS.items() for term in terms}
ROLE_TERMS = re.compile(
    r"\b(?:"
    + "|".join(map(re.escape, sorted(ROLE_ALIASES, key=lambda term: (-len(term), term))))
    + r")\b"
)
ROLE_PREFIX = re.compile(r"^(?:(?:i )?(?:worked|working) as|(?:i am|i m)|работал\w* как)\s+")
ROLE_SUFFIX = re.compile(
    r"\s+(?:at|в|у|with building|building|with|specializing|focused|designing|developing|"
    r"testing|responsible|working)\b"
)
ROLE_STOP = re.compile(r"[\n|·,;(@]")
WORK_FORMAT = (
    r"(?:fully\s+remote|remote|hybrid|on[ -]site|full[ -]time|part[ -]time|contract|"
    r"удал[её]нно|гибрид|офис|полная занятость|віддалено|гібрид)"
)
ROLE_FORMAT_SUFFIX = re.compile(
    rf"\s*(?:\({WORK_FORMAT}\)|(?:[|·,]|\s[-–—])\s*{WORK_FORMAT})\s*$", re.I
)
VACANCY_SKILL_CONTEXT = re.compile(
    r"^(?:(?:you (?:will|have)|you['’]ll|we (?:want|need|expect))\s+)?"
    r"(?:hands[- ]on|experience|expertise|proficien\w*|knowledge|familiarity|skills|tools|stack|"
    r"ability|strong|good|must|know|build|design|test|automate|use|"
    r"опыт|знани\w*|владени\w*|навыки|стек|досвід|знання|навички)\b",
    re.I,
)
EXPLICIT_REQUIREMENT = re.compile(
    r"\b(?:must|require[ds]|mandatory|essential|minimum|обязател\w*|требуется|"
    r"обов[’']язков\w*|потрібно)\b",
    re.I,
)
REQUIREMENT_HEADER = re.compile(
    r"(?:must[ -]have|(?:\w+\s+)?(?:requirements|qualifications))\s*:?", re.I
)
REQUIREMENT_CLAUSE_BREAK = re.compile(r";(?![ \t]*(?:and|or|и|или|та|або)\b)[ \t]*", re.I)
UNSUPPORTED_REQUIREMENT = re.compile(
    r"\b(?:degree|diploma|certification|certified|clearance|work authorization|visa|license|"
    r"диплом\w*|сертификат\w*|разрешение на работу|дозвіл на роботу)\b",
    re.I,
)
CANDIDATE_SKILL_BOUNDARY = re.compile(r"[,.]?\s+(?:and|but|а|но|але)\s+(?=(?:i|я)\s)", re.I)
CANDIDATE_SKILL_NON_EVIDENCE = re.compile(
    r"^(?:(?:(?:my|our|the|previous)\s+)?(?:team|colleagues|coworkers|company|employer)\s+"
    r"(?:(?:has|have|had)\s+)?(?:uses?|used|works?|worked|built|runs?|ran|implemented|"
    r"maintains?|maintained|adopted|leverages?|leveraged)\b|"
    r"(?:(?:моя|наша)\s+команда|коллеги|колеги)\s+(?:использу\w*|использовал\w*|"
    r"работа\w*|разрабатыва\w*|використов\w*|працю\w*)\b)|"
    r"\b(?:(?:want|plan|hope)\s+to\s+(?:learn|study)|(?:хочу|планирую|планую)\s+"
    r"(?:изучить|освоить|вивчити))\b",
    re.I,
)
ALTERNATIVE = re.compile(r"\s+(?:or|или|або)\s+|\s+/\s+", re.I)
YEARS_COUNT = r"(?P<years>\d{1,2}(?:[.,]\d+)?)(?:\s*\+|\s*[–—-]\s*\d{1,2})?"
YEARS_UNIT = r"(?:years?|лет|года?|років|роки?)"
EXPERIENCE_NUMBER = re.compile(rf"(?<![\w.]){YEARS_COUNT}\s*{YEARS_UNIT}\b", re.I)
EXPERIENCE_CONTEXT = re.compile(
    r"\b(?:experience|work(?:ing)?|опыт\w*|стаж\w*|досвід\w*|років роботи)\b", re.I
)
EXPERIENCE_SCOPE = re.compile(
    r"\b(?:experience|опыт\w*|досвід\w*)\s+(?:in|with|as|of|в|у|з|с|на)\s+"
    r"(?P<scope>(?:(?!and\b|or\b|или\b|або\b)[a-zа-яіїєё]+[ +#-]*){1,5})",
    re.I,
)
YEAR = r"(?:19\d{2}|20\d{2})"
MONTH = r"(?:0?[1-9]|1[0-2])"
MONTH_NAMES = (
    "january",
    "february",
    "march",
    "april",
    "may",
    "june",
    "july",
    "august",
    "september",
    "october",
    "november",
    "december",
)
NAMED_MONTH = re.compile("|".join(rf"{name}|{name[:3]}\.?" for name in MONTH_NAMES), re.I)
DATE_TERM = rf"(?:{YEAR}[-/.]{MONTH}|{MONTH}[./]{YEAR}|(?:{NAMED_MONTH.pattern})\s+{YEAR}|{YEAR})"
CURRENT = r"(?:present|current|now|настоящее время|настоящее|сейчас|дотепер|нині)"
EMPLOYMENT_PERIOD = re.compile(
    rf"(?<!\d)(?P<start>{DATE_TERM})\s*(?:[–—-]|to|по|до)\s*"
    rf"(?P<end>{DATE_TERM}|{CURRENT})(?!\d)",
    re.I,
)
DATE_PARTS = re.compile(rf"{YEAR}|{MONTH}")
LANGUAGE_NAMES = {
    "en": r"english|английск\w*|англійськ\w*",
    "ru": r"russian|русск\w*|російськ\w*",
    "uk": r"ukrainian|украинск\w*|українськ\w*",
    "de": r"german|немецк\w*|німецьк\w*",
    "fr": r"french|французск\w*|французьк\w*",
    "es": r"spanish|испанск\w*|іспанськ\w*",
    "sr": r"serbian|сербск\w*|сербськ\w*",
    "it": r"italian|итальянск\w*|італійськ\w*",
    "pt": r"portuguese|португальск\w*|португальськ\w*",
    "pl": r"polish|польск\w*|польськ\w*",
    "tr": r"turkish|турецк\w*|турецьк\w*",
    "nl": r"dutch|голландск\w*|нидерландск\w*|нідерландськ\w*",
    "cs": r"czech|чешск\w*|чеськ\w*",
    "zh": r"chinese|mandarin|китайск\w*|китайськ\w*",
    "ja": r"japanese|японск\w*|японськ\w*",
    "ko": r"korean|корейск\w*|корейськ\w*",
    "ar": r"arabic|арабск\w*|арабськ\w*",
    "hi": r"hindi|хинди|гінді",
}
LANGUAGES = re.compile(
    r"\b(?:"
    + "|".join(f"(?P<{code}>{pattern})" for code, pattern in LANGUAGE_NAMES.items())
    + r")\b",
    re.I,
)
LEVEL_NAMES = {
    "a1": r"a1|beginner|elementary|начальн\w*|початков\w*",
    "a2": r"a2|pre[ -]intermediate|basic|базов\w*",
    "b1": r"b1|intermediate|conversational|разговорн\w*",
    "b2": r"b2|upper[ -]intermediate|professional working proficiency|выше среднего",
    "c1": r"c1|advanced|fluen(?:t|cy)|свободн\w*|просунут\w*|продвинут\w*",
    "c2": r"c2|native|bilingual|родно\w*|рідн\w*",
}
LEVELS = re.compile(
    r"\b(?:"
    + "|".join(f"(?P<{level}>{pattern})" for level, pattern in reversed(LEVEL_NAMES.items()))
    + r")\b",
    re.I,
)
LANGUAGE_CONTEXT = re.compile(
    r"\b(?:market\w*|citizens?\w*|client\w*|customer\w*|content|locali[sz]ation|"
    r"рын\w*|граждан\w*|клиент\w*|контент\w*)\b",
    re.I,
)
LANGUAGE_GROUP_SPLIT = re.compile(r",\s*|\s+(?:and|и|та)\s+|\s*&\s*", re.I)
LANGUAGE_CONTEXT_WORD = re.compile(r"\b(?:languages?|speaking|язык\w*|мова|мови)\b", re.I)

SKILL_VOCABULARY = {
    normalize_skill(term)
    for profile in search_examples()["items"].values()
    for field in ("skill_keywords", "focus_qa_keywords")
    for term in profile[field]
}
SKILL_TERMS = (
    SKILL_VOCABULARY
    | SKILL_ALIASES.keys()
    | {
        "c#",
        "c++",
        "salesforce",
        "hubspot",
        "adobe photoshop",
        "adobe illustrator",
    }
)
SKILL_PATTERN = re.compile(
    r"(?<![\w+#])(?:"
    + "|".join(re.escape(term) for term in sorted(SKILL_TERMS, key=lambda term: (-len(term), term)))
    + r")(?![\w+#])"
)
EXPLICIT_SKILLS = re.compile(
    r"^(?:skills|tools|stack|навыки|инструменты|стек|навички)\s*:\s*", re.I
)
SKILL_LIST_SPLIT = re.compile(r",\s*|\s+(?:and|и|та)\s+|\s*&\s*", re.I)
EXPLICIT_SKILL_NAME = re.compile(r"[a-zа-яіїєё][\w.+#/-]*(?: [a-zа-яіїєё][\w.+#/-]*){0,3}", re.I)
SKILL_PLACEHOLDER = re.compile(r"^(?:or equivalent|equivalent|a plus|etc|similar|аналог\w*)$", re.I)


def distinct(items: Iterable[str]) -> list[str]:
    return list(dict.fromkeys(item for item in items if item))


def block(key: MatchKey, score, cv, vacancy, explanation, required_status=None) -> MatchBlock:
    candidate_quotes = distinct(cv)
    vacancy_quotes = distinct(vacancy)
    if max(len(candidate_quotes), len(vacancy_quotes)) > 12:
        explanation += " Показаны первые 12 фрагментов с каждой стороны."
    return {
        "key": key,
        "score": score,
        "cv": [item if len(item) <= 350 else item[:349] + "…" for item in candidate_quotes[:12]],
        "vacancy": [item if len(item) <= 350 else item[:349] + "…" for item in vacancy_quotes[:12]],
        "explanation": explanation,
        "required_status": required_status,
    }


def combine_required(statuses: Iterable[RequiredStatus]) -> RequiredStatus | None:
    states = set(statuses)
    return next((state for state in ("below", "unconfirmed", "met") if state in states), None)


def candidate_evidence(facts: Sequence[Mapping]) -> list[Evidence]:
    evidence = []
    section = ""
    for fact in facts:
        if fact.get("confirmed", True) is not True:
            continue
        text = fact["text"].strip()
        kind = fact.get("kind", "body")
        section_name = text.strip(": ")
        if (
            kind == "heading"
            or EXPERIENCE_SECTION.fullmatch(section_name)
            or SECTION_BOUNDARIES.fullmatch(section_name)
        ):
            section = section_name
            if not INLINE_LANGUAGE_LIST.match(text):
                continue
        if kind in {"title", "contact"}:
            continue
        for clause in CLAUSES.split(text):
            if clean := clause.strip(" \t•*#–—-"):
                evidence.append(Evidence(clean, kind, section))
    return evidence


def points(value: Fraction | int) -> int:
    return max(1, min(10, int(value + Fraction(1, 2))))


def role_parts(value: str) -> tuple[str, int | None]:
    while stripped := ROLE_FORMAT_SUFFIX.sub("", value):
        if stripped == value:
            break
        value = stripped
    text = normalize_skill(value)
    text = ROLE_PREFIX.sub("", text)
    levels = [SENIORITY[match[0]] for match in SENIORITY_PATTERN.finditer(text)]
    role = " ".join(SENIORITY_PATTERN.sub("", text).split())
    return ROLE_ALIASES.get(role, role), max(levels, default=None)


def role_quote(line: Evidence, target: str) -> tuple[str, int | None] | None:
    if DENIAL.search(line.text):
        return None
    prefix = ROLE_STOP.split(line.text, 1)[0]
    prefix = ROLE_SUFFIX.split(prefix, 1)[0]
    role, level = role_parts(prefix)
    if not role or (line.kind != "role" and role != target and role not in ROLE_GROUPS):
        return None
    return role, level


def compare_roles(candidate, target, candidate_level, target_level):
    if candidate == target:
        if target_level is not None and candidate_level is None:
            return 8, "Должность совпадает, уровень в CV не указан."
        if target_level is not None and candidate_level < target_level:
            return 6, "Должность совпадает, указанный уровень ниже требуемого."
        return 10, "Подтверждена та же должность. Указанный грейд учтён."
    if ROLE_FAMILIES.get(candidate) and ROLE_FAMILIES.get(candidate) == ROLE_FAMILIES.get(target):
        return 6, "В CV подтверждена смежная специализация."
    return 1, "Среди подтверждённых должностей совпадение не найдено."


def role_block(title, evidence):
    target, target_level = role_parts(title)
    roles = [
        (*compare_roles(role, target, level, target_level), line.text)
        for line in evidence
        if (result := role_quote(line, target))
        for role, level in (result,)
    ]
    if not target or not roles:
        explanation = (
            "Должность вакансии не указана."
            if not target
            else ("В CV нет подтверждённой должности для сравнения.")
        )
        return block("role", None, [], [title], explanation)
    score, explanation, _ = max(roles, key=lambda part: part[0])
    return block(
        "role", score, [text for value, _, text in roles if value == score], [title], explanation
    )


def vacancy_lines(description):
    details = extract_details(description)
    preferred = details.get("preferred_requirements", [])
    required = [line for line in details["requirements"] if not OPTIONAL_WORDS.search(line)]
    mandatory = required.copy()
    optional = [line for line in details["requirements"] if OPTIONAL_WORDS.search(line)] + preferred
    for line in description[:20000].splitlines():
        clean = line.strip(" \t•*#–—-")
        if OPTIONAL_WORDS.search(clean):
            optional.append(clean)
        elif clean not in preferred and (
            REQUIRED_WORDS.search(clean)
            or VACANCY_SKILL_CONTEXT.match(clean)
            or EXPLICIT_REQUIREMENT.search(clean)
        ):
            required.append(clean)
            if EXPLICIT_REQUIREMENT.search(clean) and not REQUIREMENT_HEADER.fullmatch(clean):
                mandatory.append(clean)
    mandatory = distinct(line for line in mandatory if not DENIAL.search(line))
    return distinct(required), distinct(optional), details["responsibilities"], mandatory


def skill_options(value, *, explicit=False):
    alternatives = []
    for part in ALTERNATIVE.split(value):
        terms = set()
        literal = EXPLICIT_SKILLS.sub("", part)
        for text in skill_segments([literal]):
            if SCOPE_START.match(text):
                continue
            for match in SKILL_PATTERN.finditer(text):
                term = match[0]
                if affirmed_terms(text, (term,)):
                    groups = SKILL_ALIASES.get(term, [(term,)])
                    terms.update(group[0] for group in groups)
        if explicit:
            for item in SKILL_LIST_SPLIT.split(literal):
                phrase = normalize_skill(item)
                if (
                    EXPLICIT_SKILL_NAME.fullmatch(phrase)
                    and not SKILL_PATTERN.search(phrase)
                    and not SKILL_PLACEHOLDER.fullmatch(phrase)
                    and not DENIAL.search(item)
                    and not LANGUAGES.search(item)
                    and not EXPERIENCE_CONTEXT.search(item)
                ):
                    terms.add(phrase)
        alternatives.append(frozenset(terms))
    return tuple(dict.fromkeys(option for option in alternatives if option))


def required_skills(lines):
    requirements = {}
    for line in lines:
        if requirements_options := skill_options(line, explicit=bool(EXPLICIT_SKILLS.match(line))):
            groups = (
                (requirements_options,)
                if len(requirements_options) > 1
                else tuple((frozenset([term]),) for term in sorted(requirements_options[0]))
            )
            for group in groups:
                requirements.setdefault(frozenset(group), line)
    return requirements


def skills_block(required, optional, duties, mandatory, cv):
    primary = required_skills(required)
    preferred = required_skills(optional)
    groups = primary or preferred or required_skills(duties)
    if not groups:
        return block("skills", None, [], [], "Не удалось выделить навыки для сравнения.")
    vacancy = list(groups.values())
    if primary:
        vacancy.extend(f"Желательно · {value}" for value in distinct(preferred.values()))
    mandatory_groups = required_skills(mandatory)
    if not cv.evidence:
        return block(
            "skills",
            None,
            [],
            vacancy,
            "Нет подтверждённых фактов CV для сравнения.",
            "unconfirmed" if mandatory_groups else None,
        )
    terms = set().union(*(option for group in groups for option in group))
    witnessed = {term: cv.skills[term] for term in sorted(terms) if term in cv.skills}
    for term in sorted(terms - SKILL_TERMS):
        for quote in cv.skill_quotes:
            if affirmed_terms(normalize_skill(quote), (term,)):
                witnessed[term] = quote
                break
    options = [
        max(
            group,
            key=lambda option: (
                Fraction(len(option & witnessed.keys()), len(option)),
                sorted(option),
            ),
        )
        for group in groups
    ]
    matched = sum(
        (Fraction(len(option & witnessed.keys()), len(option)) for option in options), Fraction()
    )
    score = points(10 * matched / len(groups))
    complete = sum(option <= witnessed.keys() for option in options)
    basis = "обязательных" if primary else ("желательных" if preferred else "из задач")
    explanation = f"Полностью подтверждено {complete} из {len(groups)} групп навыков ({basis})."
    if matched != complete:
        explanation += f" С учётом частичных совпадений зачтено {float(matched):.2f} групп."
    required_status = combine_required(
        "met" if any(option <= witnessed.keys() for option in group) else "unconfirmed"
        for group in mandatory_groups
    )
    return block("skills", score, list(witnessed.values()), vacancy, explanation, required_status)


def numeric_experience(line):
    if DENIAL.search(line) or not EXPERIENCE_CONTEXT.search(line):
        return None
    if match := EXPERIENCE_NUMBER.search(line):
        quantity = Fraction(Decimal(match["years"].replace(",", ".")))
        return quantity if quantity > 0 else None
    return None


def experience_scope(value):
    terms = set().union(*skill_options(value))
    text = normalize_skill(value)
    roles = {ROLE_ALIASES[match[0]] for match in ROLE_TERMS.finditer(text)}
    combined = terms | roles
    if not combined and (match := EXPERIENCE_SCOPE.search(value)):
        combined.add(normalize_skill(match["scope"]))
    return combined


def month_position(value, *, start=False):
    parts = [int(part) for part in DATE_PARTS.findall(value)]
    year = max(parts)
    name = NAMED_MONTH.match(value)
    if name:
        month = next(
            number
            for number, full in enumerate(MONTH_NAMES, 1)
            if full.startswith(name[0].strip(".").casefold())
        )
    else:
        month = min(parts) if len(parts) == 2 else (12 if start else 1)
    return year * 12 + month - 1


def month_count(periods):
    merged_end = 0
    months = 0
    for start, end in sorted(periods):
        months += max(0, end - max(merged_end, start))
        merged_end = max(merged_end, end)
    return months


def role_for_period(evidence, index, match):
    entry = evidence[index]
    before = entry.text[: match.start()].strip(" ·,|–—-:")
    after = entry.text[match.end() :].strip(" ·,|–—-:.")
    if before or after:
        return Evidence(before or after, entry.kind, entry.section)
    if index and evidence[index - 1].section == entry.section:
        return evidence[index - 1]
    return entry


def experience_periods(evidence, target, scope, today):
    periods, quotes = [], []
    present = today.year * 12 + today.month - 1
    for index, line in enumerate(evidence):
        if (
            line.section
            and not EXPERIENCE_SECTION.fullmatch(line.section)
            or not line.section
            and line.kind not in {"entry", "role"}
        ):
            continue
        match = EMPLOYMENT_PERIOD.search(line.text)
        if not match:
            continue
        role_line = role_for_period(evidence, index, match)
        if scope:
            if not scope <= experience_scope(f"{line.text} {role_line.text}"):
                continue
        else:
            role = role_quote(role_line, target)
            if not role or compare_roles(role[0], target, role[1], None)[0] == 1:
                continue
        start = month_position(match["start"], start=True)
        end_text = match["end"]
        end = min(month_position(end_text), present) if DATE_PARTS.search(end_text) else present
        if start < end:
            periods.append((start, end))
            quotes.append(line.text)
            if index and role_line is evidence[index - 1]:
                quotes.append(role_line.text)
    return Fraction(month_count(periods), 12), quotes


def experience_requirements(lines):
    requirements = {}
    for line in lines:
        if amount := numeric_experience(line):
            scope = frozenset(experience_scope(line))
            current = requirements.get(scope)
            if current is None or amount > current[0]:
                requirements[scope] = (amount, line)
    return requirements


def experience_block(required, optional, mandatory, evidence, title, today):
    mandatory_requirements = experience_requirements(mandatory)
    requirements = {
        **experience_requirements(required),
        **mandatory_requirements,
    } or experience_requirements(optional)
    vacancy = [line for _, line in requirements.values()]
    if not requirements:
        return block("experience", None, [], [], "В вакансии не указан измеримый минимальный стаж.")
    target, _ = role_parts(title)
    scores, cv, statuses = [], [], []
    for scope, (needed, _) in requirements.items():
        claims = [
            (years, item.text)
            for item in evidence
            if (years := numeric_experience(item.text))
            and (not scope or scope <= experience_scope(item.text))
            and not (
                not scope
                and EXPERIENCE_SCOPE.search(item.text)
                and not (target in experience_scope(item.text) or role_quote(item, target))
            )
        ]
        dated, date_quotes = experience_periods(evidence, target, scope, today)
        claimed, quote = max(claims, default=(Fraction(), ""))
        amount = max(claimed, dated)
        if scope in mandatory_requirements:
            statuses.append("unconfirmed" if not amount else "below" if amount < needed else "met")
        if not amount:
            continue
        cv.extend([quote] if claimed >= dated else date_quotes)
        scores.append(points(10 * amount / needed))
    if not scores:
        return block(
            "experience",
            None,
            [],
            vacancy,
            "В подтверждённом CV нет числового стажа или дат, сопоставимых с требованиями.",
            combine_required(statuses),
        )
    explanation = "Баллы пропорциональны подтверждённому стажу до требуемого минимума."
    if len(scores) < len(requirements):
        explanation += " Для части требований данных о стаже недостаточно."
    return block(
        "experience",
        points(Fraction(sum(scores), len(scores))),
        cv,
        vacancy,
        explanation,
        combine_required(statuses),
    )


def language_levels(value):
    levels = {name: index for index, name in enumerate(LEVEL_NAMES, 1)}
    found = {}
    for part in LANGUAGE_GROUP_SPLIT.split(value):
        names = list(LANGUAGES.finditer(part))
        boundaries = [0, *(name.start() for name in names[1:]), len(part)]
        for index, name in enumerate(names):
            level = LEVELS.search(part[boundaries[index] : boundaries[index + 1]])
            found[name.lastgroup] = levels[level.lastgroup] if level else None
    return found


def candidate_languages(evidence):
    found = {}
    for item in evidence:
        if DENIAL.search(item.text) or LANGUAGE_CONTEXT.search(item.text):
            continue
        names = language_levels(item.text)
        for code, level in names.items():
            if (
                level is None
                and not LANGUAGE_SECTION.match(item.section)
                and not LANGUAGES.fullmatch(item.text.strip(".: "))
                and not INLINE_LANGUAGE_LIST.match(item.text)
            ):
                continue
            if code not in found or (level or 0) > (found[code][0] or 0):
                found[code] = (level, item.text)
    return found


def language_requirements(lines):
    groups = {}
    for line in lines:
        if DENIAL.search(line) or LANGUAGE_CONTEXT.search(line):
            continue
        if not (
            LEVELS.search(line)
            or REQUIRED_WORDS.search(line)
            or OPTIONAL_WORDS.search(line)
            or LANGUAGE_CONTEXT_WORD.search(line)
            or team_language_declarations(line.casefold())
            or all(LANGUAGES.fullmatch(part.strip(".: ")) for part in ALTERNATIVE.split(line))
        ):
            continue
        options = [
            tuple(sorted(levels.items()))
            for part in ALTERNATIVE.split(line)
            if (levels := language_levels(part))
        ]
        if options:
            groups.setdefault(frozenset(options), line)
    return groups


def language_score(option, found):
    scores, quotes = [], []
    for code, needed in option:
        if code not in found:
            scores.append(1)
            continue
        actual, quote = found[code]
        if needed is not None and actual is None:
            return None
        scores.append(10 if needed is None else points(10 - 2 * (needed - actual)))
        quotes.append(quote)
    return points(Fraction(sum(scores), len(scores))), quotes


def language_requirement_status(group, found) -> RequiredStatus:
    options = []
    for option in group:
        statuses = []
        for code, needed in option:
            actual, _ = found.get(code, (None, ""))
            if code not in found or (needed is not None and actual is None):
                statuses.append("unconfirmed")
            elif needed is not None and actual < needed:
                statuses.append("below")
            else:
                statuses.append("met")
        options.append(combine_required(statuses))
    return next(status for status in ("met", "unconfirmed", "below") if status in options)


def languages_block(description, required, optional, mandatory, found):
    declarations = [
        line
        for line in description[:20000].splitlines()
        if team_language_declarations(line.casefold())
        or LANGUAGES.search(line)
        and LEVELS.search(line)
        and not OPTIONAL_WORDS.search(line)
        and line.strip(" \t•*#–—-") not in optional
    ]
    mandatory_groups = language_requirements(mandatory) or language_requirements(
        line for line in declarations if LEVELS.search(line)
    )
    groups = (
        mandatory_groups
        or language_requirements(required)
        or language_requirements(declarations)
        or language_requirements(optional)
    )
    required_status = combine_required(
        language_requirement_status(group, found) for group in mandatory_groups
    )
    cv_quotes = [quote for _, quote in found.values()]
    if not groups:
        return block(
            "languages",
            None,
            cv_quotes,
            [],
            "В вакансии нет явного требования или указания рабочего языка.",
        )
    scores, cv = [], []
    if found:
        for group in groups:
            available = [
                result for option in group if (result := language_score(option, found)) is not None
            ]
            if available:
                score, quotes = max(available)
                scores.append(score)
                cv.extend(quotes)
    vacancy = list(groups.values())
    if not scores:
        return block(
            "languages",
            None,
            cv_quotes,
            vacancy,
            "В CV нет подтверждения языка или указанного в вакансии уровня.",
            required_status,
        )
    explanation = (
        "Требование выполнено — 10, за каждую недостающую ступень CEFR −2. Язык не указан в CV — 1."
    )
    if len(scores) < len(groups):
        explanation += " Для части требований уровень в CV не указан."
    return block(
        "languages",
        points(Fraction(sum(scores), len(scores))),
        [*cv, *cv_quotes],
        vacancy,
        explanation,
        required_status,
    )


def prepare_cv_match(facts: Sequence[Mapping]) -> PreparedCv:
    evidence = candidate_evidence(facts)
    skill_quotes = [
        clause.strip()
        for line in evidence
        for clause in CANDIDATE_SKILL_BOUNDARY.split(line.text)
        if clause.strip()
        and not DENIAL.search(clause)
        and not CANDIDATE_SKILL_NON_EVIDENCE.search(clause)
    ]
    skills = {}
    for quote in skill_quotes:
        for term in set().union(*skill_options(quote)):
            skills.setdefault(term, quote)
    return PreparedCv(evidence, skills, skill_quotes, candidate_languages(evidence))


def unchecked_requirements(mandatory):
    return [
        line
        for line in mandatory
        if UNSUPPORTED_REQUIREMENT.search(line)
        or not (
            numeric_experience(line) or required_skills([line]) or language_requirements([line])
        )
    ]


def assess_cv_match(
    title: str,
    description: str,
    cv: PreparedCv,
    *,
    day: date | None = None,
) -> MatchAssessment:
    description = REQUIREMENT_CLAUSE_BREAK.sub("\n", description)
    required, optional, duties, mandatory = vacancy_lines(description)
    unchecked = unchecked_requirements(mandatory)
    required, optional, mandatory = (
        [line for line in items if not UNSUPPORTED_REQUIREMENT.search(line)]
        for items in (required, optional, mandatory)
    )
    blocks = [
        role_block(title, cv.evidence),
        experience_block(required, optional, mandatory, cv.evidence, title, day or utcnow().date()),
        skills_block(required, optional, duties, mandatory, cv),
        languages_block(description, required, optional, mandatory, cv.languages),
    ]
    scores = [item["score"] for item in blocks if item["score"] is not None]
    return {
        "score": points(Fraction(sum(scores), len(scores)))
        if any(item["score"] is not None for item in blocks[1:])
        else None,
        "blocks": blocks,
        "unchecked_requirements": unchecked,
    }
