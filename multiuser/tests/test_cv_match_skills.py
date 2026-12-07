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
