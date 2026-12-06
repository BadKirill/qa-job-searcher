import type { Fact } from "./types";
import { expandTestingLists, searchSkillGroups, skillVocabulary } from "./searchSkills";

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

const skillNames = new Set<string>();
const skillEquivalents = new Map<string, string[]>();
for (const terms of skillVocabulary) {
  const normalized = [...new Set(terms.map(phrase))];
  for (const term of normalized) {
    skillEquivalents.set(term, skillNames.has(term) ? [term] : normalized);
    skillNames.add(term);
  }
}
const clauseBoundary = /[;\r\n•]+|(?<=[.!?])\s+|\s+(?:but|however|но|однако|але|проте)\s+|,\s*(?=(?:no|without|нет|без|не)\s)/iu;
const negation = /\b(?:no(?![ -]code\b)|not(?!\s+only\b)|never|without)\b|(?:^|[^\p{L}\p{N}])(?:без|нет|не)(?=\s)/iu;
const skillHeading = /^(?:skills(?: and tools)?|technical skills|tech(?:nology)? stack|tools(?: and technologies)?|technologies|навыки(?: и инструменты)?|инструменты|технические навыки|стек(?: технологий)?|технологии|навички(?: та інструменти)?|технічні навички|інструменти|технології)(?:\s*[:：]\s*(.*))?$/iu;
const roleHeading = /^(?:role|job title|position|должность|роль|посада)\s*[:：]\s*(.+)$/iu;
const otherHeading = /^(?:experience|work experience|employment|education|languages?|certifications?|projects|about me|summary|опыт(?: работы)?|образование|языки|сертификаты|проекты|обо мне|досвід(?: роботи)?|освіта|мови|сертифікати|проєкти)(?:\s*[:：].*)?$/iu;
const roleIntroduction = /^(?:(?:i\s+(?:am(?: an?)?|worked as)|worked as|работал[аи]? как|працюва[вла]+ як)\s+)?(?:(?:senior|lead|staff|principal|junior|middle|medior|младший|старший|ведущий|провідний)\s+)*/iu;
const roleContinuation = /^ (?:with|building|designing|developing|working|at|focused|specializing|specialising|в|у|з|с) /iu;

function explicitSkillTerms(facts: Fact[]) {
  let inSkills = false;
  const skills: string[] = [];
  for (const fact of facts) {
    const text = fact.text.normalize("NFKC").trim().replace(/^\s*(?:[•*#–—]|-\s)\s*/u, "");
    const heading = text.match(skillHeading);
    if (heading) inSkills = !heading[1]?.trim();
    else if (fact.kind === "heading" || fact.kind === "title" || fact.kind === "role" || fact.kind === "contact" || otherHeading.test(text) || /^.{1,40}[:：]/u.test(text)) inSkills = false;
    if (!heading && !inSkills) continue;
    const content = heading ? heading[1] ?? "" : text;
    for (const clause of content.split(clauseBoundary).filter((value) => !negation.test(value))) {
      for (const item of clause.split(/[,|]+|\s+\/\s+/u)) {
        const term = item.trim().replace(/\.$/u, "");
        if (term.length <= 120 && /^[\p{L}\p{N}.][\p{L}\p{N}\s.+#/_()-]*$/u.test(term) && phrase(term).split(" ").length <= 6) {
          skills.push(term);
        }
      }
    }
  }
  return skills;
}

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
    ...skillVocabulary.filter((terms) => terms.some(witnessed)).map(([label]) => label),
    ...templates.flatMap((template) => template.skill_keywords).filter((term) => !skillNames.has(phrase(term)) && witnessed(term)),
    ...explicitSkillTerms(facts).filter((term) => !skillNames.has(phrase(term))),
  ];
  const declaredRoles = facts.filter((fact) => fact.kind !== "contact" && !negation.test(fact.text))
    .map((fact) => fact.text.trim().match(roleHeading)?.[1] ?? (fact.kind === "role" ? fact.text.trim() : ""))
    .filter((role) => role.length > 0 && role.length <= 80 && !/[,\n;@|]|\b\d{4}\b/.test(role));
  const roleEvidence = evidence.map(({ text }) => text.replace(roleIntroduction, ""));
  const catalogRoles = searchSkillGroups.map(({ roles }) => roles.filter((role) => {
    const normalized = phrase(role);
    return declaredRoles.some((declared) => includesPhrase(phrase(declared), normalized)) ||
      roleEvidence.some((text) => text === normalized ||
        text.startsWith(normalized) && roleContinuation.test(text.slice(normalized.length)));
  }));
  const seen = new Set(skills.map(phrase));
  const relatedSkills = searchSkillGroups.filter(({ specialties }, index) => catalogRoles[index].length || specialties.some(witnessed)).map(({ label, skills: groupSkills }) => ({
    label,
    skills: groupSkills.filter((skill) => {
      const key = phrase(skill);
      if (seen.has(key)) return false;
      seen.add(key);
      return true;
    }),
  })).filter((group) => group.skills.length);
  const roles = templates.flatMap((template) => template.role_keywords).filter(witnessed);
  return {
    role_keywords: [...new Map([...roles, ...catalogRoles.flat(), ...declaredRoles].map((role) => [phrase(role), role])).values()].slice(0, 16),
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
  const equivalents = skillEquivalents.get(target) ?? [target];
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
