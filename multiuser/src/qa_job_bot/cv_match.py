import re
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass
from datetime import date
from decimal import Decimal
from fractions import Fraction
from typing import Literal, NotRequired, TypedDict

from qa_job_bot.cv_competencies import (
    COMPETENCY_ALIASES,
    COMPETENCY_INPUTS,
    TOOL_FAMILY_BY_NAME,
    direct_alias_groups,
    equivalent_tools,
    infer_competencies,
)
from qa_job_bot.cv_skill_context import (
    ADVANCED_ISSUE_TRACKING,
    ADVANCED_TEST_MANAGEMENT,
    AUTOMATION_ARCHITECTURE,
    AUTOMATION_DELIVERY,
    CONTEXT_ALIASES,
    CONTEXT_REASONS,
    ISSUE_TRACKERS,
    ISSUE_TRACKING,
    QA_FUNCTION,
    QA_PROCESSES,
    TEST_DESIGN,
    TEST_MANAGEMENT,
    TEST_MANAGERS,
    TEST_METHODS,
    advanced_tracker_work,
    contextual_options,
    contextual_terms,
    testing_platform_list,
    testing_platforms,
)
from qa_job_bot.job_details import extract_details
from qa_job_bot.job_language import OPTIONAL_WORDS, REQUIRED_WORDS, team_language_declarations
from qa_job_bot.matching import SKILL_ALIASES, affirmed_terms
from qa_job_bot.models import utcnow
from qa_job_bot.qa_skills import SCOPE_START, normalize_skill, skill_segments
from qa_job_bot.search_models import search_examples
from qa_job_bot.utils import html_to_text

MatchKey = Literal["role", "experience", "skills", "languages"]
RequiredStatus = Literal["met", "below", "unconfirmed"]


class SkillRequirement(TypedDict):
    requirement: str
    status: Literal["met", "partial", "unconfirmed"]
    cv: list[str]
    optional: NotRequired[bool]
    explanation: NotRequired[str]


class MatchBlock(TypedDict):
    key: MatchKey
    score: int | None
    cv: list[str]
    vacancy: list[str]
    explanation: str
    required_status: RequiredStatus | None
    skill_requirements: NotRequired[list[SkillRequirement]]


class MatchAssessment(TypedDict):
    score: int | None
    blocks: list[MatchBlock]
    unchecked_requirements: list[str]
    target_role: str | None


@dataclass(frozen=True)
class Evidence:
    text: str
    kind: str = ""
    section: str = ""


@dataclass(frozen=True)
class RoleVariant:
    text: str
    name: str
    level: int | None


@dataclass(frozen=True)
class PreparedCv:
    evidence: list[Evidence]
    skills: dict[str, list[str]]
    skill_quotes: list[str]
    languages: dict[str, tuple[int | None, str]]
    inferred: dict[str, str]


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
    "молодша": 1,
    "mid": 2,
    "mid level": 2,
    "middle": 2,
    "medior": 2,
    "средний": 2,
    "senior": 3,
    "sr": 3,
    "старший": 3,
    "старшая": 3,
    "старша": 3,
    "lead": 4,
    "staff": 4,
    "principal": 4,
    "ведущий": 4,
    "ведущая": 4,
    "провідний": 4,
    "провідна": 4,
    "head": 5,
    "director": 5,
    "руководитель": 5,
    "керівниця": 5,
    "директор": 5,
}
SENIORITY_PATTERN = re.compile(
    r"\b(?:"
    + "|".join(re.escape(level) for level in sorted(SENIORITY, key=len, reverse=True))
    + r")\b"
)
QA_TECH_ROLE = "qa technical lead"
QA_AUTOMATION_ROLE = "qa automation"
QA_PERFORMANCE_ROLE = "qa performance testing"
ROLE_GROUPS = {
    "product designer": (
        "product designer",
        "digital product designer",
        "designer product",
        "продуктовый дизайнер",
        "продуктового дизайнера",
        "дизайнер продукта",
        "дизайнера продукта",
        "продуктовий дизайнер",
        "дизайнер продукту",
        "дизайнера продукту",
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
        "дизайнер інтерфейсів",
    ),
    "ux researcher": (
        "ux researcher",
        "user researcher",
        "design researcher",
        "user experience researcher",
        "ux исследователь",
        "исследователь пользовательского опыта",
        "ux дослідник",
    ),
    "qa": (
        "qa",
        "qa engineer",
        "quality assurance engineer",
        "quality assurance specialist",
        "quality assurance analyst",
        "software quality assurance engineer",
        "software test engineer",
        "software tester",
        "test engineer",
        "test analyst",
        "qa инженер",
        "qa инженера",
        "инженер qa",
        "тестировщик",
        "тестировщика",
        "тестировщик программного обеспечения",
        "тестировщика программного обеспечения",
        "инженер по тестированию",
        "инженера по тестированию",
        "тестувальник",
        "тестувальника",
        "інженер з тестування",
        "інженера з тестування",
        "software qa",
    ),
    "manual qa": (
        "manual qa",
        "manual tester",
        "manual test engineer",
        "manual qa engineer",
        "qa engineer manual",
        "ручной тестировщик",
        "мануальный тестировщик",
    ),
    QA_AUTOMATION_ROLE: (
        "qa automation",
        "automation qa",
        "qa automation engineer",
        "qa engineer automation",
        "qa engineer sdet",
        "automation qa engineer",
        "test automation engineer",
        "automation test engineer",
        "sdet",
        "software development engineer in test",
        "инженер по автоматизации тестирования",
    ),
    QA_PERFORMANCE_ROLE: (
        "performance testing engineer",
        "performance test engineer",
        "load testing engineer",
        "load test engineer",
        "performance load testing engineer",
        "performance load test engineer",
        "load performance testing engineer",
        "load performance test engineer",
        "performance engineer load testing",
        "инженер по нагрузочному тестированию",
    ),
    "fullstack qa": ("fullstack qa", "full stack qa", "full stack qa engineer"),
    "backend": (
        "backend",
        "backend engineer",
        "backend developer",
        "back end engineer",
        "back end developer",
        "бэкенд разработчик",
        "бекенд розробник",
    ),
    "frontend": (
        "frontend",
        "frontend engineer",
        "frontend developer",
        "front end engineer",
        "front end developer",
        "фронтенд разработчик",
        "фронтенд розробник",
    ),
    "software engineer": (
        "software engineer",
        "software developer",
        "разработчик программного обеспечения",
        "инженер программист",
        "розробник програмного забезпечення",
        "інженер програміст",
    ),
    "fullstack developer": (
        "fullstack developer",
        "full stack developer",
        "full stack engineer",
        "fullstack engineer",
        "фулстек разработчик",
        "фулстек розробник",
    ),
    "mobile developer": (
        "mobile developer",
        "mobile engineer",
        "mobile app developer",
        "mobile application developer",
        "мобильный разработчик",
        "разработчик мобильных приложений",
        "мобільний розробник",
    ),
    "ios developer": ("ios developer", "ios engineer", "ios разработчик", "ios розробник"),
    "android developer": (
        "android developer",
        "android engineer",
        "android разработчик",
        "android розробник",
    ),
    "flutter developer": ("flutter developer", "flutter engineer", "flutter разработчик"),
    "react native developer": (
        "react native developer",
        "react native engineer",
        "react native разработчик",
    ),
    "product manager": (
        "product manager",
        "продакт менеджер",
        "менеджер продукта",
        "продуктовый менеджер",
        "менеджер продукту",
        "продуктовий менеджер",
    ),
    "product owner": (
        "product owner",
        "владелец продукта",
        "власник продукту",
    ),
    "project manager": (
        "project manager",
        "менеджер проектов",
        "менеджер проекта",
        "проектный менеджер",
        "керівник проєкту",
        "керівник проєктів",
        "менеджер проєкту",
        "менеджер проектів",
        "менеджер проєктів",
    ),
    "delivery manager": (
        "delivery manager",
        "деливери менеджер",
        "делівері менеджер",
    ),
    "scrum master": ("scrum master", "скрам мастер", "скрам майстер"),
    "business analyst": (
        "business analyst",
        "бизнес аналитик",
        "бізнес аналітик",
    ),
    "systems analyst": (
        "systems analyst",
        "system analyst",
        "business systems analyst",
        "системный аналитик",
        "системний аналітик",
    ),
    "data analyst": (
        "data analyst",
        "аналитик данных",
        "аналітик даних",
    ),
    "product analyst": (
        "product analyst",
        "продуктовый аналитик",
        "продуктовий аналітик",
    ),
    "bi analyst": (
        "bi analyst",
        "business intelligence analyst",
        "bi аналитик",
        "bi аналітик",
    ),
    "data engineer": (
        "data engineer",
        "инженер данных",
        "інженер даних",
    ),
    "analytics engineer": (
        "analytics engineer",
        "инженер аналитики",
        "інженер аналітики",
    ),
    "etl developer": ("etl developer", "etl engineer", "etl разработчик", "etl розробник"),
    "data scientist": (
        "data scientist",
        "специалист по науке о данных",
        "фахівець з науки про дані",
    ),
    "machine learning engineer": (
        "machine learning engineer",
        "ml engineer",
        "инженер машинного обучения",
        "інженер машинного навчання",
    ),
    "devops engineer": ("devops engineer", "devops", "devops инженер", "devops інженер"),
    "site reliability engineer": (
        "site reliability engineer",
        "sre",
        "инженер по надежности сервисов",
        "інженер з надійності сервісів",
    ),
    "platform engineer": (
        "platform engineer",
        "инженер платформы",
        "інженер платформи",
    ),
    "cloud infrastructure engineer": (
        "cloud infrastructure engineer",
        "cloud engineer",
        "инженер облачной инфраструктуры",
        "інженер хмарної інфраструктури",
    ),
    "developer advocate": (
        "developer advocate",
        "developer evangelist",
        "technical evangelist",
        "devrel engineer",
        "developer relations engineer",
        "технический евангелист",
    ),
}
LEADERSHIP_ROLES = {
    "of qa": "qa",
    "of quality assurance": "qa",
    "quality assurance": "qa",
    "qa team": "qa",
    "quality assurance team": "qa",
    "команды qa": "qa",
    "тестирования": "qa",
    "направления тестирования": "qa",
    "of qa automation": QA_AUTOMATION_ROLE,
    "of test automation": QA_AUTOMATION_ROLE,
    "qa tech": QA_TECH_ROLE,
    "qa technical": QA_TECH_ROLE,
    "tech qa": QA_TECH_ROLE,
    "technical qa": QA_TECH_ROLE,
    "qa tech team": QA_TECH_ROLE,
    "qa technical team": QA_TECH_ROLE,
    "quality assurance technical": QA_TECH_ROLE,
    "technical quality assurance": QA_TECH_ROLE,
    "delivery": "delivery manager",
    "of delivery": "delivery manager",
    "of product": "product manager",
    "of product management": "product manager",
    "продукта": "product manager",
    "of project management": "project manager",
    "проектов": "project manager",
    "of product design": "product designer",
    "of ux research": "ux researcher",
    "of data engineering": "data engineer",
    "of platform engineering": "platform engineer",
}
ROLE_FAMILIES = {
    role: family
    for family, roles in {
        "design": ("product designer", "ux designer", "ux researcher"),
        "qa": (
            "qa",
            "manual qa",
            QA_AUTOMATION_ROLE,
            "fullstack qa",
            QA_TECH_ROLE,
            QA_PERFORMANCE_ROLE,
        ),
        "software": ("backend", "frontend", "software engineer", "fullstack developer"),
        "mobile": (
            "mobile developer",
            "ios developer",
            "android developer",
            "flutter developer",
            "react native developer",
        ),
        "product": ("product manager", "product owner"),
        "delivery": ("project manager", "delivery manager", "scrum master"),
        "business analysis": ("business analyst", "systems analyst"),
        "data analytics": ("data analyst", "product analyst", "bi analyst"),
        "data engineering": ("data engineer", "analytics engineer", "etl developer"),
        "machine learning": ("data scientist", "machine learning engineer"),
        "infrastructure": (
            "devops engineer",
            "site reliability engineer",
            "platform engineer",
            "cloud infrastructure engineer",
        ),
        "developer relations": ("developer advocate",),
    }.items()
    for role in roles
}
ROLE_ALIASES = {term: role for role, terms in ROLE_GROUPS.items() for term in terms}
ROLE_TERMS = re.compile(
    r"\b(?:"
    + "|".join(map(re.escape, sorted(ROLE_ALIASES, key=lambda term: (-len(term), term))))
    + r")\b"
)
ROLE_PREFIX = re.compile(
    r"^(?:(?:i )?(?:worked|working) as(?: an?)?|(?:i am|i m)(?: an?)?|"
    r"работал\w* как|працюва\w* як)\s+"
)
ROLE_SUFFIX = re.compile(
    r"\s+(?:at(?!\s+large\b)|в|у|with building|building|with|specializing|focused|designing|"
    r"developing|"
    r"testing\s+(?:web|mobile|backend|software)|responsible|working)\b",
    re.I,
)
WORK_FORMAT = (
    r"(?:fully\s+remote|remote|hybrid|on[ -]site|full[ -]time|part[ -]time|contract|"
    r"удал[её]нно|гибрид|офис|полная занятость|віддалено|гібрид)"
)
ROLE_FORMAT_SUFFIX = re.compile(
    rf"\s*(?:\({WORK_FORMAT}\)|(?:[|·,]|\s[-–—])\s*{WORK_FORMAT})\s*$", re.I
)
ROLE_EMPLOYER_SUFFIX = re.compile(
    r"(?P<role>.+?)\s+(?i:at|в|у|@|\|)\s+(?!(?i:large)\b)[A-ZА-ЯЁІЇЄ0-9][^()\n]*"
)
ROLE_ADVERTISEMENT_PREFIX = re.compile(
    r"^(?:(?:vacancy|job opening|вакансия|вакансія)\s*[:–—-]\s*|"
    r"(?:[^\n]{1,120}?\s+)?(?:"
    r"(?:is\s+|are\s+|now\s+)?hiring(?:\s+for)?|"
    r"(?:is\s+|are\s+)?looking\s+for|seeks?|"
    r"ищет|ищем|шукає|шукаємо|"
    r"приглашает(?:\s+на\s+должность)?|запрошує(?:\s+на\s+посаду)?"
    r"\b)[\s:–—-]+(?:(?:the|an?)\s+)?)",
    re.I,
)
ROLE_CONTEXT = (
    r"(?:ai[ -]first|ai[ -]powered|crypto(?:currency)?|fin[ -]?tech|payments?|blockchain|web3|defi|"
    r"game[ -]?dev(?:elopment)?|gaming|video games|b2[bc](?:\s+saas)?|saas|"
    r"[mfdwx](?:\s*/\s*[mfdwx]){1,3}|all genders)"
)
ROLE_CONTEXT_SUFFIX = re.compile(
    rf"\s*\({ROLE_CONTEXT}(?:\s*(?:[,/&]|\band\b)\s*{ROLE_CONTEXT})*\)\s*$", re.I
)
QA_STACK_CONTEXT = {"cloud infrastructure"}
ROLE_STACK_SUFFIX = re.compile(r"\s*\((?P<stack>[^()]+)\)\s*$")
ROLE_STACK_SEPARATOR = re.compile(r"\s*[,/&]\s*")
ROLE_STACK_ALIASES = {"go": "golang"}
ACADEMIC_SECTION = re.compile(
    r"^(?:education(?: and training)?|academic background|certifications?|образование|"
    r"сертификаты|освіта|сертифікати)$",
    re.I,
)
ACADEMIC_ROLE = re.compile(
    r"^(?:(?:bachelor|master|associate)(?:['’]s)?(?:\s+(?:of|in|degree)\b|$)|"
    r"doctor(?:ate|\s+of\b)|(?:b|m)\.?\s*(?:sc|eng)\.?(?=\W|$)|ph\.?\s*d\.?(?=\W|$)|"
    r"(?:бакалавр|магистр|магістр|специалитет)\w*\b)",
    re.I,
)
AUTOMATION_ACTION = re.compile(
    r"^(?:i\s+(?:have\s+)?)?(?:built|building|design(?:ed|ing)|develop(?:ed|ing)|"
    r"implement(?:ed|ing)|maintain(?:ed|ing)|created|architected|owned|wrote|introduced|"
    r"established|automated|"
    r"led (?:the )?(?:design|development|implementation|maintenance)|"
    r"(?:design|development|implementation|ownership)(?: and maintenance)? of|"
    r"разработ(?:ал[аи]?|ка)|спроектировал[аи]?|"
    r"внедрил[аи]?|создал[аи]?|автоматизировал[аи]?|розробив|розробила|впровадив|впровадила)\b",
    re.I,
)
AUTOMATION_TOOL = re.compile(r"\b(?:playwright|cypress|selenium|pytest|appium|webdriverio)\b", re.I)
TEST_ARTIFACT = re.compile(r"\b(?:tests?|suites?|checks?|тест\w*|перевір\w*)\b", re.I)
AUTOMATION_ARTIFACT = re.compile(
    r"\b(?:(?:qa|test) automation|automation (?:frameworks?|architecture|suites?|infrastructure)|"
    r"automated (?:tests?|test(?:ing)? (?:suites?|frameworks?)|checks?)|"
    r"frameworks? for automat(?:ed|ing) test(?:s|ing)?|automati[sz](?:ed|ng) testing|"
    r"автоматизаци\w* тестировани\w*|автоматизированн\w* тест\w*|автотест\w*|"
    r"автоматизац\w* тестуван\w*|автоматизован\w* тест\w*)\b",
    re.I,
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
    r"(?:must[ -]have|required skills|(?:(?:key|technical|essential)\s+)?requirements|"
    r"(?:(?:required|minimum|basic|essential)\s*)?qualifications|"
    r"what (?:we(?:['’]re| are) looking for|you bring)|"
    r"требования|что (?:нужно|ожидаем)|вимоги)\s*:?",
    re.I,
)
CV_REQUIRED_HEADER = re.compile(
    r"what you(?:['’]ll| will) bring|qualifications\s*(?:&|and)\s*experience|"
    r"what you need to be successful|background and skills|core technical skills|"
    r"what (?:we need|we expect) from you|what you(?:['’]ll| will) need|"
    r"engineering fundamentals(?:\s*\([^()]*\))?|ожидания|требу(?:ется|ются)|"
    r"требования к кандидат\w*|нужны|потрібні",
    re.I,
)
CV_SKILLS_HEADER = re.compile(
    r"(?:(?:technical|core|core technical|professional)\s+)?skills|"
    r"tools|technologies|(?:tech(?:nology|nical)?\s+)?stack|(?:ключевые|технические) навыки|"
    r"навыки|инструменты|стек|навички|інструменти|технологии|технології",
    re.I,
)
CV_DUTIES_HEADER = re.compile(
    r"what you(?:['’]ll| will|['’]d| would) (?:actually )?do|"
    r"(?:(?:key|main|core|primary)\s+)?responsibilities|"
    r"your (?:tasks|role)|обязанности|задачи|предстоит|обов['’]язки|завдання",
    re.I,
)
PREFERRED_MARKERS = (
    r"nice[ -]to[ -]have|good to have|helpful,? (?:but )?not required|"
    r"(?:preferred|desired) (?:qualifications|skills)|(?:will be )?a (?:plus|bonus)|"
    r"(?:будет|станет) (?:большим )?(?:плюсом|преимуществом|бонусом)|"
    r"(?:плюсом|преимуществом) (?:будет|станет)|(?:дополнительные|желательные) навыки|"
    r"хорошо,? если есть|желательно|приветствуется|бажано|буде (?:перевагою|плюсом)|бажані вимоги"
)
CV_PREFERRED_HEADER = re.compile(PREFERRED_MARKERS, re.I)
PREFERRED_PREFIX = re.compile(rf"^(?:{PREFERRED_MARKERS})\b[\s:·–—-]*", re.I)
PREFERRED_SUFFIX = re.compile(
    r"\s*[–—-]\s*(?:необязательн\w* (?:навык\w*|требовани\w*)|"
    r"не ?обязательны|optional(?: skills)?|бажан\w* навич\w*)[.!]?$|"
    r"\s+(?:is |are )?(?:optional|желательн\w*|бажан\w*)[.!]?$",
    re.I,
)
INLINE_REQUIRED = re.compile(r"^(?:нужн(?:ы|а|о|ен)|потрібн(?:і|а|е|ий))\s+(?=\S)", re.I)
INLINE_DUTIES = re.compile(r"^(?:вам\s+)?(?:предстоит|потрібно буде)\s+(?=\S)", re.I)
APPLICATION_INTRO = re.compile(r"^(?:для отклика|щоб відгукнути[сc]я|to apply)\s", re.I)
CV_SECTION_END = re.compile(
    r"what (?:we offer|you can expect)|why (?:join us|work with us)|"
    r"(?:our )?hiring process|application process|about (?:us|the company|the role)|"
    r"how to apply|benefits|perks|contacts?|what we provide|"
    r"(?:the )?process|apply(?: for (?:the|this) role)?|"
    r"что (?:мы предлагаем|предлагаем)|условия(?: работы)?|о компании|контакты|как откликнуться",
    re.I,
)
ASSESSMENT_SECTIONS = (
    (CV_REQUIRED_HEADER, "Requirements"),
    (REQUIREMENT_HEADER, "Requirements"),
    (CV_DUTIES_HEADER, "Responsibilities"),
    (CV_PREFERRED_HEADER, "Nice to have"),
    (CV_SECTION_END, "Benefits"),
)
VACANCY_HTML = re.compile(r"<(?:h[1-6]|p|div|li|section|ul|ol|br|strong|script|style)\b", re.I)
VACANCY_EMOJI_BULLET = re.compile(r"^\s*[\U0001F000-\U0001FAFF\u2600-\u27ff]")
REQUIREMENT_CLAUSE_BREAK = re.compile(r";(?![ \t]*(?:and|or|и|или|та|або)\b)[ \t]*(?=\S)", re.I)
INLINE_LIST_BREAK = re.compile(
    r",\s+(?![^()]*\)|(?:что|чтобы|котор\w*|що|щоб|which|that|including|such as)\b)", re.I
)
INLINE_REQUIREMENT_JOIN = re.compile(
    r"\s+(?:и|та|and)\s+(?=(?:готовност\w*|способност\w*|умени\w*|ability to|willingness to)\b)",
    re.I,
)
SECTION_PREFIX = re.compile(r"^(Requirements|Responsibilities|Nice to have|Benefits):")
UNSUPPORTED_REQUIREMENT = re.compile(
    r"\b(?:degree|diploma|certification|certified|clearance|work authorization|visa|license|"
    r"диплом\w*|сертификат\w*|разрешение на работу|дозвіл на роботу)\b",
    re.I,
)
CANDIDATE_SKILL_BOUNDARY = re.compile(r"[,.]?\s+(?:and|but|а|но|але)\s+(?=(?:i|я)\s)", re.I)
CANDIDATE_SKILL_NON_EVIDENCE = re.compile(
    r"\b(?:(?:(?:my|our|the|previous)\s+)?(?:team|colleagues|coworkers|company|employer)\s+"
    r"(?:(?:has|have|had)\s+)?(?:uses?|used|works?|worked|built|runs?|ran|implemented|"
    r"maintains?|maintained|adopted|leverages?|leveraged|tests?|tested)\b|"
    r"(?:(?:моя|наша)\s+команда|коллеги|колеги)\s+(?:использу\w*|использовал\w*|"
    r"работа\w*|разрабатыва\w*|використов\w*|працю\w*)\b)|"
    r"\b(?:(?:want|plan|hope)\s+to\s+(?:learn|study)|(?:хочу|планирую|планую)\s+"
    r"(?:изучить|освоить|вивчити))\b|"
    r"\b(?:heard of|mentioned|considered (?:using|adopting)|evaluated for future use)\b",
    re.I,
)
ALTERNATIVE = re.compile(r"\s+(?:(?:and/)?or|(?:и/)?или|(?:та/)?або)\s+|\s+/\s+", re.I)
YEARS_COUNT = r"(?P<years>\d{1,2}(?:[.,]\d+)?)(?:\s*\+|\s*[–—-]\s*\d{1,2})?"
YEARS_UNIT = r"(?:years?|лет|года?|років|роки?)"
EXPERIENCE_NUMBER = re.compile(rf"(?<![\w.]){YEARS_COUNT}\s*{YEARS_UNIT}\b", re.I)
EXPERIENCE_CONTEXT = re.compile(
    r"\b(?:experience|work(?:ed|ing)?|опыт\w*|стаж\w*|досвід\w*|років роботи)\b", re.I
)
EXPERIENCE_SCOPE = re.compile(
    r"\b(?:experience|опыт\w*|стаж\w*|досвід\w*)\s+"
    r"(?:working\s+)?"
    r"(?:as(?:\s+an?)?|в (?:должности|роли|качестве)|на посаді|in|with|of|в|у|з|с|на)\s+"
    r"(?P<scope>[^\W\d_][\w+#.&/ -]*)",
    re.I,
)
YEARS_AS_ROLE = re.compile(
    rf"\b{YEARS_UNIT}\s+(?:as(?:\s+an?)?|в (?:должности|роли|качестве)|на посаді)\s+"
    r"(?P<scope>[\w+#.&/ -]+)",
    re.I,
)
YEARS_IN_FIELD = re.compile(
    rf"\b{YEARS_UNIT}\s+(?:of\s+)?(?!of\b)(?P<scope>[\w+#.&/ -]+?)\s+"
    r"(?:experience|опыта|стажа|досвіду)\b",
    re.I,
)
YEARS_WITHIN_FIELD = re.compile(
    rf"{EXPERIENCE_NUMBER.pattern}\s+(?:(?:specifically|именно|безпосередньо)\s+)?"
    r"(?:in|within|with|в|у|с|з)\s+(?P<scope>[^\W\d_][\w+#.&/ -]*)",
    re.I,
)
TENURE_CLAUSE_BREAK = re.compile(
    r";\s*|,\s*(?:and|but|while|including|а|но|из них|та|але|з них)\s+|"
    r"\s+(?:and|including|из них|з них)\s+(?=(?:at least |от |від )?\d)",
    re.I,
)
TENURE_MINIMUM = re.compile(
    rf"\b(?:at least|minimum(?: of)?|from|от|не менее|как минимум|від|не менше)\s+"
    rf"{EXPERIENCE_NUMBER.pattern}|(?<![\w.])\d{{1,2}}(?:[.,]\d+)?\s*\+\s*{YEARS_UNIT}\b",
    re.I,
)
GENERAL_TENURE = re.compile(
    r"\b(?:overall|total|in total|общ\w*|суммарн\w*|загальн\w*|в шапке вакансии)\b",
    re.I,
)
SCOPE_QUALIFIERS = re.compile(
    r"^(?:(?:professional|relevant|commercial|hands on|practical|software|work|"
    r"общ\w*|загальн\w*)\b\s*)+"
)
SCOPE_QUALIFIER_SUFFIX = re.compile(
    r"\s+(?:(?:in|for|using|with|within|в|у|для|з|с)\b.+"
    r"|(?:required|preferred|minimum)\b.*)$"
)
QA_GENERAL_EXPERIENCE = "general qa experience"
EXPERIENCE_TOPICS = {
    QA_GENERAL_EXPERIENCE: (
        "qa",
        "quality assurance",
        "testing",
        "тестирование",
        "тестирования",
        "тестуванні",
        "тестування",
        "тестировании",
    ),
    "test automation": (
        "test automation",
        "qa automation",
        "automation qa",
        "автоматизации тестирования",
        "автоматизації тестування",
    ),
    "ux researcher": ("ux research", "user research", "ux исследования", "ux дослідження"),
    "product manager": ("product management", "управление продуктами", "управлении продуктом"),
    "project manager": (
        "project management",
        "project managing",
        "управлении проектами",
        "управление проектами",
        "управління проєктами",
        "менеджера проектов",
        "менеджером проектов",
        "менеджера проєктів",
    ),
    "delivery manager": ("delivery management",),
    "business analyst": (
        "business analysis",
        "бизнес анализ",
        "бизнес аналитиком",
        "бізнес аналіз",
    ),
    "systems analyst": ("systems analysis", "system analysis", "системный анализ"),
    "data analyst": ("data analytics", "data analysis", "анализ данных", "аналіз даних"),
    "product analyst": ("product analytics",),
    "data engineer": ("data engineering", "инженера данных", "інженера даних"),
    "analytics engineer": ("analytics engineering",),
    "data scientist": ("data science",),
    "site reliability engineer": ("site reliability engineering",),
    "platform engineer": ("platform engineering",),
}
EXPERIENCE_TOPIC_ALIASES = {
    term: name for name, terms in EXPERIENCE_TOPICS.items() for term in terms
}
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
LANGUAGE_LEVEL_PREFIX = re.compile(
    LEVELS.pattern + r"(?:[\s,/&-]+(?:clear|written|spoken|oral|verbal|письменн\w*|устн\w*|"
    r"письмов\w*|усн\w*)\b)+\s*$",
    re.I,
)
CEFR_AFTER_LANGUAGE = re.compile(r"[\s:(–—-]*([abc][12])\b", re.I)
LANGUAGE_DECLARATION = re.compile(
    r"(?:(?:professional|strong|working)\s+)?"
    + LANGUAGES.pattern
    + r"(?:[\s:–—-]*\(?(?:professional|strong|working)\)?)?",
    re.I,
)

SKILL_VOCABULARY = {
    normalize_skill(term)
    for profile in search_examples()["items"].values()
    for field in ("skill_keywords", "focus_qa_keywords")
    for term in profile[field]
}
CV_SKILL_ALIASES = {
    **{term: direct_alias_groups(term, groups) for term, groups in SKILL_ALIASES.items()},
    **{term: ((canonical,),) for term, canonical in CONTEXT_ALIASES.items()},
    **{term: ((canonical,),) for term, canonical in COMPETENCY_ALIASES.items()},
    "iac": (("infrastructure as code",),),
    "js": (("javascript",),),
    "java script": (("javascript",),),
    "ecmascript": (("javascript",),),
    "ts": (("typescript",),),
    "type script": (("typescript",),),
}
SKILL_TERMS = (
    SKILL_VOCABULARY
    | CV_SKILL_ALIASES.keys()
    | COMPETENCY_INPUTS
    | TOOL_FAMILY_BY_NAME.keys()
    | {
        "c#",
        "c++",
        "salesforce",
        "hubspot",
        "adobe photoshop",
        "adobe illustrator",
        "http 1 1",
        "http 2",
        "http 3",
        "http internals",
    }
)
SKILL_PATTERN = re.compile(
    r"(?<![\w+#])(?:"
    + "|".join(
        re.escape(term)
        for term in sorted(SKILL_TERMS - {"go"}, key=lambda term: (-len(term), term))
    )
    + r")(?![\w+#])"
)
EXPLICIT_SKILLS = re.compile(rf"^(?:{CV_SKILLS_HEADER.pattern})\s*:\s*", re.I)
CV_PROFILE_SKILLS_HEADER = re.compile(
    rf"(?:{CV_SKILLS_HEADER.pattern})|specialit(?:ies|y)|specialties|competencies|"
    r"areas of expertise|специализации|компетенции|спеціалізації|компетенції",
    re.I,
)
CV_PROFILE_SKILLS = re.compile(rf"^(?:{CV_PROFILE_SKILLS_HEADER.pattern})\s*:\s*", re.I)
CV_PROFILE_SUMMARY = re.compile(r"^(?:summary|profile|about me|профиль|обо мне|про мене)$", re.I)
CV_SUMMARY_EXPERIENCE = re.compile(
    r"\b(?:my experience includes|experience (?:spans|with|in)|"
    r"with (?:a )?background (?:in|spanning)|hands[- ]on with|"
    r"(?:мой )?опыт (?:включает|охватывает)|(?:мій )?досвід охоплює)\b",
    re.I,
)
SKILL_LIST_SPLIT = re.compile(r"\s*[,;]\s*(?:(?:and|и|та)\s+)?|\s+(?:and|и|та|&|[-–—·])\s+", re.I)
SKILL_CATEGORY = re.compile(r"^[\w &/+()-]{2,60}:\s*(?=\S)")
LINEAR_REGRESSION = re.compile(r"\blinear (?:regression|models?)\b", re.I)
SKILL_LIST_NUMBER = re.compile(r"^\d+[.)]\s+")
SKILL_WORD = r"[^\W\d_][\w.+#/'’&\-]*"
EXPLICIT_SKILL_NAME = re.compile(rf"{SKILL_WORD}(?:\s+{SKILL_WORD}){{0,5}}")
SKILL_PLACEHOLDER = re.compile(
    r"^(?:or )?(?:equivalent|a plus|etc|similar|analogous tools?|аналог\w*|подобн\w*)$", re.I
)
SKILL_DECLARATION = re.compile(
    r"^(?:(?:you\s+(?:must\s+)?have|we\s+(?:need|require)|i\s+(?:have|am)|"
    r"must have|demonstrated|proven|strong|practical|hands[- ]on)\s+)*"
    r"(?:(?:experience|expertise|proficiency|proficient|familiarity|familiar|"
    r"knowledge|skilled|competence|competent)\s+(?:with|in|of)|"
    r"(?:опыт(?: работы)?|досвід(?: роботи)?)\s+(?:с|со|в|з|у)|"
    r"(?:знание|владение|знання|володіння))\s+",
    re.I,
)
SKILL_SUFFIX = re.compile(
    r"\s+(?:(?:is\s+)?(?:an?\s+)?(?:must|require[ds]|mandatory|preferred|optional|plus)|"
    r"обязател\w*|обов[’']язков\w*|желательно|бажано|(?:is\s+)?a bonus)\s*[.!;]*$",
    re.I,
)
SKILL_LIST_CONTEXT = re.compile(
    r"^(?:must (?:have|know)|know(?:ledge of)?)\s+|"
    r"\b(?:we|you|that|which|etc|during|every|including|like|such as|minimum|"
    r"at least|at most|hour\w*|"
    r"weekends?|timezone|relocation|hybrid|remote|переезд\w*|часов|удаленн\w*)\b",
    re.I,
)
CV_SKILL_VERB = re.compile(
    r"^(?:(?:i\s+(?:have\s+)?|я\s+)?(?:use[ds]?|using|work(?:ed|ing)?\s+(?:directly\s+)?(?:with|in)|"
    r"использу\w*|использовал\w*|пользу\w*|работа\w*\s+(?:с|в)|"
    r"використов\w*|працю\w*\s+(?:з|у))|team leadership\s+using)\s+",
    re.I,
)
CV_SKILL_USAGE = re.compile(
    r"\b(?:using|with|via|с использованием|используя|використовуючи|за допомогою)\s+"
    r"(?P<skills>.+?)(?:\s+(?:to|for|для|щоб)\s+[^,]+)?[.!]?$",
    re.I,
)
SKILL_USAGE_PURPOSE = re.compile(r"\s+(?:to|for|для|щоб)\s+", re.I)
CV_OWNED_WORK = re.compile(
    r"^(?:i\s+(?:have\s+)?|я\s+)?(?:led|managed|built|building|designed|designing|"
    r"developed|developing|implemented|implementing|maintained|maintaining|"
    r"created|creating|conducted|conducting|prepared|performed|performing|owned|"
    r"introduced|established|configured|integrated|tested|wrote|shipped|deployed|reported|"
    r"documented|triaged|analy[sz]ed|planned|ran|prototyped|facilitated|moderated|"
    r"interviewed|modeled|modelled|defined|improved|optimized|optimised|monitored|"
    r"stayed hands[- ]on|"
    r"вел[аи]?|управлял[аи]?|внедрил[аи]?|разработал[аи]?|провел[аи]?|настроил[аи]?|тестировал[аи]?|"
    r"створив|створила|розробив|розробила|впровадив|впровадила|проводив|проводила|"
    r"тестував|тестувала)\b",
    re.I,
)
CV_TESTED_SYSTEM = re.compile(
    r"^(?:i\s+(?:have\s+)?|я\s+)?(?:tested|reported|triaged|validated|"
    r"тестировал[аи]?|тестував|тестувала)\b",
    re.I,
)
CV_TEST_ACTIVITY = re.compile(
    r"\b(?:tested|testing|тестиров\w*|тестув\w*|проверял[аи]?|перевіряв|перевіряла)\b",
    re.I,
)
CV_TEST_PLATFORM_LABEL = re.compile(
    r"^(?:testing (?:domains|platforms)|платформы тестирования|платформи тестування)\s*:",
    re.I,
)
CV_TEST_PLATFORMS = {
    "web testing": re.compile(r"\b(?:web|browsers?|веб|браузер\w*)\b", re.I),
    "mobile testing": re.compile(
        r"\b(?:mobile|мобильн\w*|мобільн\w*|ios|android)\b",
        re.I,
    ),
    "ios testing": re.compile(r"\bios\b", re.I),
    "android testing": re.compile(r"\bandroid\b", re.I),
    "real device testing": re.compile(
        r"\b(?:real|physical|actual) devices?\b|"
        r"\b(?:реальн\w*|физическ\w*) (?:устройств\w*|пристро\w*)\b",
        re.I,
    ),
}
CV_EDUCATION = re.compile(
    r"^(?:education|academic|certifications?|образование|освіта|сертификаты|сертифікати)\b", re.I
)
CV_STANDALONE_TOOL = re.compile(r"[A-ZА-ЯЁІЇЄ][\w.+#/'’\-]*[.]?")
OWNED_TOOL_USAGE = {
    "unity game engine": re.compile(
        r"\b(?:unity(?:3d| (?:game engine|engine|editor))|"
        r"(?:in|on|with|using|на|в|с) unity|unity (?:games?|builds?|scenes?))\b",
        re.I,
    ),
    "linear": re.compile(
        r"\b(?:(?i:in|with|using|via|configured|integrated|на|в|с|настроил[аи]?) Linear|"
        r"Linear (?i:workflows?|issues?|dashboards?|boards?|projects?))\b"
    ),
}
STACK_LANGUAGES = frozenset(
    {
        "go",
        "golang",
        "python",
        "javascript",
        "typescript",
        "java",
        "c#",
        "c++",
        "rust",
        "kotlin",
        "swift",
        "ruby",
        "php",
    }
)
GENERIC_AUTOMATION = {"test automation", AUTOMATION_DELIVERY, AUTOMATION_ARCHITECTURE}
GO_USAGE = re.compile(r"\b(?i:in|with|using|на|с) Go(?![\w-])")


def distinct(items: Iterable[str]) -> list[str]:
    return list(dict.fromkeys(item for item in items if item))


def display_quote(value: str) -> str:
    return value if len(value) <= 350 else value[:349] + "…"


def block(key: MatchKey, score, cv, vacancy, explanation, required_status=None) -> MatchBlock:
    candidate_quotes = distinct(cv)
    vacancy_quotes = distinct(vacancy)
    if max(len(candidate_quotes), len(vacancy_quotes)) > 12:
        explanation += " Показаны первые 12 фрагментов с каждой стороны."
    return {
        "key": key,
        "score": score,
        "cv": [display_quote(item) for item in candidate_quotes[:12]],
        "vacancy": [display_quote(item) for item in vacancy_quotes[:12]],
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
        categorized_skills = CV_PROFILE_SKILLS_HEADER.fullmatch(section) and SKILL_CATEGORY.match(
            text
        )
        if (
            kind == "heading"
            and not categorized_skills
            or EXPERIENCE_SECTION.fullmatch(section_name)
            or CV_PROFILE_SKILLS_HEADER.fullmatch(section_name)
            or SECTION_BOUNDARIES.fullmatch(section_name)
        ):
            section = section_name
            if not (INLINE_LANGUAGE_LIST.match(text) or CV_PROFILE_SKILLS.match(text)):
                continue
        if kind in {"title", "contact"}:
            continue
        inline_skills = CV_PROFILE_SKILLS.match(text)
        clause_section = inline_skills[0].strip(": \t") if inline_skills else section
        for clause in CLAUSES.split(text):
            if clean := clause.lstrip(" \t•*#–—-").rstrip(" \t•*–—-"):
                evidence.append(Evidence(clean, kind, clause_section))
    return evidence


def points(value: Fraction | int) -> int:
    return max(1, min(10, int(value + Fraction(1, 2))))


def role_without_context(value: str) -> str:
    while stripped := ROLE_CONTEXT_SUFFIX.sub("", ROLE_FORMAT_SUFFIX.sub("", value)):
        if stripped == value:
            break
        value = stripped
    return value.strip()


def role_name_and_level(value: str) -> tuple[str, int | None]:
    text = normalize_skill(value)
    text = ROLE_PREFIX.sub("", text)
    level = max((SENIORITY[match[0]] for match in SENIORITY_PATTERN.finditer(text)), default=None)
    role = " ".join(SENIORITY_PATTERN.sub("", text).split())
    if level is not None and level >= SENIORITY["lead"]:
        role = LEADERSHIP_ROLES.get(role, role)
    return ROLE_ALIASES.get(role, role), level


def role_without_stack(value: str) -> RoleVariant:
    if stack := ROLE_STACK_SUFFIX.search(value):
        title = value[: stack.start()].strip()
        name, level = role_name_and_level(title)
        family = ROLE_FAMILIES.get(name)
        terms = map(normalize_skill, ROLE_STACK_SEPARATOR.split(stack["stack"]))
        context = QA_STACK_CONTEXT if family == "qa" else ()
        if family and all(
            ROLE_STACK_ALIASES.get(term, term) in SKILL_TERMS or term in context for term in terms
        ):
            return RoleVariant(title, name, level)
    return RoleVariant(value, *role_name_and_level(value))


def role_variant(value: str) -> RoleVariant:
    value = role_without_context(value)
    if employer := ROLE_EMPLOYER_SUFFIX.fullmatch(value):
        role = role_without_stack(role_without_context(employer["role"]))
        if role.name in ROLE_FAMILIES:
            return role
    return role_without_stack(value)


def split_role_text(value: str, delimiters: str) -> Iterable[str]:
    depth = 0
    start = 0
    for index, char in enumerate(value):
        if char in "([":
            depth += 1
        elif char in ")]":
            depth = max(0, depth - 1)
        elif depth == 0 and char in delimiters:
            yield value[start:index]
            start = index + 1
    yield value[start:]


def role_variants(value: str) -> list[RoleVariant]:
    whole = role_variant(value)
    if whole.name in ROLE_FAMILIES:
        return [whole]
    return [
        option for part in split_role_text(whole.text, "/") if (option := role_variant(part)).name
    ]


def vacancy_role_variants(title: str) -> list[RoleVariant]:
    return role_variants(ROLE_ADVERTISEMENT_PREFIX.sub("", title.strip(), count=1))


def preferred_role(
    options: Sequence[RoleVariant], preferences: Sequence[str]
) -> RoleVariant | None:
    by_name = {option.name: option for option in reversed(options)}
    return next(
        (
            by_name[option.name]
            for preference in preferences
            for option in role_variants(preference)
            if option.name in by_name
        ),
        None,
    )


def role_quotes(line: Evidence, targets: set[str]) -> list[RoleVariant]:
    if (
        DENIAL.search(line.text)
        or ACADEMIC_ROLE.match(line.text)
        or ACADEMIC_SECTION.fullmatch(line.section)
    ):
        return []
    prefix = next(iter(split_role_text(line.text, "\n|·,;@")))
    options = role_variants(prefix)
    if not any(option.name in targets or option.name in ROLE_FAMILIES for option in options):
        leading = ROLE_SUFFIX.split(prefix, 1)[0]
        if leading != prefix:
            leading_options = role_variants(leading)
            if any(
                option.name in targets or option.name in ROLE_FAMILIES for option in leading_options
            ):
                options = leading_options
    if len(options) == 1 and options[0].name not in ROLE_FAMILIES and "(" in prefix:
        base = role_variant(prefix.partition("(")[0])
        if base.name in ROLE_FAMILIES or base.name in targets:
            options = [base]
    return [
        option
        for option in options
        if line.kind == "role" or option.name in targets or option.name in ROLE_FAMILIES
    ]


def compare_roles(candidate: RoleVariant, target: RoleVariant, automation: Sequence[str] = ()):
    if candidate.name == target.name:
        if target.level is not None and candidate.level is None:
            return 8, "Должность совпадает, уровень в CV не указан.", ()
        if target.level is not None and candidate.level < target.level:
            return 6, "Должность совпадает, указанный уровень ниже требуемого.", ()
        return 10, "Подтверждена та же должность. Указанный грейд учтён.", ()
    family = ROLE_FAMILIES.get(candidate.name)
    if family and family == ROLE_FAMILIES.get(target.name):
        grade_matches = target.level is None or (
            candidate.level is not None and candidate.level >= target.level
        )
        if target.name == QA_AUTOMATION_ROLE and automation and grade_matches:
            return 8, "Смежная должность с подтверждённой разработкой автотестов.", automation
        if (
            QA_TECH_ROLE in (candidate.name, target.name)
            and target.name != QA_AUTOMATION_ROLE
            and target.level is not None
            and target.level >= SENIORITY["lead"]
            and grade_matches
        ):
            return 8, "Подтверждена смежная руководящая роль в QA с подходящим грейдом.", ()
        return 6, "В CV подтверждена смежная специализация.", ()
    return 1, "Среди подтверждённых должностей совпадение не найдено.", ()


def automation_work(quote: str) -> bool:
    return bool(AUTOMATION_ACTION.match(quote)) and bool(
        AUTOMATION_ARTIFACT.search(quote)
        or AUTOMATION_TOOL.search(quote)
        and TEST_ARTIFACT.search(quote)
    )


def role_block(title, cv, options, selected):
    names = {option.name for option in options}
    automation = (
        list(filter(automation_work, cv.skill_quotes)) if QA_AUTOMATION_ROLE in names else []
    )
    roles = [
        (*compare_roles(role, target, automation), line.text)
        for line in cv.evidence
        for role in role_quotes(line, names)
        for target in options
    ]
    if not options or not roles:
        explanation = (
            "Должность вакансии не указана."
            if not options
            else ("В CV нет подтверждённой должности для сравнения.")
        )
        return block("role", None, [], [title], explanation)
    score, explanation, _, _ = max(roles, key=lambda part: part[0])
    quotes = [
        item
        for value, reason, extra, text in roles
        if (value, reason) == (score, explanation)
        for item in (text, *extra)
    ]
    if selected is not None:
        explanation = f"Оценивается выбранная роль «{selected.text}». {explanation}"
    elif len(options) == 1 and options[0].text != title:
        explanation = f"Из заголовка выделена роль «{options[0].text}». {explanation}"
    return block("role", score, quotes, [title], explanation)


def vacancy_assessment_text(description: str) -> tuple[str, set[str]]:
    if VACANCY_HTML.search(description):
        description = html_to_text(description)
    lines = []
    literal_skills = set()
    in_preferred = False
    in_skill_list = False
    for line in description.splitlines():
        clean = re.sub(r"^[^\w]*", "", line).replace("：", ":")
        label, _, content = clean.partition(":")
        label = label.strip(" *_?!\t")
        if CV_SKILLS_HEADER.fullmatch(label) or label.casefold() == "required skills":
            in_preferred = in_preferred and label.casefold() != "required skills"
            lines.append("Nice to have:" if in_preferred else "Requirements:")
            in_skill_list = not content.strip()
            if content.strip():
                lines.append(f"Skills: {content.strip()}")
                literal_skills.update(REQUIREMENT_CLAUSE_BREAK.split(content.strip())[1:])
            continue
        heading = next(
            (name for pattern, name in ASSESSMENT_SECTIONS if pattern.fullmatch(label)), None
        )
        if heading:
            in_preferred = heading == "Nice to have"
            in_skill_list = False
            lines.append(f"{heading}:{content}")
        elif (intro := INLINE_REQUIRED.match(clean)) and not optional_requirement(clean):
            in_preferred = False
            in_skill_list = False
            items = INLINE_LIST_BREAK.split(clean[intro.end() :])
            lines.append("Requirements:")
            if len(items) > 2 and not LANGUAGES.search(clean):
                lines.extend(
                    f"- {part}" for item in items for part in INLINE_REQUIREMENT_JOIN.split(item)
                )
            else:
                lines.append(f"- {clean}")
        elif INLINE_DUTIES.match(clean):
            in_preferred = False
            in_skill_list = False
            lines.extend(("Responsibilities:", f"- {clean}"))
        elif APPLICATION_INTRO.match(clean):
            in_preferred = False
            in_skill_list = False
            lines.append(f"Benefits: {clean}")
        else:
            rendered = f"- {clean}" if clean and VACANCY_EMOJI_BULLET.match(line) else line
            lines.append(rendered)
            if in_skill_list:
                literal_skills.update(
                    clause.strip(" \t•*–—-#") for clause in REQUIREMENT_CLAUSE_BREAK.split(rendered)
                )
    return REQUIREMENT_CLAUSE_BREAK.sub("\n", "\n".join(lines)), literal_skills


def vacancy_lines(description):
    details = extract_details(description, max_section_items=None)
    preferred = details.get("preferred_requirements", [])
    required = [line for line in details["requirements"] if not optional_requirement(line)]
    mandatory = required.copy()
    optional = [line for line in details["requirements"] if optional_requirement(line)] + preferred
    lines = description.splitlines()
    structured = bool(details["requirements"]) or any(
        line.startswith("Requirements:") for line in lines
    )
    section = ""
    for line in lines:
        clean = line.strip(" \t•*#–—-")
        if heading := SECTION_PREFIX.match(clean):
            section = heading[1]
            continue
        if section in {"Benefits", "Responsibilities"}:
            continue
        if optional_requirement(clean):
            optional.append(clean)
        elif section != "Nice to have" and declared_experience_minimum(clean):
            required.append(clean)
            mandatory.append(clean)
        elif (
            not structured
            and section != "Nice to have"
            and (
                REQUIRED_WORDS.search(clean)
                or VACANCY_SKILL_CONTEXT.match(clean)
                or EXPLICIT_REQUIREMENT.search(clean)
            )
        ):
            required.append(clean)
            if EXPLICIT_REQUIREMENT.search(clean) and not REQUIREMENT_HEADER.fullmatch(clean):
                mandatory.append(clean)
    mandatory = distinct(line for line in mandatory if not DENIAL.search(line))
    return distinct(required), distinct(optional), details["responsibilities"], mandatory


def optional_requirement(value: str) -> bool:
    return bool(
        OPTIONAL_WORDS.search(value)
        or PREFERRED_PREFIX.match(value)
        or PREFERRED_SUFFIX.search(value)
    )


def skill_list_items(value):
    source = SKILL_LIST_NUMBER.sub("", value.strip(" \t.;"))
    return [source] if normalize_skill(source) in SKILL_TERMS else SKILL_LIST_SPLIT.split(source)


def literal_skill_terms(value):
    terms = set()
    for item in skill_list_items(value):
        phrase = SKILL_SUFFIX.sub("", item).strip(" \t.;")
        normalized = normalize_skill(phrase)
        if normalized in SKILL_TERMS or (
            EXPLICIT_SKILL_NAME.fullmatch(phrase)
            and not SKILL_PLACEHOLDER.fullmatch(normalized)
            and not SKILL_LIST_CONTEXT.search(phrase)
            and not DENIAL.search(phrase)
            and not LANGUAGES.search(phrase)
            and not EXPERIENCE_CONTEXT.search(phrase)
            and not UNSUPPORTED_REQUIREMENT.search(phrase)
        ):
            terms.add(normalized)
    return terms


def catalog_skill_terms(value):
    source = LINEAR_REGRESSION.sub("", value)
    return {
        match[0]
        for text in skill_segments([source])
        if not SCOPE_START.match(text)
        for match in SKILL_PATTERN.finditer(text)
        if affirmed_terms(text, (match[0],), boundary=r"\w+#")
    }


def skill_options(value, *, explicit=False, exact_terms: Iterable[str] = (), qa=False):
    value = PREFERRED_SUFFIX.sub("", PREFERRED_PREFIX.sub("", value))
    source = EXPLICIT_SKILLS.sub("", value)
    names = SKILL_DECLARATION.sub("", source)
    explicit = explicit or names != value or normalize_skill(names) in SKILL_TERMS
    alternatives = []
    for part in ALTERNATIVE.split(names):
        if qa and (platforms := testing_platform_list(part)):
            alternatives.append(platforms)
            continue
        literal = literal_skill_terms(part)
        if explicit:
            terms = literal.union(
                *(
                    catalog_skill_terms(item)
                    for item in skill_list_items(part)
                    if not literal_skill_terms(item)
                )
            )
        else:
            exact = literal.intersection(exact_terms)
            if exact:
                terms = exact.union(
                    *(
                        catalog_skill_terms(item)
                        for item in skill_list_items(part)
                        if literal_skill_terms(item).isdisjoint(exact)
                    )
                )
            else:
                terms = catalog_skill_terms(part)
        if qa:
            terms.update(testing_platforms(part))
        alternatives.append(
            frozenset(
                group[0]
                for term in terms | contextual_terms(part)
                for group in CV_SKILL_ALIASES.get(term, ((term,),))
            )
        )
    return tuple(dict.fromkeys(option for option in alternatives if option))


def required_skills(lines, literal_skills, exact_terms, *, preferred=False, qa=False):
    requirements = {}
    for line in lines:
        clean = PREFERRED_SUFFIX.sub("", PREFERRED_PREFIX.sub("", line))
        if DENIAL.search(clean) or numeric_experience(clean):
            continue
        items = skill_list_items(clean) if preferred else ()
        is_list = len(items) > 2 and all(literal_skill_terms(item) for item in items)
        options = contextual_options(clean) or skill_options(
            clean, explicit=line in literal_skills or is_list, exact_terms=exact_terms, qa=qa
        )
        if equivalent := equivalent_tools(SKILL_DECLARATION.sub("", clean)):
            options = tuple(frozenset({name}) for name in equivalent[1])
        label, separator, stack = clean.partition(":")
        if separator and (language := normalize_skill(label)) in STACK_LANGUAGES:
            language_term = "golang" if language == "go" else language
            stack_options = skill_options(stack) or (frozenset(),)
            options = tuple(
                (option - GENERIC_AUTOMATION) | {language_term} for option in stack_options
            )
        if options:
            requirements[line] = (
                (options,)
                if len(options) > 1
                else tuple((frozenset({term}),) for term in sorted(options[0]))
            )
    return requirements


def matched_group(group, skills, preferred_tool=""):
    score, _, matches = max(
        (
            Fraction(len(option & skills.keys()), len(option)),
            preferred_tool in option,
            tuple(sorted(option & skills.keys())),
        )
        for option in group
    )
    return score, matches


def skill_requirement(line, groups, cv, optional):
    equivalent = equivalent_tools(SKILL_DECLARATION.sub("", PREFERRED_PREFIX.sub("", line)))
    requested_tool = equivalent[0] if equivalent else ""
    matches = [matched_group(group, cv.skills, requested_tool) for group in groups]
    terms = distinct(term for _, terms in matches for term in terms)
    quotes = distinct(quote for term in terms for quote in cv.skills[term])
    result: SkillRequirement = {
        "requirement": line,
        "status": (
            "met"
            if all(value == 1 for value, _ in matches)
            else "partial"
            if terms
            else "unconfirmed"
        ),
        "cv": [display_quote(quote) for quote in quotes[:12]],
    }
    if optional:
        result["optional"] = True
    reasons = distinct(cv.inferred.get(term, CONTEXT_REASONS.get(term, "")) for term in terms)
    if requested_tool and terms and requested_tool not in terms:
        reasons.append("Учтён аналог, разрешённый в объявлении.")
    if any(term in cv.inferred for term in terms):
        reasons.insert(0, "Вывод по опыту из CV.")
    if reasons:
        result["explanation"] = " ".join(reasons)
    return result


def skills_block(required, optional, duties, mandatory, literal_skills, cv, *, qa):
    primary = required_skills(required, literal_skills, cv.skills, qa=qa)
    preferred = required_skills(optional, literal_skills, cv.skills, preferred=True, qa=qa)
    work = required_skills(duties, (), (), qa=qa) if not primary else {}
    assessed = primary or work or preferred
    if not assessed:
        return block("skills", None, [], [], "Не удалось выделить навыки для сравнения.")
    vacancy = list(assessed)
    if primary or work:
        vacancy.extend(f"Желательно · {value}" for value in preferred)
    details = [
        skill_requirement(line, groups, cv, line in preferred and line not in primary)
        for line, groups in (assessed | preferred).items()
    ]
    mandatory_groups = required_skills(mandatory, literal_skills, cv.skills, qa=qa)
    if not cv.evidence:
        result = block(
            "skills",
            None,
            [],
            vacancy,
            "Нет подтверждённых фактов CV для сравнения.",
            "unconfirmed" if mandatory_groups else None,
        )
        result["skill_requirements"] = details
        return result
    groups = dict.fromkeys(frozenset(group) for options in assessed.values() for group in options)
    matches = [matched_group(group, cv.skills) for group in groups]
    matched = sum((value for value, _ in matches), Fraction())
    score = points(10 * matched / len(groups))
    complete = sum(value == 1 for value, _ in matches)
    basis = (
        "обязательных"
        if mandatory_groups and primary
        else ("из задач" if work else "желательных" if preferred and not primary else "из описания")
    )
    explanation = f"Полностью подтверждено {complete} из {len(groups)} групп навыков ({basis})."
    if matched != complete:
        explanation += f" С учётом частичных совпадений зачтено {float(matched):.2f} групп."
    required_status = combine_required(
        "met" if matched_group(group, cv.skills)[0] == 1 else "unconfirmed"
        for options in mandatory_groups.values()
        for group in options
    )
    witnesses = (quote for _, terms in matches for term in terms for quote in cv.skills[term])
    result = block("skills", score, witnesses, vacancy, explanation, required_status)
    result["skill_requirements"] = details
    return result


def numeric_experience(line):
    if DENIAL.search(line) or not (
        EXPERIENCE_CONTEXT.search(line)
        or YEARS_AS_ROLE.search(line)
        or YEARS_WITHIN_FIELD.search(line)
    ):
        return None
    if match := EXPERIENCE_NUMBER.search(line):
        quantity = Fraction(Decimal(match["years"].replace(",", ".")))
        return quantity if quantity > 0 else None
    return None


def declared_experience_minimum(line: str) -> bool:
    return bool(TENURE_MINIMUM.search(line) and numeric_experience(line))


def tenure_clauses(value):
    if len(EXPERIENCE_NUMBER.findall(value)) > 1:
        clauses = TENURE_CLAUSE_BREAK.split(value)
        if all(EXPERIENCE_NUMBER.search(clause) for clause in clauses):
            return clauses
    return [value]


def experience_scope(value, targets=()):
    terms = set().union(*skill_options(value))
    match = (
        EXPERIENCE_SCOPE.search(value)
        or YEARS_AS_ROLE.search(value)
        or YEARS_WITHIN_FIELD.search(value)
        or YEARS_IN_FIELD.search(value)
    )
    if match is None:
        roles = {ROLE_ALIASES[item[0]] for item in ROLE_TERMS.finditer(normalize_skill(value))}
        return terms | roles
    subject = normalize_skill(match["scope"])
    core = SCOPE_QUALIFIERS.sub("", subject)
    for phrase in distinct((subject, core, SCOPE_QUALIFIER_SUFFIX.sub("", core))):
        if topic := EXPERIENCE_TOPIC_ALIASES.get(phrase):
            return {topic}
        name, _ = role_name_and_level(phrase)
        if name in ROLE_FAMILIES or name in targets:
            return {name}
    return terms or ({core} if core else set())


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


def role_for_period(evidence, index, match, targets):
    entry = evidence[index]
    before = entry.text[: match.start()].strip(" ·,|–—-:")
    after = entry.text[match.end() :].strip(" ·,|–—-:.")
    for value in distinct((before, after)):
        inline = Evidence(value, "body", entry.section)
        if role_quotes(inline, targets):
            return inline
    if not (before or after) and index and evidence[index - 1].section == entry.section:
        preceding = evidence[index - 1]
        if not EMPLOYMENT_PERIOD.search(preceding.text) and role_quotes(preceding, targets):
            return preceding
    if index + 1 < len(evidence):
        following = evidence[index + 1]
        if (
            following.kind in {"role", "body"}
            and following.section == entry.section
            and not EMPLOYMENT_PERIOD.search(following.text)
            and role_quotes(following, targets)
        ):
            return following
    if before or after:
        return Evidence(before or after, entry.kind, entry.section)
    return entry


def experience_periods(evidence, options, scope, today):
    periods, quotes = [], []
    present = today.year * 12 + today.month - 1
    names = {option.name for option in options} | scope
    for index, line in enumerate(evidence):
        if line.section and not EXPERIENCE_SECTION.fullmatch(line.section):
            continue
        match = EMPLOYMENT_PERIOD.search(line.text)
        if not match:
            continue
        role_line = role_for_period(evidence, index, match, names)
        roles = role_quotes(role_line, names)
        if scope:
            credited = {role.name for role in roles}
            if roles or CV_OWNED_WORK.match(line.text):
                credited.update(set().union(*skill_options(role_line.text)))
            if any(ROLE_FAMILIES.get(role.name) == "qa" for role in roles):
                credited.add(QA_GENERAL_EXPERIENCE)
            if QA_AUTOMATION_ROLE in credited or automation_work(line.text):
                credited.add("test automation")
            if not scope <= credited:
                continue
        elif not any(
            role.name == target.name
            if target.name == QA_AUTOMATION_ROLE
            else compare_roles(role, target)[0] != 1
            for role in roles
            for target in options
        ):
            continue
        start = month_position(match["start"], start=True)
        end_text = match["end"]
        end = min(month_position(end_text), present) if DATE_PARTS.search(end_text) else present
        if start < end:
            periods.append((start, end))
            quotes.append(line.text)
            if role_line.text not in line.text:
                quotes.append(role_line.text)
    return Fraction(month_count(periods), 12), quotes


def experience_requirements(lines, targets):
    requirements = {}
    qa_target = any(ROLE_FAMILIES.get(target) == "qa" for target in targets)
    for line in lines:
        for clause in tenure_clauses(line):
            amount = numeric_experience(clause)
            if amount is None:
                continue
            subjects = experience_scope(clause, targets)
            if not subjects and qa_target and GENERAL_TENURE.search(clause):
                subjects = {QA_GENERAL_EXPERIENCE}
            scope = frozenset(subjects)
            current = requirements.get(scope)
            if current is None or amount > current[0]:
                requirements[scope] = (amount, clause)
    return requirements


def unscoped_experience_matches(item, targets):
    scope = experience_scope(item, targets)
    if targets == {QA_AUTOMATION_ROLE}:
        return bool({QA_AUTOMATION_ROLE, "test automation"} & scope)
    return not scope or bool(
        targets & scope
        or QA_GENERAL_EXPERIENCE in scope
        and any(ROLE_FAMILIES.get(target) == "qa" for target in targets)
    )


def experience_claims(evidence, targets, scope):
    return (
        (years, clause)
        for item in evidence
        if not CV_EDUCATION.match(item.section)
        for clause in tenure_clauses(item.text)
        if not CANDIDATE_SKILL_NON_EVIDENCE.search(clause)
        and (years := numeric_experience(clause))
        and (
            scope <= experience_scope(clause, targets | scope)
            if scope
            else unscoped_experience_matches(clause, targets)
        )
    )


def experience_without_minimum(evidence, options, targets, today):
    qa_target = any(ROLE_FAMILIES.get(target) == "qa" for target in targets)
    scope = {QA_GENERAL_EXPERIENCE} if qa_target else set()
    _, dates = experience_periods(evidence, options, scope, today)
    claim_targets = targets | ({QA_GENERAL_EXPERIENCE, "test automation"} if qa_target else set())
    _, quote = max(experience_claims(evidence, claim_targets, set()), default=(Fraction(), ""))
    return block(
        "experience",
        None,
        [quote, *dates],
        [],
        "В вакансии не указан измеримый минимальный стаж.",
    )


def experience_block(required, optional, mandatory, evidence, options, today):
    targets = {option.name for option in options}
    mandatory_requirements = experience_requirements(mandatory, targets)
    requirements = {
        **experience_requirements(required, targets),
        **mandatory_requirements,
    } or experience_requirements(optional, targets)
    vacancy = [line for _, line in requirements.values()]
    if not requirements:
        return experience_without_minimum(evidence, options, targets, today)
    scores, cv, statuses = [], [], []
    for scope, (needed, _) in requirements.items():
        dated, date_quotes = experience_periods(evidence, options, scope, today)
        claimed, quote = max(experience_claims(evidence, targets, scope), default=(Fraction(), ""))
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
    if LANGUAGE_CONTEXT.search(value):
        return {
            name.lastgroup: levels[level[1].casefold()]
            for name in LANGUAGES.finditer(value)
            if (level := CEFR_AFTER_LANGUAGE.match(value, name.end()))
        }
    found = {}
    prefixes = []
    for part in LANGUAGE_GROUP_SPLIT.split(value):
        names = list(LANGUAGES.finditer(part))
        if not names:
            prefixes.append(part)
            continue
        boundaries = [0, *(name.start() for name in names[1:]), len(part)]
        for index, name in enumerate(names):
            level = LEVELS.search(part[boundaries[index] : boundaries[index + 1]])
            if not level and not index and prefixes:
                prefix = " ".join((*prefixes, part[: name.start()]))
                level = LANGUAGE_LEVEL_PREFIX.search(prefix)
            found[name.lastgroup] = levels[level.lastgroup] if level else None
        prefixes.clear()
    return found


def candidate_languages(evidence):
    found = {}
    for item in evidence:
        if DENIAL.search(item.text):
            continue
        names = language_levels(item.text)
        for code, level in names.items():
            if (
                level is None
                and not LANGUAGE_SECTION.match(item.section)
                and not LANGUAGE_DECLARATION.fullmatch(item.text.strip(".: "))
                and not INLINE_LANGUAGE_LIST.match(item.text)
            ):
                continue
            if code not in found or (level or 0) > (found[code][0] or 0):
                found[code] = (level, item.text)
    return found


def language_requirements(lines):
    groups = {}
    for line in lines:
        if DENIAL.search(line):
            continue
        if not (
            LEVELS.search(line)
            or REQUIRED_WORDS.search(line)
            or OPTIONAL_WORDS.search(line)
            or LANGUAGE_CONTEXT_WORD.search(line)
            or team_language_declarations(line.casefold())
            or all(
                LANGUAGE_DECLARATION.fullmatch(part.strip(".: "))
                for part in ALTERNATIVE.split(line)
            )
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


def candidate_test_platforms(quote):
    names = EXPLICIT_SKILLS.sub("", quote)
    if label := CV_TEST_PLATFORM_LABEL.match(names):
        names = names[label.end() :]
    elif not (CV_OWNED_WORK.match(quote) and CV_TEST_ACTIVITY.search(quote)):
        return set()
    normalized = normalize_skill(names)
    return {term for term, platform in CV_TEST_PLATFORMS.items() if platform.search(normalized)}


def candidate_skill_options(line, quote):
    if CV_PROFILE_SKILLS.match(quote) or CV_PROFILE_SKILLS_HEADER.fullmatch(line.section):
        names = SKILL_CATEGORY.sub("", CV_PROFILE_SKILLS.sub("", quote))
        return skill_options(names, explicit=True)
    if SKILL_DECLARATION.match(quote):
        return skill_options(quote)
    if use := CV_SKILL_VERB.match(quote):
        tools = SKILL_USAGE_PURPOSE.split(quote[use.end() :], maxsplit=1)[0]
        return skill_options(tools, explicit=True)
    if CV_OWNED_WORK.match(quote):
        options = skill_options(quote)
        usage = CV_SKILL_USAGE.search(quote)
        instruments = skill_options(usage["skills"], explicit=True) if usage else ()
        options += instruments
        if GO_USAGE.search(quote):
            options += (frozenset({"golang"}),)
        ambiguous = {term for term, usage in OWNED_TOOL_USAGE.items() if not usage.search(quote)}
        if CV_TESTED_SYSTEM.match(quote):
            ambiguous.update(STACK_LANGUAGES.difference(*instruments))
        return tuple(option - ambiguous for option in options)
    if CV_PROFILE_SUMMARY.fullmatch(line.section) and CV_SUMMARY_EXPERIENCE.search(quote):
        return skill_options(quote)
    names = literal_skill_terms(quote)
    if names and (names <= SKILL_TERMS or CV_STANDALONE_TOOL.fullmatch(quote)):
        return skill_options(quote, explicit=True)
    return ()


def skill_evidence(skills, *terms):
    return distinct(quote for term in terms for quote in skills.get(term, ()))


def add_qa_lead_competencies(skills, evidence, inferred):
    def credit(term, quotes):
        if term not in skills:
            inferred[term] = "Учтены руководство QA и подтверждённая практика тестирования."
        skills.setdefault(term, []).extend(quotes)

    leaders = [
        line.text
        for line in evidence
        if any(
            ROLE_FAMILIES.get(role.name) == "qa" and (role.level or 0) >= SENIORITY["lead"]
            for role in role_quotes(line, set())
        )
    ]
    manual = skill_evidence(skills, "manual testing", "exploratory testing", "functional testing")
    if leaders and manual:
        practice = skill_evidence(skills, QA_PROCESSES, "test strategy", "test plans")
        if not practice:
            years, periods = experience_periods(
                evidence, (), {QA_GENERAL_EXPERIENCE}, utcnow().date()
            )
            if years >= 3:
                practice = periods
        if practice:
            credit(QA_PROCESSES, [practice[0], leaders[0]])
            credit(TEST_METHODS, [practice[0], manual[0]])
            credit(TEST_DESIGN, [practice[0], manual[0], leaders[0]])


def prepare_cv_match(facts: Sequence[Mapping]) -> PreparedCv:
    evidence = candidate_evidence(facts)
    skill_quotes = []
    skills = {}
    for line in evidence:
        if line.kind in {"role", "entry"} or CV_EDUCATION.match(line.section):
            continue
        for clause in CANDIDATE_SKILL_BOUNDARY.split(line.text):
            quote = clause.strip()
            if not quote or DENIAL.search(quote) or CANDIDATE_SKILL_NON_EVIDENCE.search(quote):
                continue
            skill_quotes.append(quote)
            terms = candidate_test_platforms(quote).union(*candidate_skill_options(line, quote))
            owned = CV_OWNED_WORK.match(quote) is not None
            if owned and QA_FUNCTION.search(normalize_skill(quote)):
                terms.add(QA_PROCESSES)
            if automation_work(quote):
                terms.add(AUTOMATION_DELIVERY)
            for tools, family, advanced in (
                (ISSUE_TRACKERS, ISSUE_TRACKING, ADVANCED_ISSUE_TRACKING),
                (TEST_MANAGERS, TEST_MANAGEMENT, ADVANCED_TEST_MANAGEMENT),
            ):
                if used := terms & tools:
                    terms.add(family)
                    if (owned or CV_SKILL_VERB.match(quote)) and advanced_tracker_work(quote, used):
                        terms.add(advanced)
            for term in terms:
                skills.setdefault(term, []).append(quote)
    competencies = infer_competencies(skills)
    skills.update({term: list(proof.quotes) for term, proof in competencies.items()})
    inferred = {term: proof.explanation for term, proof in competencies.items()}
    add_qa_lead_competencies(skills, evidence, inferred)
    return PreparedCv(evidence, skills, skill_quotes, candidate_languages(evidence), inferred)


def unchecked_requirements(mandatory, literal_skills, exact_terms, *, qa):
    return [
        line
        for line in mandatory
        if UNSUPPORTED_REQUIREMENT.search(line)
        or not (
            numeric_experience(line)
            or required_skills([line], literal_skills, exact_terms, qa=qa)
            or language_requirements([line])
        )
    ]


def assess_cv_match(
    title: str,
    description: str,
    cv: PreparedCv,
    *,
    day: date | None = None,
    target_roles: Sequence[str] = (),
) -> MatchAssessment:
    description, literal_skills = vacancy_assessment_text(description[:20_000])
    required, optional, duties, mandatory = vacancy_lines(description)
    variants = vacancy_role_variants(title)
    selected = preferred_role(variants, target_roles)
    options = [selected] if selected is not None else variants
    qa = any(ROLE_FAMILIES.get(role.name) == "qa" for role in options)
    unchecked = unchecked_requirements(mandatory, literal_skills, cv.skills, qa=qa)
    required, optional, mandatory = (
        [line for line in items if not UNSUPPORTED_REQUIREMENT.search(line)]
        for items in (required, optional, mandatory)
    )
    blocks = [
        role_block(title, cv, options, selected),
        experience_block(
            required, optional, mandatory, cv.evidence, options, day or utcnow().date()
        ),
        skills_block(required, optional, duties, mandatory, literal_skills, cv, qa=qa),
        languages_block(description, required, optional, mandatory, cv.languages),
    ]
    scores = [item["score"] for item in blocks if item["score"] is not None]
    return {
        "score": points(Fraction(sum(scores), len(scores)))
        if any(item["score"] is not None for item in blocks[1:])
        else None,
        "blocks": blocks,
        "unchecked_requirements": unchecked,
        "target_role": selected.text if selected is not None else None,
    }
