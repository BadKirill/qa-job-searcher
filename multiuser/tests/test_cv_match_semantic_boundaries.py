from qa_job_bot.cv_match import assess_cv_match, prepare_cv_match


def skill_rows(description, *facts):
    candidate = prepare_cv_match([{"text": fact} for fact in facts])
    assessment = assess_cv_match("QA Engineer", f"Requirements:\n{description}", candidate)
    return {row["requirement"]: row for row in assessment["blocks"][2]["skill_requirements"]}


def test_language_in_a_system_under_test_is_not_personal_use():
    work = "Tested a Java service with JavaScript and Postman."
    rows = skill_rows("Java\nJavaScript\nGo", work, "Specialties: Java-Script")
    assert rows["Java"]["status"] == "unconfirmed"
    assert rows["Java"]["cv"] == []
    assert rows["JavaScript"]["status"] == "met"
    assert work in rows["JavaScript"]["cv"]
    assert rows["Go"]["status"] == "unconfirmed"


def test_inferred_http_does_not_confirm_specific_http_versions_or_internals():
    rows = skill_rows("HTTP\nHTTP/2\nHTTP/3\nHTTP internals", "Tools: Postman")
    assert rows["HTTP"]["status"] == "met"
    assert rows["HTTP"]["cv"] == ["Tools: Postman"]
    for exact in ("HTTP/2", "HTTP/3", "HTTP internals"):
        assert rows[exact]["status"] == "unconfirmed"


def test_inference_uses_confirmed_summary_and_work_across_roles():
    api_work = "QA engineer with a background spanning Postman and exploratory testing."
    first_role = "Performed functional and regression tests."
    second_role = "Conducted integration testing."
    rows = skill_rows(
        "HTTP\nTesting theory and test design",
        "Summary",
        api_work,
        "Experience",
        "QA Engineer | Jan 2019 - Dec 2022",
        first_role,
        "Senior QA Engineer | Jan 2023 - Dec 2025",
        second_role,
    )
    assert rows["HTTP"]["cv"] == [api_work]
    practice = rows["Testing theory and test design"]
    assert practice["status"] == "met"
    assert {first_role, second_role} <= set(practice["cv"])
    assert "Вывод по опыту из CV" in practice["explanation"]


def test_exact_tool_requires_direct_evidence_unless_employer_accepts_equivalents():
    explicit = "Figma or an equivalent prototyping tool"
    rows = skill_rows(f"Figma\n{explicit}", "Tools: Sketch")
    assert rows["Figma"]["status"] == "unconfirmed"
    assert rows[explicit]["status"] == "met"
    assert rows[explicit]["cv"] == ["Tools: Sketch"]
    assert "аналог" in rows[explicit]["explanation"]

    rows = skill_rows(explicit, "Tools: Sketch", "Tools: Figma")
    assert rows[explicit]["cv"] == ["Tools: Figma"]
    assert "explanation" not in rows[explicit]
