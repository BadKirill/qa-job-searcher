from datetime import date

import pytest

from qa_job_bot.cv_match import assess_cv_match, prepare_cv_match


def experience(title, vacancy, *facts):
    cv = prepare_cv_match(list(facts))
    result = assess_cv_match(title, vacancy, cv, day=date(2026, 12, 9))
    return next(block for block in result["blocks"] if block["key"] == "experience")


@pytest.mark.parametrize(
    ("description", "quotes"),
    [
        (
            "В шапке вакансии на сайте работодателя указан опыт от 5 лет, а в разделе требований — "
            "от 3 лет именно в QA Automation.\nТребуются:\nPlaywright",
            [
                "В шапке вакансии на сайте работодателя указан опыт от 5 лет",
                "в разделе требований — от 3 лет именно в QA Automation.",
            ],
        ),
        (
            "Требования:\n"
            "От 5 лет общего опыта, из них не менее 3 лет в автоматизации тестирования.",
            ["От 5 лет общего опыта", "не менее 3 лет в автоматизации тестирования."],
        ),
        (
            "Requirements:\n5 years of testing experience and 3 years in QA Automation",
            ["5 years of testing experience", "3 years in QA Automation"],
        ),
    ],
)
def test_separate_general_and_automation_minimums_in_one_sentence(description, quotes):
    role = "Lead QA Engineer | Jan 2018 – Jan 2024"
    automation = "2 years in QA Automation"
    block = experience(
        "SDET",
        description,
        {"kind": "role", "text": role},
        {"text": automation},
    )
    assert block["score"] == 9
    assert block["required_status"] == "below"
    assert block["cv"] == [role, automation]
    assert block["vacancy"] == quotes


def test_general_qa_roles_and_undated_autotest_work_do_not_establish_automation_duration():
    period = "Head of QA | Jan 2018 – Jan 2024"
    block = experience(
        "SDET",
        "Requirements:\nОт 5 лет общего QA-опыта.\nОт 3 лет именно в QA Automation.",
        {"kind": "role", "text": period},
        {"text": "Built an automated test suite using Python and Playwright."},
        {"text": "5 years in QA Automation", "confirmed": False},
    )
    assert block["score"] == 10
    assert block["required_status"] == "unconfirmed"
    assert block["cv"] == [period]
    assert "Для части требований данных о стаже недостаточно." in block["explanation"]


def test_explicit_automation_period_meets_scoped_minimum_without_experience_keyword():
    period = "SDET | Jan 2021 – Jan 2025"
    block = experience(
        "SDET",
        "Requirements:\nОт 3 лет именно в QA Automation",
        {"kind": "role", "text": period},
    )
    assert block["score"] == 10
    assert block["required_status"] == "met"
    assert block["cv"] == [period]


def test_vacancy_without_minimum_still_displays_relevant_confirmed_tenure():
    period = "QA Engineer | Jan 2020 – Jan 2025"
    explicit = "6 years of QA experience"
    block = experience(
        "QA Engineer",
        "Responsibilities:\nTest web applications before launch.",
        {"kind": "role", "text": "Accountant | Jan 2009 – Jan 2019"},
        {"kind": "role", "text": period},
        {"text": explicit},
        {"text": "10 years of QA experience", "confirmed": False},
    )
    assert block["score"] is None
    assert block["required_status"] is None
    assert block["cv"] == [explicit, period]
    assert block["vacancy"] == []


def test_cites_employment_dates_with_plain_cv_headings_and_roles():
    early = "Example Studio | Jan 2017 – Jan 2019"
    recent = "Example Company · Jan 2020 – Jan 2023 · QA Engineer"
    block = experience(
        "QA Engineer",
        "Responsibilities:\nTest web applications before launch.",
        {"text": "Earlier Company | Jan 2008 – Jan 2012"},
        {"text": early},
        {"text": "QA Engineer"},
        {"text": recent},
        {"text": "Education"},
        {"text": "QA Engineer | Jan 1998 – Jan 2002"},
    )
    assert block["cv"] == [early, "QA Engineer", recent]
    assert block["score"] is None


@pytest.mark.parametrize(
    ("quote", "matched"),
    [
        (
            "Tested web and mobile projects, performing functional and regression testing.",
            {"web testing", "mobile testing"},
        ),
        ("Testing Domains: Web - Mobile", {"web testing", "mobile testing"}),
        (
            "Performed testing across browsers and on real devices.",
            {"web testing", "real device testing"},
        ),
        ("Tested Android apps.", {"mobile testing", "android testing"}),
        ("Tested iOS apps.", {"mobile testing", "ios testing"}),
        ("Тестировал веб и мобильные приложения.", {"web testing", "mobile testing"}),
        ("My team tested web and mobile projects.", set()),
        ("Managed QA budgets for web and mobile products.", set()),
        ("I have never tested web or mobile products.", set()),
    ],
)
def test_cv_platforms_reflect_test_activity_without_inventing_operating_systems(quote, matched):
    cv = prepare_cv_match([{"text": quote}])
    platforms = {
        "web testing",
        "mobile testing",
        "ios testing",
        "android testing",
        "real device testing",
    }
    assert platforms.intersection(cv.skills) == matched
    assert all(quote in cv.skills[term] for term in matched)


@pytest.mark.parametrize(
    ("quote", "confirmed"),
    [
        ("Wrote API tests in Go.", True),
        ("Wrote tests to go faster.", False),
        ("Developed workflows using Go-to-market research.", False),
    ],
)
def test_go_is_a_language_when_the_candidate_used_it_in_their_work(quote, confirmed):
    cv = prepare_cv_match([{"text": quote}])
    assert ("golang" in cv.skills) is confirmed
