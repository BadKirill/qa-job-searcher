import pytest

from qa_job_bot.cv_match import assess_cv_match, prepare_cv_match


def skill_rows(requirements, *facts):
    cv = prepare_cv_match([fact if isinstance(fact, dict) else {"text": fact} for fact in facts])
    assessment = assess_cv_match("QA Engineer", f"Requirements:\n{requirements}", cv)
    block = next(item for item in assessment["blocks"] if item["key"] == "skills")
    return {row["requirement"]: row for row in block["skill_requirements"]}


def test_postman_covers_api_and_http_without_implying_named_tools_or_protocols():
    evidence = "Used Postman to inspect requests."
    context = "Работа с API и знание протокола HTTP"
    exact = ("Swagger", "WebSocket", "Go")
    rows = skill_rows("\n".join((context, *exact)), evidence)
    related = rows[context]
    assert related["status"] == "met"
    assert related["cv"] == [evidence]
    assert related["explanation"].startswith("Вывод по опыту из CV.")
    assert "API" in related["explanation"]
    assert "HTTP" in related["explanation"]
    for requirement in exact:
        assert rows[requirement]["status"] == "unconfirmed"
        assert rows[requirement]["cv"] == []


@pytest.mark.parametrize(
    "evidence",
    [
        {"text": "Used Postman.", "confirmed": False},
        {"text": "I have never used Postman."},
        {"text": "My team used Postman."},
    ],
)
def test_postman_in_unconfirmed_or_non_candidate_statements_does_not_cover_http(evidence):
    row = skill_rows("HTTP", evidence)["HTTP"]
    assert row["status"] == "unconfirmed"
    assert row["cv"] == []


@pytest.mark.parametrize(
    ("theory", "design"),
    [
        ("Testing theory", "Test design techniques"),
        ("Теория тестирования", "Техники тест-дизайна"),
        ("Теорія тестування", "Проєктування тестів"),
    ],
)
def test_distinct_testing_practices_cover_general_theory_and_design(theory, design):
    performed = "Performed functional and regression testing."
    explored = "Conducted exploratory testing."
    rows = skill_rows(
        f"{theory}\n{design}\nBoundary value analysis",
        performed,
        explored,
    )
    for requirement in (theory, design):
        row = rows[requirement]
        assert row["status"] == "met"
        assert set(row["cv"]) == {performed, explored}
        assert "разных видов проверок" in row["explanation"]
    assert rows["Boundary value analysis"]["status"] == "unconfirmed"
    assert rows["Boundary value analysis"]["cv"] == []


def test_synonyms_for_one_testing_kind_cannot_satisfy_breadth_threshold():
    rows = skill_rows(
        "Testing theory\nTest design",
        "Skills: Functional testing, Functional tests, Regression testing, Regression checks",
    )
    assert {row["status"] for row in rows.values()} == {"unconfirmed"}


def test_specific_api_checks_support_the_general_competency():
    evidence = "Performed API contract testing."
    rows = skill_rows("API testing\nAPI pagination testing", evidence)
    assert rows["API testing"]["status"] == "met"
    assert rows["API testing"]["cv"] == [evidence]
    assert rows["API pagination testing"]["status"] == "unconfirmed"


def test_direct_http_evidence_takes_precedence_over_tool_based_inference():
    evidence = "Skills: HTTP"
    row = skill_rows("HTTP", "Used Postman.", evidence)["HTTP"]
    assert row["status"] == "met"
    assert row["cv"] == [evidence]
    assert "Вывод по опыту из CV." not in row.get("explanation", "")


@pytest.mark.parametrize(
    ("requirement", "evidence"),
    [
        ("API testing", "Skills: тестування API"),
        ("Mobile testing", "Skills: тестування мобільних застосунків"),
        ("Web testing", "Skills: Browser testing"),
    ],
)
def test_existing_qa_aliases_remain_direct_evidence(requirement, evidence):
    row = skill_rows(requirement, evidence)[requirement]
    assert row["status"] == "met"
    assert row["cv"] == [evidence]
    assert "Вывод по опыту из CV." not in row.get("explanation", "")


@pytest.mark.parametrize(
    ("requested", "confirmed"), [("Java", "JavaScript"), ("JavaScript", "Java")]
)
def test_similar_programming_language_names_remain_distinct(requested, confirmed):
    rows = skill_rows(f"{requested}\n{confirmed}", f"Skills: {confirmed}")
    assert rows[requested]["status"] == "unconfirmed"
    assert rows[confirmed]["status"] == "met"


def test_android_testing_supports_mobile_work_without_ios_experience():
    evidence = "Skills: Android testing"
    rows = skill_rows("Mobile testing\niOS testing", evidence)
    assert rows["Mobile testing"]["status"] == "met"
    assert rows["Mobile testing"]["cv"] == [evidence]
    assert rows["iOS testing"]["status"] == "unconfirmed"


def test_release_readiness_uses_both_release_and_quality_facts():
    release = "Skills: Release coordination"
    checks = "Prepared test summary reports."
    requirement = "Оценка готовности к выпуску"
    assert skill_rows(requirement, release)[requirement]["status"] == "unconfirmed"
    row = skill_rows(requirement, release, checks)[requirement]
    assert row["status"] == "met"
    assert set(row["cv"]) == {release, checks}
