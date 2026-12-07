from datetime import date

import pytest

from qa_job_bot.cv_match import assess_cv_match, prepare_cv_match


@pytest.mark.parametrize("heading", ["What you’ll bring", "What you'll bring", "Ожидания"])
def test_requirements_end_at_next_job_section(heading):
    cv = prepare_cv_match([{"text": "QA Engineer"}, {"text": "Python"}])
    description = (
        f"{heading}:\n- Python\n- Playwright\n"
        "What you’ll do:\nBuild Cypress checks\n"
        "Why join us?\nWork with Docker and Java"
    )
    result = assess_cv_match("QA Engineer", description, cv)
    skills = result["blocks"][2]
    assert skills["vacancy"] == ["Python", "Playwright"]
    assert skills["score"] == 5
    assert skills["required_status"] == "unconfirmed"


def test_html_and_nested_requirement_headings_supply_mandatory_skills():
    cv = prepare_cv_match([{"text": "QA Engineer"}, {"text": "Python and Playwright"}])
    description = (
        "<h2>What you need to be successful:</h2><h3>Background and skills:</h3>"
        "<ul><li>Python</li><li>Playwright</li></ul>"
        "<h3>How to apply</h3><p>Knowledge of salary policy.</p>"
    )
    result = assess_cv_match("QA Engineer", description, cv)
    skills = result["blocks"][2]
    assert skills["vacancy"] == ["Python", "Playwright"]
    assert skills["score"] == 10
    assert skills["required_status"] == "met"
    assert result["unchecked_requirements"] == []


def test_telegram_decoration_and_terminal_semicolons_preserve_the_skill_list():
    cv = prepare_cv_match([{"text": "QA Engineer"}, {"text": "Python and Playwright"}])
    description = (
        "🛠️ Skills:\n💦 Python;\n\n💦 Playwright;\n💦 Postman;\n"
        "✨ Что мы предлагаем:\n💦 Knowledge of Java;"
    )
    result = assess_cv_match("QA Engineer", description, cv)
    skills = result["blocks"][2]
    assert skills["vacancy"] == ["Python;", "Playwright;", "Postman;"]
    assert skills["score"] == 7
    assert skills["required_status"] == "unconfirmed"


def test_qualifications_headings_preserve_optional_technical_skills():
    cv = prepare_cv_match([{"text": "Python, Azure and SQL"}])
    description = (
        "Qualifications & Experience:\nCore Technical Skills:\nPython\nAzure\n"
        "Engineering Fundamentals (required):\nSQL\n"
        "Good to have:\nDatabricks\n\nBenefits:\nKnowledge of Kubernetes"
    )
    result = assess_cv_match("Backend Engineer", description, cv)
    skills = result["blocks"][2]
    assert skills["vacancy"] == ["Python", "Azure", "SQL", "Желательно · Databricks"]
    assert skills["score"] == 10
    assert skills["required_status"] == "met"


def test_sdet_uses_dated_qa_tenure_only_for_explicit_broad_testing_requirement():
    facts = [
        {"kind": "heading", "text": "Experience"},
        {"kind": "entry", "text": "Employer A | Remote Jan 2018 - Jan 2022"},
        {"kind": "role", "text": "QA Engineer"},
        {"kind": "entry", "text": "Employer B | Remote Jan 2021 - Jan 2024"},
        {"kind": "role", "text": "Head of QA"},
        {"kind": "bullet", "text": "Built a test automation framework using Playwright."},
    ]
    cv = prepare_cv_match(facts)
    options = {"day": date(2026, 12, 7), "target_roles": ("SDET",)}
    broad = assess_cv_match(
        "SDET", "What you’ll bring:\n5+ years of testing experience", cv, **options
    )
    experience = broad["blocks"][1]
    assert experience["score"] == 10
    assert experience["required_status"] == "met"
    assert experience["cv"] == [fact["text"] for fact in facts[1:5]]
    for scope in ("experience", "test automation experience"):
        exact = assess_cv_match("SDET", f"Requirements:\n5+ years of {scope}", cv, **options)
        assert exact["blocks"][1]["score"] is None
        assert exact["blocks"][1]["required_status"] == "unconfirmed"
    sdet = prepare_cv_match(
        [
            *facts,
            {"kind": "entry", "text": "Employer C | Remote Feb 2024 - Feb 2026"},
            {"kind": "role", "text": "SDET"},
        ]
    )
    automation = assess_cv_match(
        "SDET", "Requirements:\n5+ years of test automation experience", sdet, **options
    )
    assert automation["blocks"][1]["score"] == 4
    assert automation["blocks"][1]["cv"] == ["Employer C | Remote Feb 2024 - Feb 2026", "SDET"]


def test_role_context_handles_employer_suffix_and_payments_qualifier():
    cv = prepare_cv_match([{"text": "Head of QA"}, {"text": "Built automated tests in Python"}])
    performance = "Senior Performance Engineer / Senior Load Testing Engineer в Example Corp"
    related = assess_cv_match(performance, "", cv)
    assert related["blocks"][0]["score"] == 6
    assert related["blocks"][0]["vacancy"] == [performance]
    title = "QA Tech Lead / SDET (Fintech / Payments)"
    selected = assess_cv_match(title, "", cv, target_roles=("SDET",))
    assert selected["target_role"] == "SDET"
    assert selected["blocks"][0]["score"] == 8
    assert selected["blocks"][0]["vacancy"] == [title]


def test_employer_suffix_requires_a_recognized_role_prefix():
    cv = prepare_cv_match([{"text": "Developer Advocate", "kind": "role"}])
    result = assess_cv_match(
        "Developer Advocate at Large", "", cv, target_roles=("Developer Advocate",)
    )
    assert result["target_role"] is None
    assert result["blocks"][0]["score"] == 1
    assert result["blocks"][0]["vacancy"] == ["Developer Advocate at Large"]


@pytest.mark.parametrize(
    ("title", "expected", "selected"),
    [
        (
            "Senior Automation QA Engineer (Python / Cloud Infrastructure)",
            8,
            "Senior Automation QA Engineer",
        ),
        ("QA AUTOMATION ENGINEER (GAMEDEV)", 8, "QA AUTOMATION ENGINEER"),
        ("QA Engineer (Middle/Senior)", 10, None),
        ("QA Engineer (Security)", 1, None),
    ],
)
def test_role_context_preserves_grade_and_unknown_specialties(title, expected, selected):
    cv = prepare_cv_match(
        [
            {"text": "Lead QA Engineer"},
            {"text": "Built automated tests in Python"},
        ]
    )
    result = assess_cv_match(title, "", cv, target_roles=("SDET",))
    assert result["target_role"] == selected
    assert result["blocks"][0]["score"] == expected
    assert result["blocks"][0]["vacancy"] == [title]
