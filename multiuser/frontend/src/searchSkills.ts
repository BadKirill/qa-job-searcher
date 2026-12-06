import qaCatalog from "../../src/qa_job_bot/qa_search_skills.json";
import professionCatalog from "../../src/qa_job_bot/profession_search_skills.json";

type SkillGroup = {
  label: string;
  specialties: string[];
  roles?: string[];
  skills: string[][];
  related?: string[];
};

const groups: SkillGroup[] = [...qaCatalog.groups, ...professionCatalog.groups];
export const skillVocabulary = groups.flatMap(({ skills }) => skills);
const skillsByLabel = new Map(skillVocabulary.map((terms) => [terms[0], terms]));

export const searchSkillGroups = groups.map(({ label, specialties, roles, skills, related }) => ({
  label,
  roles: roles ?? [],
  specialties: specialties.flatMap((name) => skillsByLabel.get(name) ?? []),
  skills: [...skills.map(([name]) => name), ...(related ?? [])],
}));

const listSeparator = String.raw`(?:\s*[,/&]\s*(?:(?:and|or|и|или|та|або|й)\s+)?|\s+(?:and|or|и|или|та|або|й)\s+)`;
const separatorPattern = new RegExp(listSeparator, "iu");
const testingLists = Object.entries(qaCatalog.testing_lists).map(([suffix, values]) => {
  const modifiers = [...values].sort((first, second) => second.length - first.length).join("|");
  const ending = suffix === "testing" ? "(?:testing|tests?)" : suffix;
  const pattern = new RegExp(String.raw`(?<![\p{L}\p{N}_])((?:${modifiers})(?:${listSeparator}(?:${modifiers})){1,12})\s+${ending}(?![\p{L}\p{N}_])`, "giu");
  return { pattern, suffix };
});

export function expandTestingLists(text: string) {
  return testingLists.reduce((value, { pattern, suffix }) => value.replace(pattern,
    (_, modifiers: string) => modifiers.split(separatorPattern)
      .map((modifier) => `${modifier} ${suffix}`).join(", "),
  ), text);
}
