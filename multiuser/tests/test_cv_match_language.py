import pytest

from qa_job_bot.cv_match import assess_cv_match, language_levels, prepare_cv_match

CV_LANGUAGES = "Languages: English (Professional) - Spanish (Native) - German (Elementary)"


def assess_language(requirement, cv_fact):
    assessment = assess_cv_match(
        "QA Engineer", f"Requirements:\n{requirement}", prepare_cv_match([{"text": cv_fact}])
    )
    return next(block for block in assessment["blocks"] if block["key"] == "languages")


@pytest.mark.parametrize(
    ("cv_fact", "score", "status"),
    [
        ("English (Professional)", None, "unconfirmed"),
        ("Strong English", None, "unconfirmed"),
        ("Working English", None, "unconfirmed"),
        ("English (Professional working proficiency)", 8, "below"),
        ("English B2", 8, "below"),
        ("English C1", 10, "met"),
    ],
)
def test_fluent_modifier_survives_punctuation_and_uses_confirmed_level(cv_fact, score, status):
    requirement = "Fluent, clear written and spoken English for technical documentation"
    block = assess_language(requirement, cv_fact)
    assert block["score"] == score
    assert block["required_status"] == status
    assert block["vacancy"] == [requirement]
    assert block["cv"] == [cv_fact]


def test_proficiency_modifier_does_not_transfer_to_another_language():
    assert language_levels("English B2, fluent, written and spoken German and Polish") == {
        "en": 4,
        "de": 5,
        "pl": None,
    }


def test_customer_context_retains_only_attached_cefr_levels():
    requirement = "Английский B2 для общения с клиентами"
    cv_fact = "Английский B2 для общения с клиентами из Германии"
    block = assess_language(requirement, cv_fact)
    assert (block["score"], block["required_status"]) == (10, "met")
    assert block["cv"] == [cv_fact]
    assert block["vacancy"] == [requirement]
    assert language_levels("Spanish B2, knowledge of English-speaking markets") == {"es": 4}


def test_market_language_mention_does_not_confirm_proficiency():
    block = assess_language(
        "English B2 required", "Supported customers in English-speaking markets"
    )
    assert (block["score"], block["required_status"], block["cv"]) == (None, "unconfirmed", [])


@pytest.mark.parametrize(
    ("kind", "text"),
    [
        ("body", f"Certificate of completion (Aug 2026). {CV_LANGUAGES}"),
        ("heading", CV_LANGUAGES),
    ],
)
@pytest.mark.parametrize("confirmed", [True, False])
def test_cv_languages_visible_without_language_requirement(kind, text, confirmed):
    cv = prepare_cv_match([{"text": text, "kind": kind, "confirmed": confirmed}])
    assessment = assess_cv_match("QA Engineer", "See the application page for details.", cv)
    block = next(block for block in assessment["blocks"] if block["key"] == "languages")

    assert cv.languages == (
        {"en": (None, CV_LANGUAGES), "es": (6, CV_LANGUAGES), "de": (1, CV_LANGUAGES)}
        if confirmed
        else {}
    )
    assert block["cv"] == ([CV_LANGUAGES] if confirmed else [])
    assert (block["vacancy"], block["score"], block["required_status"]) == ([], None, None)
