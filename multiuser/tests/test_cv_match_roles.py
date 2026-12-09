from datetime import date

import pytest

from qa_job_bot.cv_match import assess_cv_match, prepare_cv_match


@pytest.mark.parametrize(
    ("title", "candidate", "expected"),
    [
        ("Senior Project Manager (Remote)", "Старший менеджер проектов", 10),
        ("Product Manager", "Менеджер продукта", 10),
        ("UX Researcher", "User Experience Researcher", 10),
        ("Lead UX Researcher", "Head of UX Research", 10),
        ("Product Designer (B2B SaaS)", "Product Designer", 10),
        ("Backend Engineer", "Бэкенд-разработчик", 10),
        ("Backend Engineer (Python)", "Backend Developer", 10),
        ("Frontend Developer (React/TypeScript)", "Frontend Engineer", 10),
        ("Data Engineer (AWS)", "Data Engineer", 10),
        ("Software Engineer (Research)", "Software Engineer", 1),
        ("Flutter Engineer", "Flutter Developer", 10),
        ("Site Reliability Engineer", "SRE", 10),
        ("Data Engineer", "Інженер даних", 10),
        ("Business Analyst", "Бізнес-аналітик", 10),
        ("Software Engineer", "Інженер-програміст", 10),
        ("Senior Site Reliability Engineer", "SRE", 8),
        ("Product Designer", "UX Researcher", 6),
        ("Product Owner", "Product Manager", 6),
        ("Project Manager", "Delivery Lead", 6),
        ("Systems Analyst", "Business Analyst", 6),
        ("BI Analyst", "Data Analyst", 6),
        ("Data Engineer", "Analytics Engineer", 6),
        ("Mobile Developer", "Android Engineer", 6),
        ("Android Developer", "iOS Developer", 6),
        ("Platform Engineer", "DevOps Engineer", 6),
        ("Cloud Infrastructure Engineer", "Site Reliability Engineer", 6),
        ("Data Analyst", "Data Engineer", 1),
        ("Business Analyst", "Data Analyst", 1),
        ("Product Manager", "Project Manager", 1),
        ("Mobile Developer", "Backend Engineer", 1),
    ],
)
def test_roles_distinguish_translated_equivalent_adjacent_and_unrelated_titles(
    title,
    candidate,
    expected,
):
    result = assess_cv_match(title, "", prepare_cv_match([{"kind": "role", "text": candidate}]))
    role = result["blocks"][0]
    assert role["score"] == expected
    assert role["cv"] == [candidate]
    assert role["vacancy"] == [title]


@pytest.mark.parametrize(
    ("title", "candidate", "normalized_title"),
    [
        ("Corunit ищет QA Engineer", "QA Engineer", "QA Engineer"),
        (
            "Команда ищет тестировщика программного обеспечения",
            "QA Engineer",
            "тестировщика программного обеспечения",
        ),
        ("Senior QA Automation (Golang) в WB Chat", "Senior SDET", "Senior QA Automation"),
        ("Senior QA Automation (Go) at Example", "Senior SDET", "Senior QA Automation"),
        (
            "Студія шукає продуктового дизайнера (Figma)",
            "Product Designer",
            "продуктового дизайнера",
        ),
        (
            "Team is looking for a Frontend Developer (React/TypeScript)",
            "Frontend Engineer",
            "Frontend Developer",
        ),
        ("Project Manager @ Example", "Project Manager", "Project Manager"),
        (
            "Vacancy: Community Archive Coordinator",
            "Community Archive Coordinator",
            "Community Archive Coordinator",
        ),
    ],
)
def test_vacancy_title_uses_occupation_inside_hiring_and_stack_context(
    title,
    candidate,
    normalized_title,
):
    cv = prepare_cv_match([{"kind": "role", "text": candidate}])
    result = assess_cv_match(title, "", cv, target_roles=(candidate,))
    role, _, skills, _ = result["blocks"]
    assert role["score"] == 10
    assert role["vacancy"] == [title]
    assert result["target_role"] == normalized_title
    assert skills["score"] is None


def test_hiring_intro_does_not_supply_a_candidate_role():
    cv = prepare_cv_match([{"text": "Example is hiring a QA Engineer"}])
    result = assess_cv_match("Corunit ищет QA Engineer", "", cv)
    assert result["blocks"][0]["score"] is None
    assert result["blocks"][0]["cv"] == []


def test_custom_titles_keep_words_with_an_ambiguous_employer_meaning():
    cv = prepare_cv_match([{"kind": "role", "text": "Developer Advocate at Large"}])
    result = assess_cv_match("Example is hiring a Developer Advocate at Large", "", cv)
    assert result["blocks"][0]["score"] == 10


def test_profile_alias_selects_a_specific_role_in_a_compound_title():
    cv = prepare_cv_match([{"kind": "role", "text": "Site Reliability Engineer"}])
    result = assess_cv_match(
        "Site Reliability Engineer / Lead Platform Engineer (f/m/d)",
        "",
        cv,
        target_roles=("Platform Engineer", "SRE"),
    )
    role = result["blocks"][0]
    assert result["target_role"] == "Lead Platform Engineer"
    assert role["score"] == 6
    assert "«Lead Platform Engineer»" in role["explanation"]


def test_profile_matches_an_arbitrary_confirmed_title_containing_a_preposition():
    candidate = "Специалист в области архивного дела"
    title = "Специалист в области архивного дела / Руководитель архива (гибрид)"
    cv = prepare_cv_match(
        [
            {"kind": "role", "text": candidate},
            {"kind": "role", "text": "Руководитель архива", "confirmed": False},
        ]
    )
    result = assess_cv_match(title, "", cv, target_roles=(candidate.upper(),))
    assert result["target_role"] == candidate
    assert result["blocks"][0]["score"] == 10
    assert result["blocks"][0]["cv"] == [candidate]


def test_explicit_role_tenure_only_credits_matching_dated_work():
    cv = prepare_cv_match(
        [
            {"kind": "heading", "text": "Experience"},
            {"kind": "role", "text": "DevOps Engineer | Jan 2010 – Jan 2019"},
            {"kind": "entry", "text": "Example Inc. | Jan 2020 – Jan 2023"},
            {"kind": "role", "text": "SRE"},
        ]
    )
    result = assess_cv_match(
        "Site Reliability Engineer",
        "Requirements:\n5 years as a Site Reliability Engineer",
        cv,
        day=date(2026, 12, 7),
    )
    assert result["blocks"][1]["score"] == 6
    assert result["blocks"][1]["required_status"] == "below"
    assert result["blocks"][1]["cv"] == ["Example Inc. | Jan 2020 – Jan 2023", "SRE"]


@pytest.mark.parametrize(
    ("title", "requirement", "statement", "expected"),
    [
        (
            "Project Manager",
            "5 years of project management experience",
            "3 года в должности менеджера проектов",
            6,
        ),
        (
            "Business Analyst",
            "5 years of business analysis experience",
            "6 years as a Data Analyst",
            None,
        ),
        (
            "Project Manager",
            "5 years of experience",
            "7 years of product management experience",
            None,
        ),
        ("Project Manager", "Professional experience of 5 years", "6 years of experience", 10),
        ("Project Manager", "5 years of experience", "6 years of professional experience", 10),
        (
            "Community Archive Coordinator",
            "5 years as Community Archive Coordinator",
            "6 years of experience working as a Community Archive Coordinator",
            10,
        ),
        (
            "Community Archive Coordinator",
            "5 years of experience",
            "6 years of experience working as a Botanical Education Coordinator",
            None,
        ),
    ],
)
def test_explicit_tenure_claims_use_occupation_evidence(title, requirement, statement, expected):
    result = assess_cv_match(
        title,
        f"Requirements:\n{requirement}",
        prepare_cv_match([{"text": statement}]),
    )
    assert result["blocks"][1]["score"] == expected
    assert result["blocks"][1]["cv"] == ([statement] if expected else [])
