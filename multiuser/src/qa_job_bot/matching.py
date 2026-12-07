from __future__ import annotations

import re
from dataclasses import replace
from functools import lru_cache

from qa_job_bot.config import EUROPE_CIS_LOCATION_TERMS, SearchProfile
from qa_job_bot.job_details import extract_details
from qa_job_bot.job_language import matches_working_languages, working_language_status
from qa_job_bot.models import Job, MatchResult
from qa_job_bot.qa_skills import (
    DISCOVERY_SKILLS,
    SCOPE_START,
    SEARCH_SKILL_GROUPS,
    normalize_skill,
    skill_alias_index,
    skill_segments,
)

LEGACY_WEAK_MATCH_REASON = "слабое совпадение по критериям"

REMOTE_WORDS = (
    "remote",
    "distributed",
    "work from home",
    "worldwide",
    "anywhere",
    "telecommute",
)

RESTRICTED_LOCATION_WORDS = (
    "united states",
    "usa",
    "u.s.",
    "latin america",
    "latam",
    "apac",
    "australia",
    "india",
)

OTHER_RESTRICTED_REGIONS = (
    "africa",
    "asia",
    "brazil",
    "canada",
    "china",
    "hong kong",
    "indonesia",
    "israel",
    "japan",
    "malaysia",
    "mena",
    "mexico",
    "middle east",
    "new zealand",
    "north america",
    "philippines",
    "saudi arabia",
    "singapore",
    "south africa",
    "south america",
    "south korea",
    "taiwan",
    "thailand",
    "uae",
    "united arab emirates",
    "vietnam",
)

SERBIA_WORDS = ("serbia", "belgrade", "сербия", "белград")

GEO_CONTEXT_MARKERS = (
    "applicant",
    "based in",
    "candidate",
    "eligible",
    "geograph",
    "hire",
    "hiring",
    "located",
    "location",
    "open to",
    "remote across",
    "remote from",
    "remote in",
    "remote within",
    "reside",
    "timezone",
    "work from",
    "working from",
    "географ",
    "кандидат",
    "локац",
    "нанима",
    "находиться",
    "открыта для",
    "проживать",
    "рассматриваем",
    "удаленно из",
    "удалённо из",
)

HARD_GEO_RESTRICTION_PATTERNS = tuple(
    re.compile(pattern)
    for pattern in (
        r"\b(?:must|need to|have to|required to)\b[^.;!?\n]{0,100}"
        r"\b(?:be based|be located|reside|live|work authori[sz]ation)\b[^.;!?\n]{0,100}",
        r"\b(?:based|located|residing|living)\b[^.;!?\n]{0,100}\bonly\b",
        r"\bonly\b[^.;!?\n]{0,80}"
        r"\b(?:applicants?|candidates?|employees?|people|residents?)\b[^.;!?\n]{0,100}",
        r"\b(?:applicants?|candidates?|employees?|people|residents?)\b[^.;!?\n]{0,100}"
        r"\bonly\b",
        r"\b(?:we|the company|the employer)\b[^.;!?\n]{0,40}"
        r"\bonly\b[^.;!?\n]{0,30}\b(?:hire|employ)\b[^.;!?\n]{0,100}",
        r"\b(?:open|available|eligible|restricted|limited)\b[^.;!?\n]{0,40}"
        r"\bonly\b[^.;!?\n]{0,100}",
        r"\b(?:eligible|hiring|remote|work|candidate)\s+"
        r"(?:countries|locations|regions|geograph(?:y|ies))\s*[:\-][^.;!?\n]{1,160}",
        r"\b(?:нужно|необходимо|требуется|должен|должна|должны)\b"
        r"[^.;!?\n]{0,100}\b(?:находиться|проживать|жить)\b[^.;!?\n]{0,100}",
        r"\b(?:только|исключительно)\b[^.;!?\n]{0,80}"
        r"\b(?:кандидат|соискател|резидент)\w*\b[^.;!?\n]{0,100}",
        r"\b(?:кандидат|соискател|резидент)\w*\b[^.;!?\n]{0,100}"
        r"\b(?:только|исключительно)\b",
    )
)

TARGET_EXCLUSION_PATTERNS = tuple(
    re.compile(pattern)
    for pattern in (
        r"\b(?:except|excluding)\b[^.;!?\n]{0,80}\b(?:serbia|belgrade)\b",
        r"\b(?:not available|not open|not eligible|cannot hire|can't hire|unable to hire)\b"
        r"[^.;!?\n]{0,80}\b(?:serbia|belgrade)\b",
        r"\b(?:serbia|belgrade)\b[^.;!?\n]{0,60}"
        r"\b(?:excluded|not available|not eligible|not supported)\b",
        r"\b(?:кроме|исключая)\b[^.;!?\n]{0,80}\b(?:сербия|белград)\b",
        r"\b(?:сербия|белград)\b[^.;!?\n]{0,60}"
        r"\b(?:не подходит|недоступна|исключена)\b",
    )
)

JUNIOR_LEVEL_PATTERN = re.compile(
    r"(?<!\w)(?:junior|jr\.?|entry[ -]level|graduate|trainee|intern(?:ship)?)(?!\w)|"
    r"младш\w*|начинающ\w*|стаж[ёе]р\w*",
    re.IGNORECASE,
)
NEGATIVE_BEFORE = re.compile(
    r"\b(?:no|without|(?:do(?:es)?\s+)?not(?!\s+only\b)(?:\s+\w+){0,2}|без)\s*$", re.I
)
NEGATIVE_AFTER = re.compile(
    r"^\s+(?:(?:experience|knowledge|skills?)\s+)?(?:(?:is|are)\s+)?"
    r"(?:not\s+(?:required|used|needed)|не\s+(?:нуж\w*|требу\w*|потрібн\w*))\b",
    re.I,
)
SOFTWARE_QA_TERMS = (
    "software testing",
    "software quality",
    "manual testing",
    "test automation",
    "api testing",
    "web testing",
    "mobile testing",
    "functional testing",
    "exploratory testing",
    "regression testing",
    "qa",
    "test plans",
    "тестирование",
    "тестирования",
)
QA_ALIAS = re.compile(
    r"\b(?:(?:software quality|quality assurance|quality) (?:analyst|specialist)|"
    r"test analyst|software tester|game tester|manual tester|automation tester|"
    r"test automation developer|beta tester|testops)\b"
)
QA_WORK = (
    *SOFTWARE_QA_TERMS,
    "automated tests",
    "regression tests",
    "test cases",
    "test automation framework",
    "тест кейсы",
    "тест кейсов",
    "тестовые сценарии",
    "тестирование по",
    "тестирование приложений",
)
MANUAL_QA_TERMS = (
    "manual qa",
    "qa manual",
    "manual tester",
    "manual test engineer",
    "manual testing",
    "exploratory testing",
    "ручное тестирование",
    "ручной тестировщик",
)
AUTOMATION_QA_TERMS = (
    "qa automation",
    "automation qa",
    "automation tester",
    "automation test engineer",
    "test automation engineer",
    "software development engineer in test",
    "sdet",
    "test automation",
    "automated testing",
    "автоматизация тестирования",
    "инженер по автоматизации тестирования",
)
INDUSTRIAL_QUALITY = re.compile(r"\b(?:factory audits|iso\s*9001|manufacturing quality)\b", re.I)
DEVELOPMENT_DUTIES = re.compile(
    r"\b(?:develop|implement)\s+[^.;\n]{0,50}\b"
    r"(?:web applications|frontend features|backend APIs)\b",
    re.I,
)
FRONTEND_ONLY = re.compile(r"\b(?:front[ -]?end|ui)(?:\s+(?:work|development))?\s+only\b", re.I)
GENERAL_ENGINEERING_TITLE = re.compile(
    r"\b(?:software|full[ -]?stack)\s+(?:engineer|developer)\b", re.I
)
BACKEND_TERMS = (
    "backend apis",
    "back-end apis",
    "backend services",
    "back-end services",
    "backend development",
)
DESIGN_ROLE_TERMS = (
    "product designer",
    "designer product",
    "ux designer",
    "ui designer",
    "ui ux designer",
    "ux ui designer",
    "interaction designer",
    "user experience designer",
    "user interface designer",
    "design systems designer",
    "design system designer",
    "product design lead",
    "digital product designer",
    "product experience designer",
    "ux design specialist",
    "ui design specialist",
    "продуктовый дизайнер",
    "дизайнер продукта",
    "ux дизайнер",
    "ui дизайнер",
    "дизайнер интерфейсов",
    "дизайнер взаимодействия",
)
DESIGN_TITLE = re.compile(
    r"\b(?:designer|design (?:specialist|generalist)|дизайнер|специалист по дизайну)\b"
)
OTHER_DESIGN_TITLE = re.compile(
    r"\b(?:graphic|brand|marketing|motion|industrial|interior|fashion|"
    r"графический|маркетинговый|промышленный|интерьера|одежды|бренда)\b"
)
OWNED_DUTY = re.compile(
    r"^(?:(?:in this role[,]? )?you(?: will|'ll)\s+)?"
    r"(?:own|design(?!\s+(?:systems?|tokens?)\s+(?:experience|knowledge|skills?)\b)|"
    r"create|build|maintain|shape|define|map|prototype|develop|"
    r"run|conduct|lead|craft|produce|improve|iterate|redesign|analyze|automate|"
    r"engineer|implement|manage|perform|test|write)\b|"
    r"^(?:вы будете|вам предстоит|созда\w+|проектир\w+|разрабатыва\w+|"
    r"провод\w+|поддержива\w+)\b"
)
DESIGN_SKILLS = (
    (
        "design systems",
        "design system",
        "component library",
        "component libraries",
        "design tokens",
        "дизайн система",
        "дизайн системы",
    ),
    (
        "interaction design",
        "user flows",
        "user flow",
        "user journeys",
        "user journey",
        "пользовательские сценарии",
    ),
    (
        "prototyping",
        "prototype",
        "prototypes",
        "wireframes",
        "wireframing",
        "прототипирование",
        "прототипы",
    ),
    (
        "ui design",
        "user interface design",
        "interface design",
        "user interfaces",
        "дизайн интерфейсов",
        "интерфейсы",
    ),
    ("usability testing", "usability tests", "usability studies", "юзабилити тестирование"),
    ("user research", "ux research", "исследования пользователей", "пользовательские исследования"),
)
SKILL_GROUPS = (
    DESIGN_SKILLS[0],
    DESIGN_SKILLS[1],
    ("prototyping", "prototype", "prototypes", "прототипирование", "прототипы"),
    ("wireframing", "wireframe", "wireframes", "вайрфреймы"),
    *DESIGN_SKILLS[4:],
    ("golang", "go programming language"),
    ("test automation", "automated testing", "automation testing", "автоматизация тестирования"),
    ("manual testing", "ручное тестирование"),
    ("api testing", "testing apis", "тестирование api"),
    ("accessibility", "wcag", "доступность интерфейсов"),
    ("responsive design", "responsive interfaces", "responsive web interfaces"),
    ("postgresql", "postgres"),
)
SKILL_ALIASES = skill_alias_index((*SKILL_GROUPS, *SEARCH_SKILL_GROUPS))
ROLE_INTRO = re.compile(
    r"^(?:(?:we(?: are|['’]re) (?:hiring|looking for)|join us as|you(?: will|['’]ll) join as|"
    r"as|this role is for) (?:an? |our )?|(?:ищем|нанимаем) )"
)
ROLE_TITLE = re.compile(
    r"\b(?:analyst|consultant|designer|developer|engineer|lead|manager|researcher|"
    r"specialist|tester|аналитик|дизайнер|инженер|менеджер|разработчик|специалист)\b"
)
GENERIC_ROLE_TITLE = re.compile(
    rf"(?:(?:senior|staff|junior|middle|lead|principal|software|full stack|"
    rf"старший|ведущий|главный) )*(?P<role>{ROLE_TITLE.pattern})(?: (?:i|ii|iii|iv))?"
)

STRUCTURED_JUNIOR_LEVEL_PATTERN = re.compile(
    r"(?:seniority|career level|experience level|job level|уровень|грейд)"
    r"\s*[:\-–—]\s*[^.;!?\n]{0,40}"
    r"(?:junior|jr\.?|entry[ -]level|младш\w*|начинающ\w*)",
    re.IGNORECASE,
)

US_STATE_LOCATION_WORDS = (
    "alabama",
    "alaska",
    "arizona",
    "arkansas",
    "california",
    "colorado",
    "connecticut",
    "delaware",
    "district of columbia",
    "florida",
    "hawaii",
    "idaho",
    "illinois",
    "indiana",
    "iowa",
    "kansas",
    "kentucky",
    "louisiana",
    "maine",
    "maryland",
    "massachusetts",
    "michigan",
    "minnesota",
    "mississippi",
    "missouri",
    "montana",
    "nebraska",
    "nevada",
    "new hampshire",
    "new jersey",
    "new mexico",
    "new york",
    "north carolina",
    "north dakota",
    "ohio",
    "oklahoma",
    "oregon",
    "pennsylvania",
    "rhode island",
    "south carolina",
    "south dakota",
    "tennessee",
    "texas",
    "utah",
    "vermont",
    "virginia",
    "washington",
    "west virginia",
    "wisconsin",
    "wyoming",
)


def _contains(text: str, terms: tuple[str, ...]) -> list[str]:
    return [term for term in terms if term in text]


def _contains_whole_term(text: str, terms: tuple[str, ...], *, boundary: str = r"\w") -> list[str]:
    return [
        term
        for term in terms
        if term in text and re.search(rf"(?<![{boundary}]){re.escape(term)}(?![{boundary}])", text)
    ]


def affirmed_terms(text: str, terms: tuple[str, ...], *, boundary: str = r"\w") -> list[str]:
    matches = []
    for term in terms:
        if term not in text:
            continue
        for match in re.finditer(rf"(?<![{boundary}]){re.escape(term)}(?![{boundary}])", text):
            before = text[max(0, match.start() - 64) : match.start()]
            after = text[match.end() : match.end() + 40]
            if not (NEGATIVE_BEFORE.search(before) or NEGATIVE_AFTER.search(after)):
                matches.append(term)
                break
    return matches


def role_text(value):
    return " ".join(re.sub(r"[,/_–—-]+", " ", value.casefold()).split())


def wants_product_design(profile):
    design_terms = (*DESIGN_ROLE_TERMS, "product design", "ux ui design")
    return any(
        _contains_whole_term(role_text(term), design_terms) for term in profile.role_keywords
    )


def neutral_design_title(title):
    return bool(DESIGN_TITLE.search(title) and not OTHER_DESIGN_TITLE.search(title))


def related_design_role(job, profile):
    if not wants_product_design(profile):
        return []
    title = role_text(job.title)
    if not (neutral_design_title(title) or _contains_whole_term(title, ("product design lead",))):
        return []
    if aliases := _contains_whole_term(title, DESIGN_ROLE_TERMS):
        return aliases[:1]
    if category := _contains_whole_term(role_text(" ".join(job.tags)), DESIGN_ROLE_TERMS):
        return category[:1]
    owned_duties = [
        role_text(line) for line in role_description_lines(job) if OWNED_DUTY.match(line)
    ]
    evidence = [
        [term for term in terms if any(affirmed_terms(line, (term,)) for line in owned_duties)]
        for terms in DESIGN_SKILLS
    ]
    signals = [group[0] for group in evidence if group]
    return signals[:2] if len(signals) >= 2 else (evidence[0] or evidence[1])


@lru_cache(maxsize=128)
def skill_groups(terms: tuple[str, ...]) -> tuple[tuple[str, ...], ...]:
    return tuple(
        dict.fromkeys(
            group
            for term in terms
            if (normalized := normalize_skill(term))
            for group in SKILL_ALIASES.get(normalized, ((normalized,),))
        )
    )


def skill_queries(terms):
    return tuple(group[0] for group in skill_groups(tuple(terms)) if group[0] in DISCOVERY_SKILLS)


SKILL_BOUNDARY = r"\w+#."


def first_skill_evidence(lines, terms):
    return next(
        (
            found[0]
            for line in lines
            if (found := affirmed_terms(line, terms, boundary=SKILL_BOUNDARY))
        ),
        None,
    )


def related_skills(lines, terms, tags=()):
    matches = {}
    searchable = "\n".join(lines)
    tag_text = "\n".join(tags)
    affirmative_lines = tuple(line for line in lines if not SCOPE_START.match(line))
    for equivalents in skill_groups(tuple(terms)):
        if any(value in searchable for value in equivalents):
            if evidence := first_skill_evidence(affirmative_lines, equivalents):
                matches[evidence] = None
                continue
            if tags and _contains_whole_term(searchable, equivalents, boundary=SKILL_BOUNDARY):
                continue
        if any(value in tag_text for value in equivalents) and (
            evidence := first_skill_evidence(tags, equivalents)
        ):
            matches[evidence] = None
    return list(matches)


def skill_evidence(job, terms):
    if not terms:
        return []
    lines = skill_segments((job.title, *_geo_segments(job.description)))
    return related_skills(lines, terms, skill_segments(job.tags))


def role_description_lines(job, *, prefer_duties=True):
    details = extract_details(job.description)
    qualification_lines = details["requirements"] + details.get("preferred_requirements", [])
    qualifications = set(_geo_segments("\n".join(qualification_lines)))
    duties = "\n".join(details["responsibilities"]) if prefer_duties else ""
    lines = (line.lstrip("-*# ") for line in _geo_segments(duties or job.description))
    return [line for line in lines if line not in qualifications]


def described_role(job, profile):
    title = role_text(job.title)
    if not ROLE_TITLE.search(title):
        return []
    for line in role_description_lines(job, prefer_duties=False):
        intro = ROLE_INTRO.match(line)
        if not intro:
            continue
        introduction = role_text(line[intro.end() :])
        for term in profile.role_keywords:
            target = role_text(term)
            if re.match(
                rf"^(?:(?:senior|staff|junior|middle|lead|principal) )?{re.escape(target)}(?!\w)",
                introduction,
            ):
                return [term]
    return []


def discovery_aliases(profile):
    roles = role_text(" ".join(profile.role_keywords))
    aliases = []
    if wants_product_design(profile):
        aliases.extend(("designer", "interaction design"))
    if wants_software_qa(profile):
        aliases.extend(("qa", "tester", "software testing", "quality assurance", "тестировщик"))
    if re.search(r"\b(?:back ?end|бэкенд)\b", roles):
        aliases.extend(("backend", "backend services"))
    return aliases


def wants_software_qa(profile):
    return profile.qa_title_fallback or bool(
        _contains_whole_term(
            role_text(" ".join(profile.role_keywords)),
            (
                *MANUAL_QA_TERMS,
                *AUTOMATION_QA_TERMS,
                "qa",
                "tester",
                "test engineer",
                "test analyst",
                "quality assurance",
                "тестировщик",
            ),
        )
    )


def _geo_segments(text: str) -> list[str]:
    return [
        normalized
        for value in re.split(r"[\n\r•]+|(?<=[.!?;])\s+", text.casefold())
        if (normalized := re.sub(r"\s+", " ", value).strip())
    ]


def _has_allowed_scope(text: str, profile: SearchProfile) -> bool:
    return bool(_contains_whole_term(text, profile.allowed_locations))


def _has_allowed_description_scope(text: str, profile: SearchProfile) -> bool:
    for segment in _geo_segments(text):
        if _has_allowed_scope(segment, profile) and _contains(segment, GEO_CONTEXT_MARKERS):
            return True
    return False


def _restriction_contexts(text: str) -> list[str]:
    contexts = [
        match.group(0)
        for pattern in HARD_GEO_RESTRICTION_PATTERNS
        for match in pattern.finditer(text)
    ]
    geo_entities = (
        *EUROPE_CIS_LOCATION_TERMS,
        *RESTRICTED_LOCATION_WORDS,
        *OTHER_RESTRICTED_REGIONS,
        *US_STATE_LOCATION_WORDS,
        "сербия",
        "белград",
        "россия",
        "рф",
    )
    for segment in _geo_segments(text):
        has_only = bool(re.search(r"(?<!\w)(?:only|только|исключительно)(?!\w)", segment))
        if has_only and _contains_whole_term(segment, geo_entities):
            contexts.append(segment)
    return contexts


def _has_target_exclusion(text: str) -> bool:
    return any(pattern.search(text) for pattern in TARGET_EXCLUSION_PATTERNS)


def _has_unacceptable_restriction(text: str, profile: SearchProfile) -> bool:
    if _has_target_exclusion(text):
        return True

    for context in _restriction_contexts(text):
        if not _has_allowed_scope(context, profile):
            return True

    for segment in _geo_segments(text):
        if _contains(segment, profile.blocked_locations) and not _has_allowed_scope(
            segment, profile
        ):
            employer_location = re.search(
                r"\b(?:us|usa)[- ]based\s+(?:team|office|company|headquarters)\b", segment
            )
            candidate_restriction = re.search(
                r"\b(?:applicants?|candidates?|must|need to|required|eligible|reside|"
                r"hiring only|hire only)\b",
                segment,
            )
            if employer_location and not candidate_restriction:
                continue
            return True
    return False


def _looks_like_qa_title(title: str, role_keywords: tuple[str, ...]) -> list[str]:
    matches = _contains(title, role_keywords)
    if matches:
        return matches
    if re.search(r"\b(qa|sdet)\b", title):
        return ["qa/sdet"]
    if "quality" in title and any(word in title for word in ("engineer", "engineering")):
        return ["quality engineering"]
    if re.search(
        r"\b(test (automation )?engineer|automation test engineer|test architect)\b", title
    ):
        return ["test engineering"]
    if re.search(
        r"тестировщик|инженер по тестированию|специалист по тестированию|"
        r"руководитель.{0,40}тестирован",
        title,
    ):
        return ["тестирование"]
    return []


def universal_role_matches(job, title, profile):
    description = job.description.casefold()
    normalized_title = role_text(title)
    matches = [
        term
        for term in profile.role_keywords
        if _contains_whole_term(title, (term,))
        or _contains_whole_term(normalized_title, (role_text(term),))
    ]
    qa_role = _looks_like_qa_title(title, ())
    qa_alias = QA_ALIAS.search(title)
    if profile.qa_title_fallback:
        matches = matches or qa_role
    if matches and qa_role or qa_alias:
        software_evidence = affirmed_terms(description, SOFTWARE_QA_TERMS)
        if not software_evidence and (
            INDUSTRIAL_QUALITY.search(description) or DEVELOPMENT_DUTIES.search(description)
        ):
            return []
        if profile.qa_title_fallback and qa_alias and software_evidence:
            return matches or [qa_alias.group()]
    wants_backend = any(re.search(r"\bback[ -]?end\b", term) for term in profile.role_keywords)
    if (
        wants_backend
        and FRONTEND_ONLY.search(description)
        and not affirmed_terms(description, BACKEND_TERMS)
    ):
        return [match for match in matches if not re.search(r"\bback[ -]?end\b", match)]
    if not matches and wants_backend and GENERAL_ENGINEERING_TITLE.search(title):
        return affirmed_terms(description, BACKEND_TERMS)[:1]
    return matches


def adjacent_role_matches(job, profile):
    title = role_text(job.title)
    if evidence := related_design_role(job, profile):
        return evidence
    if wants_software_qa(profile) and (evidence := adjacent_qa_role(job, title, profile)):
        return evidence
    if evidence := described_role(job, profile):
        return evidence
    return role_duty_matches(job, title, profile)


def adjacent_qa_role(job, title, profile):
    text = job.description.casefold()
    if INDUSTRIAL_QUALITY.search(text) or DEVELOPMENT_DUTIES.search(text):
        return []
    qa_title = _looks_like_qa_title(title, ())
    if qa_title or QA_ALIAS.search(title):
        roles = role_text(" ".join(profile.role_keywords))
        for group in (MANUAL_QA_TERMS, AUTOMATION_QA_TERMS):
            if _contains_whole_term(roles, group) and (
                evidence := affirmed_terms(title, group) or affirmed_terms(role_text(text), group)
            ):
                return evidence[:1]
        if evidence := affirmed_terms(role_text(text), QA_WORK):
            return evidence[:1]
        if qa_title and qa_title != ["quality engineering"]:
            return qa_title[:1]
    if GENERIC_ROLE_TITLE.fullmatch(title):
        if evidence := affirmed_terms(role_text(" ".join(job.tags)), ("qa", "software testing")):
            return evidence[:1]
        for line in role_description_lines(job):
            if OWNED_DUTY.match(line) and (evidence := affirmed_terms(role_text(line), QA_WORK)):
                return evidence[:1]
    return []


def role_duty_matches(job, title, profile):
    if not profile.focus_qa_keywords or not (generic := GENERIC_ROLE_TITLE.fullmatch(title)):
        return []
    heading = generic["role"]
    if not any(_contains_whole_term(role_text(term), (heading,)) for term in profile.role_keywords):
        return []
    duties = (line for line in role_description_lines(job) if OWNED_DUTY.match(line))
    return related_skills(skill_segments(duties), profile.focus_qa_keywords)[:2]


def _has_junior_level(job: Job) -> bool:
    if JUNIOR_LEVEL_PATTERN.search(job.title):
        return True
    if any(JUNIOR_LEVEL_PATTERN.fullmatch(tag.strip()) for tag in job.tags):
        return True
    return bool(STRUCTURED_JUNIOR_LEVEL_PATTERN.search(job.description))


def _location_status(job: Job, profile: SearchProfile) -> str:
    if profile.matching_mode == "universal":
        from qa_job_bot.universal_matching import location_status

        return location_status(job, profile)
    location = job.location.casefold()
    description = job.description.casefold()
    location_and_description = f"{location}\n{description}"
    workplace = job.workplace_type.casefold()
    allowed_location = _has_allowed_scope(location, profile)

    if not allowed_location and (
        _contains(location, profile.blocked_locations)
        or _contains_whole_term(location, EUROPE_CIS_LOCATION_TERMS)
        or _contains_whole_term(location, RESTRICTED_LOCATION_WORDS)
        or _contains_whole_term(location, OTHER_RESTRICTED_REGIONS)
        or _contains_whole_term(location, US_STATE_LOCATION_WORDS)
    ):
        return "blocked"
    if _has_unacceptable_restriction(location_and_description, profile):
        return "blocked"

    is_serbia = bool(_contains_whole_term(location, SERBIA_WORDS)) or any(
        _contains_whole_term(segment, SERBIA_WORDS) and _contains(segment, GEO_CONTEXT_MARKERS)
        for segment in _geo_segments(description)
    )
    is_hybrid = (
        workplace == "hybrid"
        or "hybrid" in location
        or bool(
            _contains(
                description,
                (
                    "hybrid role",
                    "hybrid position",
                    "hybrid working",
                    "hybrid work",
                    "гибридная работа",
                    "гибридный формат",
                ),
            )
        )
    )
    if is_hybrid:
        return "allowed" if is_serbia else "not_remote"

    strong_remote_phrases = (
        "fully remote",
        "remote role",
        "remote position",
        "remote-first",
        "100% remote",
        "work remotely",
    )
    is_remote = (
        workplace == "remote"
        or job.remote is True
        or bool(_contains(location, REMOTE_WORDS))
        or bool(_contains(description, strong_remote_phrases))
    )
    if profile.require_remote and not is_remote:
        return "not_remote"

    if allowed_location:
        return "allowed"

    if _has_allowed_description_scope(description, profile):
        return "allowed"

    return "unknown"


def match_job(job: Job, profile: SearchProfile, *, day=None) -> MatchResult:
    title = job.title.casefold()
    searchable = " ".join((job.title, job.description, " ".join(job.tags))).casefold()
    reasons: list[str] = []
    score = 0
    universal = profile.matching_mode == "universal"

    if _contains(title, profile.excluded_title_keywords) or (
        profile.exclude_entry_level and _has_junior_level(job)
    ):
        return MatchResult(False, 0, ["исключённый уровень"], "unknown", rejection="excluded")

    if universal:
        role_matches = universal_role_matches(job, title, profile)
    elif profile.qa_title_fallback:
        role_matches = _looks_like_qa_title(title, profile.role_keywords)
    else:
        role_matches = _contains_whole_term(title, profile.role_keywords)
    related = adjacent_role_matches(job, profile) if not role_matches and universal else []
    skills = (
        skill_evidence(job, profile.skill_keywords)
        if universal
        else _contains(searchable, profile.skill_keywords)
    )
    if not (role_matches or related or (universal and skills)):
        reason = "нет совпадений по роли и навыкам" if universal else "не QA-позиция"
        return MatchResult(
            False,
            0,
            [reason],
            "unknown",
            rejection="role",
        )
    if role_matches:
        score += 35
        reasons.append(f"роль: {role_matches[0]}")
    elif related:
        score += 29
        reasons.append(f"смежная роль: {', '.join(related)}")
    else:
        score += 20

    decision = None
    if universal:
        from qa_job_bot.universal_matching import location_decision, preferred_location_matches

        decision = location_decision(job, profile, day)
    location_status = decision.status if decision else _location_status(job, profile)
    location_code = decision.code if decision else None
    location_reason = decision.reason if decision else None
    if location_status in {"blocked", "not_remote"}:
        return MatchResult(
            False,
            score,
            reasons + [location_reason or "география не подходит"],
            location_status,
            location_code,
            "schedule"
            if location_code == "working_hours_conflict"
            else "workplace"
            if location_status == "not_remote"
            else "geography",
        )
    if location_status == "allowed":
        score += 25
        reasons.append(location_reason or "подходит по географии")
    elif universal or profile.allow_unknown_remote_location:
        score += 8
        reasons.append(location_reason or "remote, географию стоит проверить")
    else:
        return MatchResult(
            False,
            score,
            reasons + [location_reason or "география неясна"],
            location_status,
            location_code,
            "geography_unknown",
        )

    if profile.working_languages:
        if universal:
            language = working_language_status(
                job.description, job.company, profile.working_languages
            )
        else:
            language = (
                "allowed"
                if matches_working_languages(
                    job.description, job.company, profile.working_languages
                )
                else "blocked"
            )
        if language == "blocked":
            return MatchResult(
                False,
                score,
                reasons + ["язык вакансии не подходит"],
                location_status,
                location_code,
                "language",
            )
        if language == "unknown":
            reasons.append("уточните рабочий язык")

    if universal and preferred_location_matches(job, profile):
        score += 5
        reasons.append("предпочтительная локация")

    seniority = _contains(title, profile.preferred_seniority)
    if seniority:
        score += 15
        reasons.append(f"уровень: {seniority[0]}")

    configured_terms = affirmed_terms if universal else _contains
    focus = (
        skill_evidence(job, profile.focus_qa_keywords)
        if universal
        else _contains(searchable, profile.focus_qa_keywords)
    )
    if focus:
        score += min(30, 15 + 5 * len(focus)) if universal else 20
        reasons.append(f"фокус: {', '.join(focus[:2])}")

    domains = configured_terms(searchable, profile.domain_keywords)
    if domains:
        score += min(15, 5 * len(domains))
        reasons.append(f"домен: {', '.join(domains[:2])}")

    if skills:
        score += min(15, 3 * len(skills))
        reasons.append(f"навыки: {', '.join(skills[:3])}")

    contract_terms = _contains(searchable, ("contractor", "b2b", "contract role"))
    if contract_terms:
        score += 5
        reasons.append(f"формат: {contract_terms[0]}")

    if job.salary:
        score += 3
        reasons.append("указана зарплата")

    score = min(score, 100)
    if universal and score < profile.min_score:
        reasons.append(LEGACY_WEAK_MATCH_REASON)
    accepted = universal or score >= profile.min_score
    return MatchResult(
        accepted, score, reasons, location_status, location_code, None if accepted else "score"
    )


def rank_jobs(jobs: list[Job], profile: SearchProfile) -> list[Job]:
    matched: list[Job] = []
    for job in jobs:
        result = match_job(job, profile)
        if not result.accepted:
            continue
        matched.append(
            replace(
                job,
                score=result.score,
                match_reasons=list(result.reasons),
                location_status=result.location_status,
            )
        )
    return sorted(
        matched,
        key=lambda job: (job.score, job.published_at is not None, job.published_at),
        reverse=True,
    )
