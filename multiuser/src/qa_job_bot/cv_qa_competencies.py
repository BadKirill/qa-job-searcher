from qa_job_bot.cv_competency import Competency, EvidenceRule
from qa_job_bot.cv_skill_context import QA_PROCESSES, RELEASE_READINESS, TEST_DESIGN, TEST_METHODS

HTTP_API_CLIENTS = ("postman", "insomnia", "bruno")
API_TEST_PRACTICES = (
    "rest api testing",
    "api contract testing",
    "api authentication testing",
    "api authorization testing",
    "api pagination testing",
    "api error handling testing",
    "api integration testing",
    "api test automation",
)
TESTING_PRACTICES = (
    "functional testing",
    "regression testing",
    "exploratory testing",
    "integration testing",
    "system testing",
    "end to end testing",
    "acceptance testing",
    "risk based testing",
)
TEST_DESIGN_PRACTICES = (
    "test cases",
    "test scenarios",
    "equivalence partitioning",
    "boundary value analysis",
    "decision tables",
    "state transition testing",
    "pairwise testing",
    "combinatorial testing",
)

QA_COMPETENCIES: tuple[Competency, ...] = (
    Competency(
        name="api",
        aliases=(
            "application programming interface",
            "application programming interfaces",
            "программный интерфейс приложения",
            "программными интерфейсами приложений",
            "програмний інтерфейс застосунку",
            "програмними інтерфейсами застосунків",
        ),
        evidence=(
            EvidenceRule(
                (
                    "api testing",
                    "rest api",
                    "swagger",
                    "openapi",
                    "http rest",
                    *HTTP_API_CLIENTS,
                    *API_TEST_PRACTICES,
                )
            ),
        ),
        explanation="Опыт с API подтверждают указанные инструменты и практики работы с API.",
    ),
    Competency(
        name="http",
        aliases=(
            "hypertext transfer protocol",
            "http protocol",
            "протокол http",
            "протокола http",
            "протоколом http",
            "протоколу http",
        ),
        evidence=(
            EvidenceRule(
                (
                    *HTTP_API_CLIENTS,
                    "http rest",
                    "http 1 1",
                    "http 2",
                    "http 3",
                    "http internals",
                    "rest api testing",
                    "http debugging",
                    "http status code validation",
                )
            ),
        ),
        explanation="Практика работы с HTTP следует из указанных инструментов и задач.",
    ),
    Competency(
        name="api testing",
        aliases=(),
        evidence=(EvidenceRule(API_TEST_PRACTICES),),
        explanation="Общее тестирование API подтверждают указанные проверки API.",
    ),
    Competency(
        name=TEST_METHODS,
        aliases=(
            "testing theory",
            "test theory",
            "theory of testing",
            "software testing theory",
            "qa methodologies",
            "теория тестирования",
            "теории тестирования",
            "теорія тестування",
            "теорії тестування",
        ),
        evidence=(
            EvidenceRule(TESTING_PRACTICES, minimum=3),
            EvidenceRule(("test strategy",)),
        ),
        explanation="Знание теории следует из тестовой стратегии или разных видов проверок.",
    ),
    Competency(
        name=TEST_DESIGN,
        aliases=(
            "test design techniques",
            "software test design",
            "техники тест-дизайна",
            "техник тест-дизайна",
            "проектирование тестов",
            "проектирования тестов",
            "техніки тест-дизайну",
            "проєктування тестів",
        ),
        evidence=(
            EvidenceRule(TEST_DESIGN_PRACTICES),
            EvidenceRule(TESTING_PRACTICES, minimum=3),
        ),
        explanation="Тест-дизайн следует из сценариев, техник или разных видов проверок.",
    ),
    Competency(
        name=QA_PROCESSES,
        aliases=(
            "quality assurance workflow",
            "qa process management",
            "процессы контроля качества",
            "процессы обеспечения качества",
            "процеси забезпечення якості",
        ),
        evidence=(
            EvidenceRule(
                ("test strategy", "test plans", "test documentation", "defect triage"),
                minimum=2,
            ),
        ),
        explanation="Учтена работа с планированием, документацией и разбором дефектов.",
    ),
    Competency(
        name="client server",
        aliases=(
            "client-server architecture",
            "client-server interactions",
            "клиент-серверная архитектура",
            "клиент-серверной архитектуры",
            "клієнт-серверна архітектура",
            "клієнт-серверної архітектури",
        ),
        evidence=(
            EvidenceRule(("api testing", "web testing"), minimum=2),
            EvidenceRule(("api testing", "mobile testing"), minimum=2),
            EvidenceRule(("rest api testing", "web testing"), minimum=2),
            EvidenceRule(("rest api testing", "mobile testing"), minimum=2),
        ),
        explanation="Учтён опыт проверки API и клиентских приложений.",
    ),
    Competency(
        name="web testing",
        aliases=(),
        evidence=(EvidenceRule(("cross browser testing", "cookie and session testing")),),
        explanation="Тестирование Web подтверждают конкретные браузерные проверки.",
    ),
    Competency(
        name="mobile testing",
        aliases=(),
        evidence=(EvidenceRule(("ios testing", "android testing", "mobile crash log analysis")),),
        explanation="Общий опыт Mobile подтверждают указанные проверки мобильных приложений.",
    ),
    Competency(
        name=RELEASE_READINESS,
        aliases=(
            "release readiness assessment",
            "release go/no-go",
            "оценка готовности к выпуску",
            "оценка готовности релиза",
            "оцінка готовності до випуску",
            "оцінка готовності релізу",
        ),
        evidence=(
            EvidenceRule(("release coordination", "test summary reports"), minimum=2),
            EvidenceRule(("release management", "risk based testing"), minimum=2),
        ),
        explanation="Оценку готовности к релизу поддерживают опыт выпуска и результаты проверок.",
    ),
    Competency(
        name="defect management",
        aliases=(
            "defect lifecycle management",
            "bug lifecycle management",
            "управление дефектами",
            "работа с дефектами",
            "керування дефектами",
            "робота з дефектами",
        ),
        evidence=(EvidenceRule(("bug reporting", "defect triage"), minimum=2),),
        explanation="Обращение с дефектами подтверждают их описание и разбор.",
    ),
)
