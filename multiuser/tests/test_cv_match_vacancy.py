import pytest

from qa_job_bot.cv_match import assess_cv_match, prepare_cv_match


@pytest.mark.parametrize(
    "heading",
    ["Helpful, not required", "Будет преимуществом", "Преимуществом будет", "Бажано"],
)
def test_preferred_heading_never_classifies_next_skills_as_requirements(heading):
    cv = prepare_cv_match([{"text": "Skills: Terraform"}])
    description = f"Требуются:\nTerraform\n{heading}:\nDocker\nУсловия работы:\nPython"
    result = assess_cv_match("Platform Engineer", description, cv)
    skills = result["blocks"][2]
    assert skills["score"] == 10
    assert skills["required_status"] == "met"
    assert skills["skill_requirements"][1] == {
        "requirement": "Docker",
        "status": "unconfirmed",
        "cv": [],
        "optional": True,
    }


def test_prose_requirements_keep_subordinate_clauses_and_preference_context():
    cv = prepare_cv_match(
        [
            {"text": "Performed manual testing and reported and verified defects."},
            {"text": "Skills: Release ownership - Test automation"},
        ]
    )
    description = (
        "Нужны внимательность, воспроизводимые баг-репорты и готовность сообщить, "
        "что сборка ещё не готова к выпуску, ручное тестирование.\n"
        "Автотесты, аудит доступности и технические SEO-проверки — необязательные навыки.\n"
        "Для отклика просят ссылку на работу."
    )
    result = assess_cv_match("QA Engineer", description, cv)
    skills = result["blocks"][2]
    assert result["unchecked_requirements"] == ["внимательность"]
    assert skills["score"] == 10
    assert skills["required_status"] == "met"
    rows = skills["skill_requirements"]
    assert [row["status"] for row in rows] == ["met", "met", "met", "partial"]
    assert rows[1]["requirement"] == "готовность сообщить, что сборка ещё не готова к выпуску"
    assert rows[-1]["optional"] is True


def test_named_programming_stack_and_tool_alternatives_have_separate_evidence():
    evidence = "Built test automation with Python and Playwright."
    cv = prepare_cv_match([{"text": evidence}])
    result = assess_cv_match(
        "QA Automation Engineer",
        "Требуются:\n- Go: написание автотестов с testify и go-resty.\n"
        "- UI-автоматизация на Selenium и/или Playwright",
        cv,
    )
    go, ui = result["blocks"][2]["skill_requirements"]
    assert go["status"] == "unconfirmed" and go["cv"] == []
    assert ui["status"] == "met" and ui["cv"] == [evidence]


def test_late_required_skill_is_assessed_beyond_vacancy_preview_limit():
    skills = [f"Toolkit{index}" for index in range(13)]
    cv = prepare_cv_match([{"text": f"Skills: {', '.join(skills[:-1])}"}])
    description = "Requirements:\nSkills:\n" + "\n".join(f"- {skill}" for skill in skills)
    block = assess_cv_match("Operations Engineer", description, cv)["blocks"][2]
    assert len(block["skill_requirements"]) == 13
    assert block["skill_requirements"][-1]["status"] == "unconfirmed"
    assert block["required_status"] == "unconfirmed"


def test_duties_have_priority_over_explicit_preferences_when_no_required_skills_are_listed():
    cv = prepare_cv_match([{"text": "Built design systems with Figma."}])
    result = assess_cv_match(
        "Product Designer",
        "Responsibilities:\nBuild design systems using Figma\nNice to have:\nAdobe Illustrator",
        cv,
    )
    block = result["blocks"][2]
    assert block["score"] == 10
    assert block["required_status"] is None
    assert [item["status"] for item in block["skill_requirements"]] == ["met", "unconfirmed"]
