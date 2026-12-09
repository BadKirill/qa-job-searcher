import re

from qa_job_bot.qa_skills import normalize_skill

QA_PROCESSES = "qa processes"
TEST_METHODS = "testing methodologies"
TEST_DESIGN = "test design"
AUTOMATION_DELIVERY = "test automation implementation"
AUTOMATION_ARCHITECTURE = "test automation architecture"
RELEASE_READINESS = "release readiness"
ISSUE_TRACKING = "issue tracking"
TEST_MANAGEMENT = "test management tools"
ADVANCED_ISSUE_TRACKING = "advanced issue tracking"
ADVANCED_TEST_MANAGEMENT = "advanced test management tools"

ISSUE_TRACKERS = frozenset({"jira", "linear", "asana", "youtrack", "azure boards", "bugzilla"})
TEST_MANAGERS = frozenset({"qase", "testlodge", "testrail", "zephyr", "xray"})
TRACKER_TERMS = ISSUE_TRACKERS | TEST_MANAGERS
CONTEXT_ALIASES = {
    **{term: term for term in TRACKER_TERMS},
    "unity": "unity game engine",
    "api": "api",
    "client server": "client server",
    "analytics": "analytics",
    "configs": "configs",
    "crash reporting": "crash reporting",
    "crash reporting инструменты": "crash reporting",
    "crash reporting tools": "crash reporting",
    "go": "golang",
    "golang": "golang",
    "testify": "testify",
    "go resty": "go resty",
    "testcontainers go": "testcontainers go",
    "websocket": "websocket",
    "websockets": "websocket",
    "media streams": "media streams",
    "accessibility auditing": "accessibility auditing",
    "аудит доступности": "accessibility auditing",
    "seo technical checks": "technical seo testing",
    "technical seo testing": "technical seo testing",
    "технические seo проверки": "technical seo testing",
}

CONTEXT_PATTERNS = {
    QA_PROCESSES: r"\b(?:qa processes?|quality assurance processes?|qa workflows?|qa процесс\w*|"
    r"процесс\w* тестирован\w*|процес\w* тестуван\w*)\b",
    TEST_METHODS: r"\b(?:(?:qa|testing) methodolog\w*|методологи\w* qa|"
    r"метод(?:ологи|ик)\w* тестирован\w*|метод(?:ологі|ик)\w* тестуван\w*|"
    r"test(?:ing)? theory|theory of testing|теори\w* тестирован\w*|теорі\w* тестуван\w*)\b",
    TEST_DESIGN: r"\b(?:test design|тест дизайн\w*)\b",
    "regression testing": r"\b(?:regression tests?|regression testing|"
    r"регресси\w* тестирован\w*|регресійн\w* тестуван\w*)\b",
    "test automation": r"\b(?:автотест\w*|автоматизированн\w* тестирован\w*|"
    r"автоматизован\w* тестуван\w*)\b",
    AUTOMATION_ARCHITECTURE: r"\b(?:(?:test )?automation architecture|"
    r"архитектур\w* (?:автотест\w*|автоматизаци\w* тестирован\w*)|архітектур\w* автотест\w*)\b",
    "bug reporting": r"\b(?:(?:reported|reporting)(?: and verified)? (?:bugs?|defects?)|"
    r"(?:воспроизводим\w* )?баг репорт\w*|(?:описание|регистраци\w*) дефект\w*)\b",
    RELEASE_READINESS: r"\b(?:release (?:readiness|ownership|gates?)|quality gates?|"
    r"say a build isn t ready|готовност\w* (?:сборк\w*|к релизу|остановить выпуск)|"
    r"сборка (?:еще )?не готова|готовніст\w* до релізу)\b",
    "media streams": r"\b(?:медиапоток\w*|медіапоток\w*)\b",
    "client server": r"\b(?:клиент серверн\w*|клієнт серверн\w*)\b",
    "data transmission protocols": r"\b(?:data (?:transfer|transmission) protocols?|"
    r"протокол\w* передачи данных|протокол\w* передавання даних)\b",
}
CONTEXT_PATTERNS = {term: re.compile(pattern) for term, pattern in CONTEXT_PATTERNS.items()}

QA_FUNCTION = re.compile(r"\b(?:qa function|quality assurance function|qa функцию|функцию qa)\b")
TRACKER_FAMILIES = {
    ISSUE_TRACKING: (
        ISSUE_TRACKERS,
        re.compile(
            r"\b(?:bug track\w*|issue track\w*|defect track\w*|task manag\w*|"
            r"баг трекер\w*|багтрекер\w*|таск менеджер\w*|трекер\w* задач)\b"
        ),
    ),
    TEST_MANAGEMENT: (
        TEST_MANAGERS,
        re.compile(
            r"\b(?:test (?:case )?management (?:tools?|systems?)|"
            r"(?:систем\w*|инструмент\w*) управлени\w* тест\w*)\b"
        ),
    ),
}
TRACKER_LEVELS = {
    ISSUE_TRACKING: ADVANCED_ISSUE_TRACKING,
    TEST_MANAGEMENT: ADVANCED_TEST_MANAGEMENT,
}
TRACKER_ADVANCED = re.compile(
    r"\b(?:advanced|administration|administrat\w*|configured|configuration|customiz\w*|"
    r"set up|setting up|setup|integrat\w*|reporting|reports?|"
    r"продвинут\w*|администрир\w*|настро\w*|интеграц\w*|репортинг\w*|отчет\w*)\b"
)
TRACKER_ALTERNATIVES = re.compile(
    r"\b(?:or (?:an? )?(?:equivalent\w*|similar (?:tools?|systems?))|"
    r"(?:или|либо|або) (?:аналог\w*|подобн\w*|подібн\w*))\b"
)
TRACKER_EXAMPLES = re.compile(r"\b(?:such as|for example|e g|например|як от)\b")
TRACKER_USE = re.compile(
    r"\b(?:workflows?|dashboards?|issu(?:es?|e tracking)|defects?|bugs?|test cases?|"
    r"test plans?|test suites?|backlogs?|filters?|automations?|permissions?|"
    r"воркфлоу|дашборд\w*|дефект\w*|задач\w*|баг\w*|тест кейс\w*|фильтр\w*)\b"
)
TRACKER_ACTION = (
    r"(?:configured|configuring|customi[sz]\w*|integrat\w*|administer\w*|set up|"
    r"настро\w*|интегрир\w*|администрир\w*)"
)
AUTOMATION_IMPLEMENTATION = re.compile(
    r"\b(?:implement\w*|introduc\w*|build\w*|develop\w*|roll(?:ed|ing)? out|"
    r"внедрен\w*|внедрять|развити\w*|разработк\w*|впроваджен\w*|розвит\w*)\b"
)
QA_AUTOMATION = re.compile(
    r"\b(?:qa automation|test automation|automated tests?|автотест\w*|"
    r"автоматизаци\w* тестирован\w*|автоматизац\w* тестуван\w*)\b"
)

CONTEXT_REASONS = {
    QA_PROCESSES: "Учтена работа над QA-процессами и стратегией тестирования.",
    TEST_METHODS: "Учтены методы из практики тестирования.",
    TEST_DESIGN: "Учтены практики проектирования тестов.",
    ADVANCED_ISSUE_TRACKING: "Учтены настройка, интеграции или отчётность в трекере задач.",
    ADVANCED_TEST_MANAGEMENT: "Учтена настройка или интеграция системы управления тестами.",
    ISSUE_TRACKING: "Учтён опыт работы с трекером задач и дефектов.",
    TEST_MANAGEMENT: "Учтён опыт работы с системой управления тестами.",
    AUTOMATION_DELIVERY: "Учтена внедрённая или развитая автоматизация тестирования.",
    RELEASE_READINESS: "Учтён опыт ответственности за готовность релизов.",
}

PLATFORM_TESTING = {
    "web": "web testing",
    "mobile": "mobile testing",
    "ios": "ios testing",
    "android": "android testing",
}
PLATFORM_LIST = re.compile(r"(?:(?:web|mobile|ios|android|and|и|та|й)(?:\s+|$))+")
BROWSER_EXPERIENCE = re.compile(
    r"\b(?:browsers? and devices?|реальн\w* браузер\w*|"
    r"браузер\w* (?:на|в) реальн\w*)\b"
)
REAL_DEVICE_EXPERIENCE = re.compile(
    r"\b(?:real devices?|physical devices?|реальн\w* (?:браузер\w* и на )?устройств\w*|"
    r"реальн\w* пристро\w*|device testing across real conditions)\b"
)


def testing_platform_list(value: str) -> frozenset[str]:
    normalized = normalize_skill(value)
    if PLATFORM_LIST.fullmatch(normalized):
        return frozenset(
            PLATFORM_TESTING[term] for term in normalized.split() if term in PLATFORM_TESTING
        )
    return frozenset()


def testing_platforms(value: str) -> set[str]:
    normalized = normalize_skill(value)
    terms = set()
    if BROWSER_EXPERIENCE.search(normalized):
        terms.add("web testing")
    if REAL_DEVICE_EXPERIENCE.search(normalized):
        terms.add("real device testing")
    return terms


def contextual_terms(value: str) -> set[str]:
    normalized = normalize_skill(value)
    terms = {term for term, pattern in CONTEXT_PATTERNS.items() if pattern.search(normalized)}
    if QA_PROCESSES in terms and re.search(r"\bметодологи\w*\b", normalized):
        terms.add(TEST_METHODS)
    return terms


def advanced_tracker_work(quote: str, tools: set[str]) -> bool:
    normalized = normalize_skill(quote)
    return bool(
        TRACKER_ADVANCED.search(normalized)
        and TRACKER_USE.search(normalized)
        or any(
            re.search(rf"\b{TRACKER_ACTION} (?:the )?{re.escape(tool)}\b", normalized)
            for tool in tools
        )
    )


def contextual_options(value: str) -> tuple[frozenset[str], ...] | None:
    normalized = normalize_skill(value)
    if AUTOMATION_IMPLEMENTATION.search(normalized) and QA_AUTOMATION.search(normalized):
        return (frozenset({AUTOMATION_DELIVERY}),)
    explicit_families = {
        family for family, (_, pattern) in TRACKER_FAMILIES.items() if pattern.search(normalized)
    }
    if not explicit_families and not TRACKER_ALTERNATIVES.search(normalized):
        return None
    example_families = {
        family
        for family, (tools, _) in TRACKER_FAMILIES.items()
        if any(re.search(rf"\b{re.escape(tool)}\b", normalized) for tool in tools)
    }
    if example_families and not (
        TRACKER_ALTERNATIVES.search(normalized) or TRACKER_EXAMPLES.search(normalized)
    ):
        return None
    if not (families := explicit_families | example_families):
        return None
    advanced = TRACKER_ADVANCED.search(normalized)
    if len(explicit_families) > 1:
        return (
            frozenset(
                TRACKER_LEVELS[family] if advanced else family for family in explicit_families
            ),
        )
    return tuple(
        frozenset({TRACKER_LEVELS[family] if advanced else family}) for family in sorted(families)
    )
