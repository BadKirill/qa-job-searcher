import pytest

from qa_job_bot.cv_match import assess_cv_match, prepare_cv_match


def assess_requirements(requirements, facts):
    cv = prepare_cv_match([fact if isinstance(fact, dict) else {"text": fact} for fact in facts])
    result = assess_cv_match("Specialist", "Requirements:\n" + "\n".join(requirements), cv)
    return next(block for block in result["blocks"] if block["key"] == "skills")


@pytest.mark.parametrize(
    ("requirement", "facts"),
    [
        ("Frontend development", ["Skills: React, HTML, CSS"]),
        (
            "Опыт разработки серверной части",
            ["Created API design guidelines.", "Implemented microservices."],
        ),
        ("Full-stack development", ["Skills: Frontend development, Backend development"]),
        ("Розробка застосунків для iOS", ["Skills: SwiftUI, Core Data"]),
        ("Проведение исследований пользователей", ["Conducted user interviews."]),
        ("Работа с дизайн-системами", ["Skills: Design tokens", "Built component libraries."]),
        (
            "Опыт управления продуктом",
            [
                "Designed product strategy.",
                "Owned product roadmap.",
                "Managed product prioritization.",
            ],
        ),
        ("Project management", ["Skills: Project planning, Scope management, Project budgeting"]),
        ("Аналіз даних", ["Skills: Cohort analysis, SQL, Data visualization"]),
        ("Data pipeline development", ["Skills: Apache Airflow, dbt"]),
        ("Контейнерная оркестрация", ["Configured Kubernetes deployments."]),
        ("Technical writing", ["Created API documentation."]),
        ("Embedded software engineering", ["Skills: Firmware development, Board bring-up"]),
        (
            "Recruiting technical talent",
            ["Skills: IT talent sourcing, Technical interview coordination"],
        ),
    ],
)
def test_profession_competency_uses_confirmed_concrete_work(requirement, facts):
    skills = assess_requirements([requirement], facts)
    assert skills["score"] == 10
    assert skills["required_status"] == "met"
    [item] = skills["skill_requirements"]
    assert item["requirement"] == requirement
    assert item["status"] == "met"
    assert set(item["cv"]) == set(facts)
    assert item["explanation"]


@pytest.mark.parametrize(
    ("requirement", "facts"),
    [
        ("Java", ["Skills: JavaScript, TypeScript"]),
        ("JavaScript", ["Skills: Java, Spring Boot"]),
        ("JavaScript", ["Skills: React, HTML, CSS"]),
        ("Golang", ["Skills: Python, Test automation, Cypress"]),
        ("Figma", ["Skills: Sketch, Prototyping"]),
        ("Terraform", ["Configured OpenTofu modules."]),
        ("Kubernetes", ["Skills: Docker"]),
        ("PostgreSQL", ["Skills: MySQL, SQL"]),
        ("Product design", ["Skills: UI design"]),
        ("Design systems", ["Skills: Figma"]),
        ("Design systems", ["Skills: Design tokens"]),
        ("Project management", ["Skills: Jira, Asana"]),
        ("Product management", [{"kind": "role", "text": "Product Manager"}]),
        (
            "Infrastructure as code",
            [
                "Never administered OpenTofu.",
                "My team used Terraform.",
                {"text": "Skills: Terraform", "confirmed": False},
            ],
        ),
    ],
)
def test_an_associated_skill_or_title_does_not_demonstrate_the_requirement(requirement, facts):
    skills = assess_requirements([requirement], facts)
    assert skills["required_status"] == "unconfirmed"
    [item] = skills["skill_requirements"]
    assert item["status"] == "unconfirmed"
    assert item["cv"] == []


def test_infrastructure_competency_and_named_tool_are_evaluated_separately():
    fact = "Configured OpenTofu modules for preview environments."
    skills = assess_requirements(["Infrastructure as code", "Terraform"], [fact])
    assert skills["score"] == 5
    by_requirement = {row["requirement"]: row for row in skills["skill_requirements"]}
    assert by_requirement["Infrastructure as code"]["status"] == "met"
    assert by_requirement["Infrastructure as code"]["cv"] == [fact]
    assert by_requirement["Terraform"]["status"] == "unconfirmed"
