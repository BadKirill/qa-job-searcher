import type { Fact } from "./types";

const excludedWords = new Set([
  "with", "and", "for", "you", "your", "the", "have", "working", "experience",
  "strong", "good", "knowledge", "опыт", "знание", "работа", "умение", "лет", "года",
]);

function phrase(value: string) {
  return value.normalize("NFKC").toLowerCase().replace(/\.(?!\p{L})/gu, " ")
    .replace(/[^\p{L}\p{N}+#.]+/gu, " ").trim();
}

function includesPhrase(text: string, term: string) {
  return ` ${text} `.includes(` ${term} `);
}

function candidateFacts(facts: Fact[]) {
  return facts.filter((fact) => fact.kind !== "contact" &&
    !/\b(?:no|not|never|without)\b|(?:^|\s)(?:без|нет|не)(?=\s)/iu.test(fact.text));
}

export function criteriaFromCv(
  facts: Fact[],
  templates: { role_keywords: string[]; focus_qa_keywords: string[]; skill_keywords: string[] }[],
) {
  const evidence = candidateFacts(facts);
  const texts = evidence.map((fact) => phrase(fact.text));
  function witnessed(terms: string[]) {
    return [...new Set(terms.filter((term) => texts.some((text) => includesPhrase(text, phrase(term)))))]
      .slice(0, 16);
  }
  const roles = witnessed(templates.flatMap((template) => template.role_keywords));
  const ownRoles = evidence.filter((fact) => fact.kind === "role" &&
    fact.text.length <= 80 && !/[,\n;@|]|\b\d{4}\b/.test(fact.text)).map((fact) => fact.text.trim());
  return {
    role_keywords: [...new Map([...roles, ...ownRoles].map((role) => [phrase(role), role])).values()].slice(0, 16),
    focus_qa_keywords: witnessed(templates.flatMap((template) => template.focus_qa_keywords)),
    skill_keywords: witnessed(templates.flatMap((template) => template.skill_keywords)),
  };
}

export function compareRequirement(requirement: string, facts: Fact[]) {
  const target = phrase(requirement);
  const words = [...new Set(target.split(" ").filter((word) =>
    (/\d/.test(word) || word.length >= 3) && !excludedWords.has(word)))];
  const evidence = candidateFacts(facts).map((fact) => ({ fact, text: phrase(fact.text) }));
  const exact = evidence.find(({ text }) => target && includesPhrase(text, target));
  if (exact) return { label: "Совпадает", fact: exact.fact };
  const partial = evidence.map(({ fact, text }) => ({
    fact,
    count: words.filter((word) => includesPhrase(text, word)).length,
  })).sort((a, b) => b.count - a.count)[0];
  return partial?.count
    ? { label: "Частично совпадает", fact: partial.fact }
    : { label: "Нет подтверждения", fact: null };
}
