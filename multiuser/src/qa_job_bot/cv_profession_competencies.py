from qa_job_bot.cv_competency import Competency, EvidenceRule

PROFESSION_COMPETENCIES: tuple[Competency, ...] = (
    Competency(
        "frontend development",
        (
            "browser application development",
            "разработка веб интерфейсов",
            "разработки веб интерфейсов",
            "розробка вебінтерфейсів",
        ),
        (
            EvidenceRule(("html", "css", "react", "vue.js", "angular", "svelte"), 3),
            EvidenceRule(
                ("single page applications", "server side rendering", "web components"), 2
            ),
        ),
        "Учтены подтверждённые технологии и практики разработки веб-интерфейсов.",
    ),
    Competency(
        "backend development",
        (
            "server side development",
            "разработка серверной части",
            "разработки серверной части",
            "розробка серверної частини",
        ),
        (
            EvidenceRule(("api design", "microservices", "database query optimization"), 2),
            EvidenceRule(
                ("spring boot", "fastapi", "nestjs", "django", "express.js", "asp.net core"), 2
            ),
        ),
        "Учтён подтверждённый опыт с серверными фреймворками или проектированием серверной части.",
    ),
    Competency(
        "full stack development",
        ("client and server development", "разработка клиентской и серверной частей"),
        (EvidenceRule(("frontend development", "backend development"), 2),),
        "Подтверждена разработка и клиентской, и серверной частей приложения.",
    ),
    Competency(
        "ios app development",
        ("разработка приложений для ios", "розробка застосунків для ios"),
        (EvidenceRule(("uikit", "swiftui", "core data", "app store connect"), 2),),
        "Учтён подтверждённый опыт с несколькими инструментами разработки приложений для iOS.",
    ),
    Competency(
        "android app development",
        ("разработка приложений для android", "розробка застосунків для android"),
        (
            EvidenceRule(
                ("android sdk", "android jetpack", "jetpack compose", "google play console"), 2
            ),
        ),
        "Учтён подтверждённый опыт с несколькими инструментами разработки приложений для Android.",
    ),
    Competency(
        "cross platform mobile development",
        ("разработка приложений для нескольких мобильных платформ", "мультиплатформна розробка"),
        (
            EvidenceRule(("react native", "flutter", "kotlin multiplatform", "expo sdk"), 2),
            EvidenceRule(("react native", "native module integration"), 2),
        ),
        "Учтены подтверждённые технологии разработки приложений для нескольких мобильных платформ.",
    ),
    Competency(
        "user research",
        (
            "conducting user research",
            "проведение исследований пользователей",
            "пользовательских исследований",
            "дослідження потреб користувачів",
        ),
        (
            EvidenceRule(("user interviews", "card sorting", "tree testing")),
            EvidenceRule(("participant recruitment", "research synthesis", "survey design"), 2),
        ),
        "Учтены подтверждённые методы исследования пользовательского опыта.",
    ),
    Competency(
        "design systems",
        (
            "design system work",
            "работа с дизайн системами",
            "дизайн системами",
            "робота з дизайн системами",
        ),
        (
            EvidenceRule(("design system governance", "design system documentation")),
            EvidenceRule(("design tokens", "component libraries"), 2),
        ),
        "Учтена работа с компонентами, токенами, правилами или документацией дизайн-систем.",
    ),
    Competency(
        "product design",
        ("дизайн цифрового продукта", "дизайн цифрового продукту"),
        (
            EvidenceRule(("product discovery", "interaction design", "prototyping"), 3),
            EvidenceRule(("product discovery", "ux design", "ui design"), 3),
        ),
        "Учтены подтверждённые исследования продукта и проектирование интерфейсов.",
    ),
    Competency(
        "product management",
        ("управление цифровым продуктом", "управления продуктом", "управління цифровим продуктом"),
        (
            EvidenceRule(
                (
                    "product strategy",
                    "product roadmap",
                    "product prioritization",
                    "product backlog management",
                    "product metrics",
                ),
                3,
            ),
        ),
        "Учтены подтверждённые практики продуктовой стратегии, планирования и приоритизации.",
    ),
    Competency(
        "project management",
        ("управление проектной работой", "управления проектами", "керування проєктами"),
        (
            EvidenceRule(
                (
                    "project planning",
                    "scope management",
                    "resource planning",
                    "project budgeting",
                    "project risk management",
                    "critical path analysis",
                ),
                3,
            ),
        ),
        "Учтены подтверждённые практики планирования и контроля проектов.",
    ),
    Competency(
        "agile delivery",
        ("итеративная поставка", "ітеративна розробка та постачання"),
        (
            EvidenceRule(
                (
                    "scrum facilitation",
                    "retrospective facilitation",
                    "sprint planning",
                    "backlog refinement",
                    "delivery metrics",
                ),
                2,
            ),
        ),
        "Учтены подтверждённые практики планирования и проведения итераций.",
    ),
    Competency(
        "data analysis",
        (
            "analysis of data",
            "analyzing datasets",
            "анализ данных",
            "анализа данных",
            "аналитика данных",
            "аналіз даних",
        ),
        (
            EvidenceRule(("exploratory data analysis", "ad hoc analysis")),
            EvidenceRule(
                ("sql", "excel", "data visualization", "cohort analysis", "dashboard development"),
                3,
            ),
        ),
        "Учтён подтверждённый опыт анализа данных или сочетание работы с данными и визуализацией.",
    ),
    Competency(
        "product analytics",
        ("анализ поведения пользователей продукта", "аналіз поведінки користувачів продукту"),
        (
            EvidenceRule(
                ("cohort analysis", "funnel analysis", "retention analysis", "event tracking"), 2
            ),
        ),
        "Учтены подтверждённые методы анализа поведения пользователей и метрик продукта.",
    ),
    Competency(
        "business intelligence",
        ("business intelligence reporting", "бизнес аналитика bi", "бізнес аналітика bi"),
        (
            EvidenceRule(("dashboard development", "data warehousing"), 2),
            EvidenceRule(("dashboard development", "dimensional modeling"), 2),
        ),
        "Учтены подтверждённые задачи подготовки данных и аналитической отчётности.",
    ),
    Competency(
        "data pipelines",
        ("data pipeline development", "разработка пайплайнов данных", "розробка конвеєрів даних"),
        (
            EvidenceRule(("etl", "elt")),
            EvidenceRule(("apache airflow", "dbt", "data orchestration", "stream processing"), 2),
        ),
        "Учтены подтверждённые процессы переноса, преобразования и обработки данных.",
    ),
    Competency(
        "machine learning",
        ("applied machine learning", "прикладное машинное обучение", "прикладне машинне навчання"),
        (
            EvidenceRule(("deep learning",)),
            EvidenceRule(
                (
                    "feature engineering",
                    "model deployment",
                    "model monitoring",
                    "model fine tuning",
                ),
                3,
            ),
        ),
        "Учтены подтверждённые практики машинного обучения и работы с моделями.",
    ),
    Competency(
        "infrastructure as code",
        ("iac", "управление инфраструктурой через код", "керування інфраструктурою через код"),
        (EvidenceRule(("terraform", "opentofu")),),
        "Учтён подтверждённый инструмент управления инфраструктурой как кодом.",
    ),
    Competency(
        "container orchestration",
        (
            "orchestrating containers",
            "контейнерная оркестрация",
            "оркестрация контейнеров",
            "оркестрации контейнеров",
            "оркестрація контейнерів",
        ),
        (EvidenceRule(("kubernetes",)),),
        "Учтён подтверждённый инструмент оркестрации контейнеров.",
    ),
    Competency(
        "observability",
        ("service observability", "наблюдаемость сервисов", "спостережуваність сервісів"),
        (EvidenceRule(("prometheus", "grafana", "opentelemetry"), 2),),
        "Учтены подтверждённые инструменты сбора и анализа телеметрии.",
    ),
    Competency(
        "security operations",
        (
            "soc operations",
            "операции информационной безопасности",
            "операції інформаційної безпеки",
        ),
        (
            EvidenceRule(
                ("security monitoring", "threat detection", "incident response", "siem"), 2
            ),
        ),
        "Учтены подтверждённые практики мониторинга безопасности и реагирования на инциденты.",
    ),
    Competency(
        "technical support",
        ("it user support", "поддержка пользователей it", "підтримка користувачів it"),
        (EvidenceRule(("service desk operations",)),),
        "Учтён подтверждённый опыт работы с обращениями пользователей в службе поддержки.",
    ),
    Competency(
        "requirements analysis",
        ("analyzing requirements", "проектирование требований", "опрацювання вимог"),
        (
            EvidenceRule(
                (
                    "requirements elicitation",
                    "acceptance criteria",
                    "functional specifications",
                    "gap analysis",
                    "integration requirements",
                ),
                2,
            ),
        ),
        "Учтены подтверждённые практики сбора, анализа и описания требований.",
    ),
    Competency(
        "technical writing",
        ("writing technical documentation", "создание технической документации"),
        (
            EvidenceRule(("api documentation",)),
            EvidenceRule(
                ("developer tutorials", "documentation information architecture", "release notes"),
                2,
            ),
        ),
        "Учтена подтверждённая работа над технической документацией.",
    ),
    Competency(
        "game development",
        ("video game development", "разработка видеоигр", "розробка відеоігор"),
        (
            EvidenceRule(
                ("gameplay programming", "level design", "game physics", "multiplayer networking"),
                2,
            ),
        ),
        "Учтены подтверждённые практики разработки игрового процесса и механик игр.",
    ),
    Competency(
        "embedded development",
        ("embedded software engineering", "разработка встроенного по", "розробка вбудованого по"),
        (
            EvidenceRule(
                (
                    "firmware development",
                    "bare metal programming",
                    "microcontroller programming",
                    "device drivers",
                    "board bring up",
                ),
                2,
            ),
        ),
        "Учтены подтверждённые практики разработки ПО на уровне устройств.",
    ),
    Competency(
        "technical presales",
        ("technical pre sales", "техническая поддержка продаж", "технічна підтримка продажів"),
        (
            EvidenceRule(
                (
                    "technical product demonstrations",
                    "proof of concept development",
                    "technical discovery workshops",
                    "requests for proposal",
                ),
                3,
            ),
        ),
        "Учтены подтверждённые практики технических демонстраций и оценки решений для клиентов.",
    ),
    Competency(
        "data governance",
        ("governance of data", "управление качеством и правилами данных", "урядування даними"),
        (
            EvidenceRule(
                (
                    "data catalog management",
                    "data stewardship",
                    "data classification",
                    "master data management",
                    "data retention policy",
                ),
                2,
            ),
        ),
        "Учтены подтверждённые практики классификации, ведения и контроля жизненного цикла данных.",
    ),
    Competency(
        "data privacy",
        ("защита персональных данных", "захист персональних даних"),
        (EvidenceRule(("data protection impact assessment", "privacy engineering")),),
        "Учтена подтверждённая практика оценки и защиты приватности данных.",
    ),
    Competency(
        "technical recruiting",
        ("recruiting technical talent", "найм it специалистов", "найм it фахівців"),
        (
            EvidenceRule(
                (
                    "it talent sourcing",
                    "technical screening",
                    "technical interview coordination",
                    "candidate pipeline management",
                ),
                2,
            ),
        ),
        "Учтены подтверждённые практики поиска и отбора технических специалистов.",
    ),
)
