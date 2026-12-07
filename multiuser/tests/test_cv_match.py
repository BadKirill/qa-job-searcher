from datetime import date

import pytest

from qa_job_bot.cv_match import assess_cv_match, prepare_cv_match


def assess(title, description, *facts):
    cv = prepare_cv_match([fact if isinstance(fact, dict) else {"text": fact} for fact in facts])
    result = assess_cv_match(title, description, cv, day=date(2026, 12, 6))
    return result["score"], {block["key"]: block for block in result["blocks"]}


def test_complete_assessment_quotes_and_preferred_skills():
    score, blocks = assess(
        "Product Designer",
        "Requirements:\nFigma\n4 years of experience\nEnglish B2\nNice to have:\nSQL",
        {"kind": "role", "text": "Product Designer"},
        "Building design systems with Figma. 5 years of experience. English: C1.",
    )
    assert score == 10
    assert {name: item["score"] for name, item in blocks.items()} == dict.fromkeys(blocks, 10)
    assert blocks["role"]["cv"] == ["Product Designer"]
    assert blocks["experience"]["cv"] == ["5 years of experience."]
    assert blocks["languages"]["vacancy"] == ["English B2"]
    assert blocks["skills"]["cv"] == ["Building design systems with Figma."]
    assert blocks["skills"]["vacancy"] == ["Figma", "Желательно · SQL"]
    assert {key: item["required_status"] for key, item in blocks.items()} == {
        "role": None,
        "experience": "met",
        "skills": "met",
        "languages": "met",
    }


def test_mean_rounds_half_up_and_preserves_unknown_rows():
    score, blocks = assess(
        "Senior QA Engineer",
        "Требования:\nАнглийский B2\n5 лет опыта\nPostman\nSQL",
        {"kind": "role", "text": "QA Engineer"},
        "Английский A2",
        "Postman",
    )
    assert [blocks[name]["score"] for name in ("role", "experience", "skills", "languages")] == [
        8,
        None,
        5,
        6,
    ]
    assert score == 6
    assert blocks["experience"]["vacancy"] == ["5 лет опыта"]
    assert blocks["experience"]["required_status"] == "unconfirmed"
    assert blocks["skills"]["required_status"] == "unconfirmed"
    assert blocks["languages"]["required_status"] == "below"
    rounded, blocks = assess(
        "QA Engineer",
        "Requirements:\nEnglish A1 or German B2",
        {"kind": "role", "text": "Accountant"},
        "English: native",
    )
    assert blocks["role"]["score"] == 1
    assert rounded == 6


def test_missing_cv_does_not_use_unconfirmed_or_contact_records():
    score, blocks = assess(
        "Senior QA Engineer",
        "Requirements:\nEnglish C1\nFigma\n5 years of experience",
        {"kind": "role", "text": "Senior QA Engineer", "confirmed": False},
        {"kind": "contact", "text": "Figma; English C2; Senior QA Engineer"},
        {"kind": "title", "text": "5 years of experience"},
    )
    assert score is None
    assert all(item["score"] is None for item in blocks.values())
    assert all(not item["cv"] for item in blocks.values())
    assert all(item["vacancy"] for item in blocks.values())
    assert all(
        item["required_status"] == "unconfirmed" for key, item in blocks.items() if key != "role"
    )


def test_long_evidence_is_bounded_and_disclosed():
    title = "QA Engineer" + " " * 400 + " (Remote)"
    facts = tuple({"kind": "role", "text": f"QA Engineer at Team {number}"} for number in range(13))
    total, blocks = assess(title, "", *facts)
    role = blocks["role"]
    assert total is None
    assert role["score"] == 10
    assert len(role["cv"]) == 12
    assert role["cv"][-1] == "QA Engineer at Team 11"
    assert len(role["vacancy"][0]) == 350
    assert role["vacancy"][0].endswith("…")
    assert "Показаны первые 12 фрагментов" in role["explanation"]


@pytest.mark.parametrize(
    ("title", "candidate", "expected"),
    [
        ("Senior QA Engineer", "Middle Software Tester", 6),
        ("QA Engineer", "Senior Software Tester", 10),
        ("QA Engineer (Remote) | Full-time", "Senior Software Tester", 10),
        ("middle QA инженер", "Senior QA Engineer", 10),
        ("Performance/Load Testing Engineer", "QA Engineer", 6),
        ("Performance Engineer", "QA Engineer", 1),
        ("UX/UI Designer", "UX Designer", 10),
        ("QA Engineer (Manual)", "Manual QA Engineer", 10),
        ("Senior Developer Advocate", "Developer Advocate", 8),
        ("Product Designer", "UX Designer", 6),
        ("Product Designer", "Graphic Designer", 1),
        ("", "Product Designer", None),
    ],
)
def test_role_and_seniority_use_cv_role(title, candidate, expected):
    total, blocks = assess(title, "", {"kind": "role", "text": candidate})
    assert total is None
    assert blocks["role"]["score"] == expected


def test_compound_qa_technical_role_recognizes_adjacent_leadership_and_preserves_title():
    title = "QA Tech Lead / SDET (AI-First, Crypto / Fintech)"
    _, blocks = assess(
        title,
        "",
        {"kind": "role", "text": "Head of QA"},
        {"kind": "role", "text": "Lead Quality Assurance Engineer"},
        {"kind": "role", "text": "Quality Assurance Team Lead"},
        {"kind": "role", "text": "Software Tester"},
        {"kind": "role", "text": "Master's degree in engineering"},
    )
    role = blocks["role"]
    assert role["score"] == 8
    assert role["vacancy"] == [title]
    assert role["cv"] == [
        "Head of QA",
        "Lead Quality Assurance Engineer",
        "Quality Assurance Team Lead",
    ]


@pytest.mark.parametrize(
    "facts",
    [
        [{"kind": "role", "text": "Bachelor of Science in Software Engineering"}],
        [{"text": "Education"}, {"kind": "role", "text": "Software Engineer"}],
    ],
)
def test_academic_facts_do_not_act_as_occupations(facts):
    result = assess_cv_match("Software Engineer", "", prepare_cv_match(facts))
    assert result["blocks"][0]["score"] is None
    assert result["blocks"][0]["cv"] == []


@pytest.mark.parametrize(
    ("facts", "expected", "proof"),
    [
        ([], 6, []),
        (["Used Playwright", "My team built automated tests"], 6, []),
        (["Led a team that designed an automation framework"], 6, []),
        (
            ["Built a framework for automated testing"],
            8,
            ["Built a framework for automated testing"],
        ),
        (["Maintained Cypress regression suites"], 8, ["Maintained Cypress regression suites"]),
        (["Built the team's reporting dashboard with Cypress"], 6, []),
        (["Built a metrics warehouse"], 6, []),
        (["Senior SDET", "Owned test automation infrastructure"], 10, ["Senior SDET"]),
    ],
)
def test_selected_sdet_option_checks_candidate_owned_automation(facts, expected, proof):
    title = "QA Tech Lead / Senior SDET (AI-First, Crypto / Fintech)"
    cv = prepare_cv_match([{"text": entry} for entry in ["Lead QA Engineer", *facts]])
    result = assess_cv_match(
        title, "", cv, target_roles=("Backend Engineer", "QA Automation Engineer")
    )
    role = result["blocks"][0]
    assert result["target_role"] == "Senior SDET"
    assert role["score"] == expected
    assert role["vacancy"] == [title]
    assert role["cv"] == (["Lead QA Engineer", *proof] if expected != 10 else proof)
    assert "«Senior SDET»" in role["explanation"]


def test_selected_automation_alias_is_not_penalized_by_gender_suffix_or_missing_title():
    cv = prepare_cv_match([{"text": "Lead QA Engineer"}, {"text": "Owned test automation tooling"}])
    title = "Automation Test Engineer (f/m/d)"
    chosen = assess_cv_match(title, "", cv, target_roles=("SDET",))
    assert chosen["target_role"] == "Automation Test Engineer"
    assert chosen["blocks"][0]["score"] == 8
    unrelated = assess_cv_match(title, "", cv, target_roles=("Product Designer",))
    assert unrelated["target_role"] is None
    assert unrelated["blocks"][0]["score"] == 8


def test_selected_sdet_counts_only_dated_or_declared_automation_duration_for_generic_minimum():
    title = "QA Tech Lead / SDET"
    description = "Requirements:\n5 years of experience"
    facts = [
        {"text": "Experience"},
        {"text": "Head of QA | Jan 2016 – Jan 2023"},
        {"text": "SDET | Jan 2023 – Jan 2025"},
        {"text": "9 years of QA experience"},
    ]
    cv = prepare_cv_match(facts)
    default = assess_cv_match(title, description, cv)
    assert default["blocks"][1]["score"] == 10
    specialized = assess_cv_match(title, description, cv, target_roles=("SDET",))
    assert specialized["blocks"][1]["score"] == 4
    assert specialized["blocks"][1]["cv"] == ["SDET | Jan 2023 – Jan 2025"]
    cv = prepare_cv_match([*facts, {"text": "6 years of experience in test automation"}])
    declared = assess_cv_match(title, description, cv, target_roles=("SDET",))
    assert declared["blocks"][1]["score"] == 10


def test_date_ranges_in_docx_body_facts_are_unioned_and_exclude_education():
    total, blocks = assess(
        "Engineer",
        "Requirements:\n5 years of experience",
        "Education",
        "2005 – 2017",
        "Experience",
        "Engineer · Company A · Jan. 2019 – Jan 2022",
        "Engineer at Company B",
        "2021-01 – 2023-01",
        "Engineer at Company C · 2028 – Present",
        "Engineer at Company D · 2025 – 2024",
        "Skills",
        "2023 – Present",
    )
    assert total == 9
    assert blocks["experience"]["score"] == 8
    assert blocks["experience"]["required_status"] == "below"
    assert blocks["experience"]["cv"] == [
        "Engineer · Company A · Jan. 2019 – Jan 2022",
        "2021-01 – 2023-01",
        "Engineer at Company B",
    ]


def test_running_year_only_employment_uses_conservative_month_and_picks_explicit_larger():
    _, blocks = assess(
        "Engineer",
        "Requirements:\n5 years of experience",
        {"kind": "entry", "text": "Engineer at Company A: 2023 – Present"},
        "3.5 years of experience",
    )
    assert blocks["experience"]["score"] == 7
    assert blocks["experience"]["cv"] == ["3.5 years of experience"]


def test_escalating_staj_requirement_uses_strongest_relevant_evidence():
    _, blocks = assess(
        "QA Engineer",
        "Requirements:\n3 years of experience in API testing\n5 years of experience in API testing"
        "\n8 years of experience with Salesforce",
        "10 years of experience in customer support",
        "2.5 years of experience in API testing",
        "0 years of experience with Salesforce",
    )
    assert blocks["experience"]["score"] == 5
    assert blocks["experience"]["cv"] == ["2.5 years of experience in API testing"]
    assert len(blocks["experience"]["vacancy"]) == 2
    assert "части требований" in blocks["experience"]["explanation"]


def test_skills_count_aliases_once_and_choose_best_alternative():
    _, blocks = assess(
        "QA Engineer",
        "Requirements:\nAPI testing\nTesting APIs\nPlaywright and SQL or Selenium and Java\n"
        "Skills: Spline, Kafka\nDocker experience not required",
        "Тестирование API. JavaScript. Playwright. Spline.",
        "Never used SQL",
        "I have no experience with Kafka or Selenium",
    )
    skills = blocks["skills"]
    assert skills["score"] == 6
    assert "2 из 4" in skills["explanation"]
    assert "2.50" in skills["explanation"]
    assert skills["cv"] == ["Тестирование API.", "Playwright.", "Spline."]
    assert "Docker experience not required" not in skills["vacancy"]


@pytest.mark.parametrize(
    ("description", "expected", "quote"),
    [
        ("Nice to have:\nFigma", 10, "Figma"),
        ("Responsibilities:\nDesign software using Figma", 10, "Design software using Figma"),
        ("Requirements:\nSQL", 1, "SQL"),
        ("About the company:\nWe build things in Figma", None, None),
    ],
)
def test_skills_evidence_from_preferred_requirements_or_duties(description, expected, quote):
    _, blocks = assess("Designer", description, "I use Figma")
    assert blocks["skills"]["score"] == expected
    assert blocks["skills"]["vacancy"] == ([quote] if quote else [])


@pytest.mark.parametrize(
    ("description", "facts", "expected"),
    [
        ("Requirements:\nEnglish C1 or German B2", ["German Upper-Intermediate"], 10),
        ("Requirements:\nEnglish C1 and German B2", ["English B2", "Deutsch"], 5),
        ("Requirements:\nEnglish C2 and German C1", ["English A1", "German B2"], 5),
        ("Requirements:\nEnglish A1 and German C1", ["English C2"], 6),
        ("Requirements:\nEnglish C1", ["Languages", "English"], None),
        ("Requirements:\nEnglish C1\nGerman B2", ["Languages", "English", "German B2"], 10),
        ("Nice to have:\nEnglish C2", ["English native"], 10),
        ("The team works in English", ["Languages: English"], 10),
        ("Requirements:\nPolish UI flows for the German market", ["Polish C1"], None),
        ("Requirements:\nEnglish is not required", ["English C1"], None),
        ("English B2", ["English B1", "English C1"], 10),
        ("Requirements:\nEnglish C1", ["Native speaker of Russian"], 1),
    ],
)
def test_language_levels_and_explicit_evidence(description, facts, expected):
    _, blocks = assess("Engineer", description, *facts)
    assert blocks["languages"]["score"] == expected


def test_rounded_high_average_keeps_mandatory_language_shortfall_visible():
    total, blocks = assess(
        "Senior QA Engineer",
        "Requirements:\nPlaywright\n4 years of experience\nEnglish C1 required",
        {"kind": "role", "text": "Senior QA Engineer"},
        "5 years of experience",
        "Built test suites in Playwright",
        "English B2",
    )
    assert total == 10
    assert blocks["languages"]["score"] == 8
    assert blocks["languages"]["required_status"] == "below"


def test_unknown_level_can_be_skipped_for_average_and_remains_unconfirmed():
    _, blocks = assess(
        "Engineer",
        "English C1 must be demonstrated.\nGerman B2 required.",
        "Languages: English",
        "German B2",
    )
    assert blocks["languages"]["score"] == 10
    assert blocks["languages"]["required_status"] == "unconfirmed"


def test_language_alternative_and_preferred_statuses():
    _, blocks = assess(
        "Engineer",
        "Requirements:\nEnglish C1 or German B2\nNice to have:\nPlaywright",
        "English B2",
        "German B2",
        "Built checks with Playwright",
    )
    assert blocks["languages"]["required_status"] == "met"
    assert blocks["skills"]["score"] == 10
    assert blocks["skills"]["required_status"] is None


def test_unrelated_older_position_does_not_meet_experience_minimum():
    total, blocks = assess(
        "Senior QA Engineer",
        "Requirements:\n5 years of experience",
        {"kind": "role", "text": "Senior QA Engineer"},
        "Experience",
        "Accountant, Acme, Jan 2012 – Jan 2022",
    )
    assert total is None
    assert blocks["experience"]["required_status"] == "unconfirmed"
    assert blocks["experience"]["cv"] == []


def test_skills_credit_candidate_actions_only_and_list_unchecked_requirements():
    facts = [
        {"text": "My team used Playwright, but I built checks with Cypress."},
        {"text": "I plan to learn Selenium."},
    ]
    result = assess_cv_match(
        "QA Engineer",
        "Requirements:\nPlaywright\nSelenium\nCypress\nTestim\n"
        "Bachelor's degree in computer science\nISTQB certification required\n"
        "Nice to have:\nTerraform",
        prepare_cv_match(facts),
    )
    skills = next(item for item in result["blocks"] if item["key"] == "skills")
    assert skills["score"] == 3
    assert skills["required_status"] == "unconfirmed"
    assert skills["cv"] == ["I built checks with Cypress."]
    assert result["unchecked_requirements"] == [
        "Testim",
        "Bachelor's degree in computer science",
        "ISTQB certification required",
    ]


def test_preferred_skill_on_the_same_line_does_not_hide_mandatory_skill():
    _, blocks = assess(
        "QA Engineer",
        "Requirements:\nPlaywright required; SQL is a plus",
        "Used SQL",
    )
    skills = blocks["skills"]
    assert skills["score"] == 1
    assert skills["required_status"] == "unconfirmed"
    assert skills["vacancy"] == ["Playwright required", "Желательно · SQL is a plus"]


def test_skill_can_be_confirmed_by_the_candidates_team_leadership():
    _, blocks = assess(
        "QA Engineer", "Requirements:\nPlaywright", "Team leadership using Playwright"
    )
    assert blocks["skills"]["score"] == 10
    assert blocks["skills"]["required_status"] == "met"
