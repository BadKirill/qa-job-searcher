import type { Fact } from "./types";
import { expandTestingLists, qaSkillGroups, qaVocabulary } from "./qaSearchSkills";

const excludedWords = new Set([
  "with", "and", "for", "you", "your", "the", "have", "working", "experience",
  "strong", "good", "knowledge", "опыт", "знание", "работа", "умение", "лет", "года",
]);

function phrase(value: string) {
  return value.normalize("NFKC").toLowerCase().replaceAll("ё", "е").replace(/\.(?!\p{L})/gu, " ")
    .replace(/[^\p{L}\p{N}+#.]+/gu, " ").trim();
}

function includesPhrase(text: string, term: string) {
  return ` ${text} `.includes(` ${term} `);
}

const qaTerms = qaVocabulary.map((terms) => terms.map(phrase));
const qaNames = new Set(qaTerms.flat());
const qaEquivalents = new Map(qaTerms.map((terms) => [terms[0], terms]));
const clauseBoundary = /[;\r\n•]+|(?<=[.!?])\s+|\s+(?:but|however|но|однако|але|проте)\s+|,\s*(?=(?:no|without|нет|без|не)\s)/iu;
const negation = /\b(?:no(?![ -]code\b)|not(?!\s+only\b)|never|without)\b|(?:^|[^\p{L}\p{N}])(?:без|нет|не)(?=\s)/iu;

function evidenceFromFacts(facts: Fact[]) {
  return facts.filter((fact) => fact.kind !== "contact").flatMap((fact) =>
    fact.text.normalize("NFKC").split(clauseBoundary)
      .filter((clause) => !negation.test(clause))
      .map((clause) => ({ fact, text: phrase(expandTestingLists(clause)) })),
  );
}

export function criteriaFromCv(
  facts: Fact[],
  templates: { role_keywords: string[]; focus_qa_keywords: string[]; skill_keywords: string[] }[],
) {
  const evidence = evidenceFromFacts(facts);
  const witnessed = (term: string) => {
    const normalized = phrase(term);
    return evidence.some(({ text }) => includesPhrase(text, normalized));
  };
  const skills = [
    ...qaVocabulary.filter((terms) => terms.some(witnessed)).map(([label]) => label),
    ...templates.flatMap((template) => template.skill_keywords).filter((term) => !qaNames.has(phrase(term)) && witnessed(term)),
  ];
  const seen = new Set(skills.map(phrase));
  const relatedSkills = qaSkillGroups.filter(({ specialties }) => specialties.some((terms) => terms.some(witnessed))).map(({ label, skills: groupSkills }) => ({
    label,
    skills: groupSkills.map(([skill]) => skill).filter((skill) => {
      const key = phrase(skill);
      if (seen.has(key)) return false;
      seen.add(key);
      return true;
    }),
  })).filter((group) => group.skills.length);
  const roles = templates.flatMap((template) => template.role_keywords).filter(witnessed);
  const ownRoles = facts.filter((fact) => fact.kind === "role" && !negation.test(fact.text) &&
    fact.text.length <= 80 && !/[,\n;@|]|\b\d{4}\b/.test(fact.text)).map((fact) => fact.text.trim());
  return {
    role_keywords: [...new Map([...roles, ...ownRoles].map((role) => [phrase(role), role])).values()].slice(0, 16),
    focus_qa_keywords: [...new Set(templates.flatMap((template) => template.focus_qa_keywords).filter(witnessed))].slice(0, 16),
    skill_keywords: [...new Map(skills.map((skill) => [phrase(skill), skill])).values()],
    relatedSkills,
  };
}

export function compareRequirement(requirement: string, facts: Fact[]) {
  const target = phrase(requirement);
  const words = [...new Set(target.split(" ").filter((word) =>
    (/\d/.test(word) || word.length >= 3) && !excludedWords.has(word)))];
  const evidence = evidenceFromFacts(facts);
  const equivalents = qaEquivalents.get(target) ?? [target];
  const exact = evidence.find(({ text }) => target && equivalents.some((term) => includesPhrase(text, term)));
  if (exact) return { label: "Совпадает", fact: exact.fact };
  const partial = evidence.map(({ fact, text }) => ({
    fact,
    count: words.filter((word) => includesPhrase(text, word)).length,
  })).sort((a, b) => b.count - a.count)[0];
  return partial?.count
    ? { label: "Частично совпадает", fact: partial.fact }
    : { label: "Нет подтверждения", fact: null };
}
