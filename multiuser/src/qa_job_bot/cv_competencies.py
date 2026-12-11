import re
from collections.abc import Mapping, Sequence
from dataclasses import dataclass

from qa_job_bot.cv_profession_competencies import PROFESSION_COMPETENCIES
from qa_job_bot.cv_qa_competencies import QA_COMPETENCIES
from qa_job_bot.qa_skills import normalize_skill

COMPETENCIES = (*QA_COMPETENCIES, *PROFESSION_COMPETENCIES)
COMPETENCY_SOURCES = {
    competency.name: {skill for rule in competency.evidence for skill in rule.skills}
    for competency in COMPETENCIES
}
COMPETENCY_ALIASES = {
    normalize_skill(name): competency.name
    for competency in COMPETENCIES
    for name in (competency.name, *competency.aliases)
}
COMPETENCY_INPUTS = set().union(*COMPETENCY_SOURCES.values())
TOOL_FAMILIES = (
    ("figma", "sketch", "adobe xd", "penpot"),
    ("postman", "insomnia", "bruno"),
    ("playwright", "cypress", "selenium", "webdriverio"),
    ("terraform", "opentofu"),
)
TOOL_FAMILY_BY_NAME = {name: family for family in TOOL_FAMILIES for name in family}
REQUESTED_EQUIVALENTS = re.compile(
    r"(?P<tool>.+?)\s+(?:or (?:an? )?(?:equivalent\w*|similar)|"
    r"(?:или|либо|або) (?:аналог\w*|подобн\w*|подібн\w*))\b"
)


@dataclass(frozen=True)
class SkillInference:
    quotes: tuple[str, ...]
    explanation: str


def infer_competencies(evidence: Mapping[str, Sequence[str]]) -> dict[str, SkillInference]:
    inferred = {}
    for competency in COMPETENCIES:
        if competency.name in evidence:
            continue
        facts = [
            matched
            for rule in competency.evidence
            if len(matched := [skill for skill in rule.skills if skill in evidence]) >= rule.minimum
        ]
        if facts:
            sources = (quote for terms in facts for term in terms for quote in evidence[term])
            quotes = tuple(dict.fromkeys(sources))
            inferred[competency.name] = SkillInference(quotes, competency.explanation)
    return inferred


def direct_alias_groups(term: str, groups):
    meanings = {term, *(group[0] for group in groups)}
    return tuple(
        group for group in groups if not meanings & COMPETENCY_SOURCES.get(group[0], set())
    ) or ((term,),)


def equivalent_tools(subject: str) -> tuple[str, tuple[str, ...]] | None:
    if match := REQUESTED_EQUIVALENTS.match(normalize_skill(subject)):
        name = match["tool"]
        if family := TOOL_FAMILY_BY_NAME.get(name):
            return name, family
    return None
