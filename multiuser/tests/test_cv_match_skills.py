import pytest

from qa_job_bot.cv_match import assess_cv_match, prepare_cv_match


def assess_skills(title, description, *facts):
    cv = prepare_cv_match([fact if isinstance(fact, dict) else {"text": fact} for fact in facts])
    result = assess_cv_match(title, description, cv)
    return next(piece for piece in result["blocks"] if piece["key"] == "skills"), result


@pytest.mark.parametrize(
    ("title", "description", "evidence"),
    [
        (
            "Product Owner",
            "Requirements:\n- User story mapping\n- Prioritization",
            "Skills: User story mapping, Prioritization",
        ),
        (
            "Creative Production Coordinator",
            "Requirements:\nVendor liaison\nStudioFlow",
            "Skills: vendor liaison, StudioFlow",
        ),
        (
            "Business Analyst",
            "Requirements:\nBPMN\nBusiness process modeling",
            "Skills: BPMN, Business process modeling",
        ),
        (
            "Infrastructure Engineer",
            "Требования:\nTerraform\nKubernetes\nInfrastructure as Code",
            "Навыки: Terraform, k8s, IaC",
        ),
        (
            "Content Operations Coordinator",
            "Requirements:\nProficiency in IndexPilot",
            "Implemented editorial workflows using IndexPilot to manage revisions.",
        ),
    ],
)
def test_skills_from_multiple_professions(title, description, evidence):
    skills, result = assess_skills(title, description, evidence)
    assert result["unchecked_requirements"] == []
    assert skills["score"] == 10
    assert skills["required_status"] == "met"
    assert skills["cv"] == [evidence]


@pytest.mark.parametrize(
    "description",
    [
        "Requirements:\nSkills: EDL, Cue-Sheet Auditing",
        "Requirements:\nSkills: EDL; Cue-Sheet Auditing",
        "Technical skills:\n1. EDL\n2. Cue-Sheet Auditing",
        "Requirements:\nProficiency in EDL and Cue-Sheet Auditing",
    ],
)
def test_explicit_unlisted_phrases_stay_in_denominator(description):
    skills, result = assess_skills(
        "Post-production Coordinator",
        description,
        {"kind": "heading", "text": "Tools"},
        {"kind": "bullet", "text": "edl"},
        {"kind": "bullet", "text": "Cue Sheet Archiving"},
    )
    assert result["unchecked_requirements"] == []
    assert skills["score"] == 5
    assert skills["required_status"] == "unconfirmed"
    assert skills["cv"] == ["edl"]


def test_optional_list_stays_optional_and_cannot_cover_a_required_gap():
    skills, result = assess_skills(
        "Catalog Manager",
        "Requirements:\nSkills: IndexPilot\nNice to have:\nSkills: CurationCompass\n"
        "- ReleaseLedger\nBenefits:\nStudioFlow",
        "Tools: CurationCompass; ReleaseLedger; StudioFlow",
    )
    assert result["unchecked_requirements"] == []
    assert skills["score"] == 1
    assert skills["required_status"] == "unconfirmed"
    assert skills["cv"] == []
    assert skills["vacancy"] == [
        "Skills: IndexPilot",
        "Желательно · Skills: CurationCompass",
        "Желательно · ReleaseLedger",
    ]


def test_optional_only_unknown_skill_list_uses_confirmed_tools_without_required_status():
    skills, result = assess_skills(
        "Catalog Manager",
        "Nice to have:\nTools:\n- CurationCompass\n- ReleaseLedger",
        "Tools: CurationCompass; ReleaseLedger",
    )
    assert result["unchecked_requirements"] == []
    assert skills["score"] == 10
    assert skills["required_status"] is None
    assert skills["cv"] == ["Tools: CurationCompass", "ReleaseLedger"]


def test_only_confirmed_candidate_use_counts_and_unmapped_conditions_stay_manual():
    skills, result = assess_skills(
        "Operations Analyst",
        "Requirements:\nSkills: IndexPilot, CurationCompass, AAM, StudioFlow, Docker\n"
        "Able to cover weekend emergencies\nTools: AssetLedger not required",
        "My team used IndexPilot.",
        "I have never used CurationCompass.",
        "Tools: AAMS",
        {"text": "I worked with StudioFlow", "confirmed": False},
        "Company news mentioned Docker.",
        "Used CurationCompass to audit stock and I used StudioFlow to process requests.",
    )
    assert result["unchecked_requirements"] == ["Able to cover weekend emergencies"]
    assert skills["score"] == 4
    assert skills["required_status"] == "unconfirmed"
    assert skills["vacancy"] == ["Skills: IndexPilot, CurationCompass, AAM, StudioFlow, Docker"]
    assert skills["cv"] == [
        "Used CurationCompass to audit stock",
        "I used StudioFlow to process requests.",
    ]


QA_FUNDAMENTALS = (
    "Уверенное знание QA-процессов, методологий, техник тест-дизайна и регрессионного тестирования."
)
TRACKER_REQUIREMENT = (
    "Умение работать с баг-трекерами и таск-менеджерами на уровне продвинутого "
    "пользователя (настройка, интеграции, репортинг): Jira, QASE или аналоги."
)


def test_categorized_core_skills_and_dated_manual_leadership_support_qa_fundamentals():
    core_skills = "Quality & Leadership: Manual testing - Regression testing - QualiPortal"
    skills, result = assess_skills(
        "QA Lead",
        f"Requirements:\n{QA_FUNDAMENTALS}\nQualiPortal",
        {"kind": "heading", "text": "Experience"},
        {"kind": "entry", "text": "Example | Feb 2018 - Mar 2023"},
        {"kind": "role", "text": "Head of QA"},
        {"kind": "heading", "text": "Core Skills"},
        {"kind": "heading", "text": core_skills},
    )
    fundamentals, tool = skills["skill_requirements"]
    assert result["unchecked_requirements"] == []
    assert skills["score"] == 10
    assert fundamentals["status"] == "met"
    assert set(fundamentals["cv"]) == {core_skills, "Head of QA", "Example | Feb 2018 - Mar 2023"}
    assert tool == {"requirement": "QualiPortal", "status": "met", "cv": [core_skills]}


def test_qa_title_and_manual_skills_without_process_work_or_tenure_only_match_partially():
    skills, _ = assess_skills(
        "QA Lead",
        f"Requirements:\n{QA_FUNDAMENTALS}",
        "Head of QA",
        "Skills: Manual testing - Regression testing",
        {"text": "Built the QA function from the ground up.", "confirmed": False},
        "My team designed test cases and led QA processes.",
    )
    assert skills["score"] == 3
    assert skills["required_status"] == "unconfirmed"
    assert skills["skill_requirements"][0]["status"] == "partial"


def test_advanced_tracker_and_automation_evidence_must_show_candidate_work():
    skills, _ = assess_skills(
        "QA Lead",
        f"Требования:\n{TRACKER_REQUIREMENT}\nБудет плюсом опыт внедрения/развития QA automation.",
        "Skills: Asana, Linear, Test automation, Playwright",
        "My team configured Linear workflows.",
        "Configured CI/CD with Docker.",
        "Never configured Asana dashboards.",
    )
    tracker, automation = skills["skill_requirements"]
    assert skills["required_status"] == "unconfirmed"
    assert tracker["status"] == automation["status"] == "unconfirmed"
    assert tracker["cv"] == automation["cv"] == []
    assert automation["optional"] is True


def test_tools_are_transferable_when_the_requirement_accepts_equivalents():
    quote = "Configured issue workflows and reporting dashboards in Linear and Asana."
    skills, _ = assess_skills(
        "QA Lead",
        f"Требования:\n{TRACKER_REQUIREMENT}\nJira\n"
        "Желательно:\nQase or equivalent test management tool",
        quote,
        "Managed test plans in TestLodge.",
    )
    tracker, jira, manager = skills["skill_requirements"]
    assert skills["score"] == 5
    assert tracker["status"] == "met"
    assert tracker["cv"] == [quote]
    assert jira["status"] == "unconfirmed"
    assert manager["status"] == "met"
    assert manager["cv"] == ["Managed test plans in TestLodge."]


@pytest.mark.parametrize("tool", ["QASE", "TestLodge"])
def test_requirement_can_be_met_by_the_named_test_management_family(tool):
    fact = f"Configured test case workflows and dashboards in {tool}."
    skills, _ = assess_skills("QA Lead", f"Requirements:\n{TRACKER_REQUIREMENT}", fact)
    assert skills["required_status"] == "met"
    assert skills["skill_requirements"][0]["cv"] == [fact]


def test_preferred_stack_matches_all_items_without_claiming_unity_from_unrelated_work():
    skills, _ = assess_skills(
        "QA Lead",
        "Nice to have:\nJira, QASE, Unity, API, client-server, analytics, configs, "
        "crash/reporting-инструменты, dev tools",
        "Skills: API Testing - Web testing - DevTools",
        "Built stronger unity across the QA team.",
        "Built a linear reporting pipeline.",
    )
    assert skills["score"] == 3
    assert skills["required_status"] is None
    assert skills["skill_requirements"][0]["status"] == "partial"
    assert skills["skill_requirements"][0]["cv"] == ["Skills: API Testing - Web testing - DevTools"]


@pytest.mark.parametrize("fact", ["Tools: Unity3D", "Тестировал игры на Unity."])
def test_unity_can_be_confirmed_by_an_alias_or_hands_on_work(fact):
    skills, _ = assess_skills("Game QA", "Желательно: Опыт работы с Unity.", fact)
    assert skills["score"] == 10
    assert skills["skill_requirements"][0]["cv"] == [fact]
