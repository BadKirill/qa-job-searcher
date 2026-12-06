import catalog from "../../src/qa_job_bot/qa_search_skills.json";

const vocabulary = catalog.groups.flatMap(({ skills }) => skills);
const skillsByLabel = new Map(vocabulary.map((terms) => [terms[0], terms]));

export const qaVocabulary = vocabulary;
export const qaSkillGroups = catalog.groups.map(({ specialties, ...group }) => ({
  ...group,
  specialties: specialties.map((label) => skillsByLabel.get(label)!),
}));

const listSeparator = String.raw`(?:\s*[,/&]\s*(?:(?:and|or|и|или|та|або|й)\s+)?|\s+(?:and|or|и|или|та|або|й)\s+)`;
const separatorPattern = new RegExp(listSeparator, "iu");
const testingLists = Object.entries(catalog.testing_lists).map(([suffix, values]) => {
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
