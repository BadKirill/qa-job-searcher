from dataclasses import dataclass


@dataclass(frozen=True)
class EvidenceRule:
    skills: tuple[str, ...]
    minimum: int = 1


@dataclass(frozen=True)
class Competency:
    name: str
    aliases: tuple[str, ...]
    evidence: tuple[EvidenceRule, ...]
    explanation: str
