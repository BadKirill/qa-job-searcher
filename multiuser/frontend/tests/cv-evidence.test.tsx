import { render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { compareRequirement, criteriaFromCv } from "../src/cvEvidence";
import { JobCard } from "../src/Jobs";
import { SearchDiagnostics } from "../src/SearchHistory";
import { searchSkillGroups } from "../src/searchSkills";
import type { Fact, SearchRun } from "../src/types";
import { makeJob } from "./fixtures";

const facts: Fact[] = [
  { id: "role", kind: "role", text: "Product Designer", source: "CV" },
  { id: "skill", text: "Build design systems in Figma.", source: "CV" },
  { id: "negative", text: "No experience with SQL.", source: "CV" },
  { id: "contact", kind: "contact", text: "portfolio @ Python.example", source: "CV" },
];

test("confirmed CV terms retain role and skill evidence without contact or negative signals", () => {
  const one = {
    role_keywords: ["product designer", "designer", "researcher"],
    skill_keywords: ["figma", "python", "sql"],
    focus_qa_keywords: ["design systems", "analytics"],
  };
  expect(criteriaFromCv(facts, [one]).skill_keywords).toEqual(expect.arrayContaining(["Figma", "Design systems"]));
  expect(criteriaFromCv(facts, [one]).skill_keywords).not.toContain("SQL");
  expect(criteriaFromCv(facts, [one]).focus_qa_keywords).toEqual(["design systems"]);
  expect(criteriaFromCv(facts, []).role_keywords).toEqual(["Product Designer"]);
  expect(compareRequirement("Figma", facts)).toEqual({ label: "Совпадает", fact: facts[1] });
  expect(compareRequirement("5 years with Figma", facts)).toMatchObject({ label: "Частично совпадает" });
  expect(compareRequirement("SQL", facts)).toEqual({ label: "Нет подтверждения", fact: null });
});

test("QA specialties yield explicit skills and a comprehensive set of related search criteria", () => {
  const specialties = [{ id: "qa", source: "CV", text: "Specialities: Manual QA, web testing, Android and iOS testing, API testing, test documentation, JavaScript, Cypress, Python, Playwright, Postman, project coordination." }];
  const choices = criteriaFromCv(specialties, [{
    role_keywords: ["manual qa"], focus_qa_keywords: ["api testing"], skill_keywords: ["cypress", "postman", "javascript"],
  }]);
  expect(choices.skill_keywords).toEqual(expect.arrayContaining([
    "Manual testing", "Web testing", "Android testing", "iOS testing", "API testing", "Test documentation",
    "JavaScript", "Cypress", "Python", "Playwright", "Postman", "Project coordination",
  ]));
  const related = choices.relatedSkills.flatMap(({ skills }) => skills);
  expect(related).toEqual(expect.arrayContaining([
    "Regression testing", "Smoke testing", "Sanity testing", "Exploratory testing", "Ad hoc testing",
    "Equivalence partitioning", "Boundary value analysis", "Decision tables", "Pairwise testing",
    "DevTools", "Swagger", "Test plans", "Bug reporting", "Test execution reports", "Real device testing",
    "Push notification testing", "Dependency tracking", "Stakeholder communication", "Release coordination",
  ]));
  expect(related.length).toBeGreaterThan(80);
  const combined = [...choices.skill_keywords, ...related];
  expect(new Set(combined.map((skill) => skill.toLowerCase())).size).toBe(combined.length);
  expect(choices.relatedSkills.map(({ label }) => label)).toEqual(expect.arrayContaining([
    "Ручное тестирование", "Техники тест-дизайна", "Веб-тестирование", "Мобильное тестирование",
    "API-тестирование", "Тестовая документация", "Координация проектов", "Автоматизация тестирования",
  ]));
  expect(compareRequirement("Swagger", specialties)).toEqual({ label: "Нет подтверждения", fact: null });
});

test("localized synonyms are deduplicated and unrelated or negated specialties do not activate groups", () => {
  const choices = criteriaFromCv([
    { id: "manual", source: "CV", text: "Ручное тестирование, smoke-tests, регрессионное тестирование, тест-дизайн." },
    { id: "negated", source: "CV", text: "Нет опыта в тестировании API." },
    { id: "contact", source: "CV", kind: "contact", text: "Mobile testing and project coordination" },
    { id: "unrelated", source: "CV", text: "Web developer and project manager." },
  ], [{ role_keywords: [], focus_qa_keywords: [], skill_keywords: ["test design", "регрессионное тестирование"] }]);
  expect(choices.skill_keywords).toEqual(["Manual testing", "Regression testing", "Smoke testing", "Test design"]);
  expect(choices.relatedSkills.map(({ label }) => label)).toEqual(["Ручное тестирование", "Техники тест-дизайна"]);
});

test("explicit tools from search templates are not truncated after sixteen matches", () => {
  const terms = Array.from({ length: 20 }, (_, index) => `synthetic tool ${index}`);
  const choices = criteriaFromCv([{ id: "tools", source: "CV", text: terms.join(", ") }], [
    { role_keywords: [], focus_qa_keywords: [], skill_keywords: terms },
  ]);
  expect(choices.skill_keywords).toEqual(terms);
  expect(choices.relatedSkills).toEqual([]);
});

test("CV parsing keeps affirmative clauses and expands shared test-list endings", () => {
  const facts = [
    { id: "qa", source: "CV", text: "Run smoke, regression and exploratory tests on web and mobile. API testing, no Swagger, but use Postman and Chrome Developer Tools." },
    { id: "mobile", source: "CV", text: "Android/iOS testing; без досвіду з Python; функціональне й регресійне тестування." },
    { id: "technical", source: "CV", text: "No sanity and compatibility testing experience." },
  ];
  const choices = criteriaFromCv(facts, []);
  expect(choices.skill_keywords).toEqual(expect.arrayContaining([
    "Regression testing", "Smoke testing", "Exploratory testing", "Functional testing", "Android testing", "iOS testing", "API testing", "DevTools", "Postman",
  ]));
  for (const absent of ["Swagger", "Python", "Sanity testing", "Compatibility testing"]) {
    expect(choices.skill_keywords).not.toContain(absent);
  }
  expect(compareRequirement("Exploratory testing", facts)).toEqual({ label: "Совпадает", fact: facts[0] });
  expect(compareRequirement("DevTools", facts)).toEqual({ label: "Совпадает", fact: facts[0] });
  expect(compareRequirement("Swagger", facts)).toEqual({ label: "Нет подтверждения", fact: null });
});

test.each(searchSkillGroups.filter(({ roles }) => roles.length).map(({ label, roles }) => [label, roles[0]]))(
  "suggests skills for the %s family from an explicit position",
  (label, role) => {
    const choices = criteriaFromCv([{ id: "role", text: `Посада: ${role}`, source: "CV" }], []);
    expect(choices.role_keywords).toContain(role);
    const suggested = choices.relatedSkills.find((group) => group.label === label)?.skills ?? [];
    expect(suggested.length).toBeGreaterThan(3);
    expect(suggested.every((skill) => !choices.skill_keywords.includes(skill))).toBe(true);
  },
);

test("CV sections support a role and tools that are absent from every catalog", () => {
  const cv: Fact[] = [
    { id: "role", text: "Role: Build Farm Coordinator", source: "CV" },
    { id: "head", kind: "heading", text: "Навички", source: "CV" },
    { id: "tools", text: "• Custom Queue DSL, Hazelcast JET; no Unused Tool", source: "CV" },
    { id: "experience", text: "Досвід", source: "CV" },
    { id: "job", text: "Led a support team", source: "CV" },
    { id: "inline", text: "Skills: Custom Builder v2", source: "CV" },
    { id: "summary", text: "Coordinated regional distribution", source: "CV" },
  ];
  const choices = criteriaFromCv(cv, []);
  expect(choices.role_keywords).toEqual(["Build Farm Coordinator"]);
  expect(choices.skill_keywords).toEqual(["Custom Queue DSL", "Hazelcast JET", "Custom Builder v2"]);
  expect(choices.relatedSkills).toEqual([]);
});

test("matches localized profession aliases against the original affirmative CV fact", () => {
  const fact = { id: "product", text: "Вела дослідження продукту. Без досвіду з Figma.", source: "CV" };
  const choices = criteriaFromCv([fact], []);
  expect(choices.skill_keywords).toContain("Product discovery");
  expect(choices.skill_keywords).not.toContain("Figma");
  expect(compareRequirement("Product discovery", [fact])).toEqual({ label: "Совпадает", fact });
});

test("comparison distinguishes required and preferred and shows the supporting confirmed fact", async () => {
  const job = makeJob("compare");
  job.details.requirements = ["Figma"];
  job.details.preferred_requirements = ["SQL", "5 years with design systems"];
  render(<JobCard personal job={job} revision={0} tasks={[]} hasTemplate cvFacts={facts}
    onProfile={vi.fn()} onState={vi.fn()} onTask={vi.fn()} />);
  await userEvent.click(screen.getByRole("button", { name: "Показать оценку по блокам" }));
  await userEvent.click(screen.getByText("Сравнить отдельные требования"));
  expect(screen.getByRole("heading", { name: "Обязательные требования" })).toBeVisible();
  expect(screen.getByRole("heading", { name: "Желательные требования" })).toBeVisible();
  const required = screen.getByRole("heading", { name: "Обязательные требования" }).closest("section")!;
  expect(within(required).getByText(facts[1].text, { selector: "blockquote" })).toBeVisible();
  expect(screen.getByText("Нет подтверждения")).toBeVisible();
});

test("small and incomplete runs report the observed limits and exclusion reasons", async () => {
  const base: SearchRun = {
    id: "run", created_at: "2026-12-04T08:00:00Z", completed_at: null, task_status: "ready",
    count: 2, diagnostics: { fetched: 12, duplicates: 3, rejected: { language_unknown: 4, role: 3 },
      retained: 1, archived: 1, applied: 0 },
  };
  const { rerender } = render(<SearchDiagnostics run={base} visibleCount={2} />);
  await userEvent.click(screen.getByText("Как получилась эта выдача"));
  expect(screen.getByText(/Получено 12 объявлений/)).toBeVisible();
  expect(screen.getByText("Рабочий язык не определён · 4")).toBeVisible();
  expect(screen.getByText(/в архиве 1/)).toBeVisible();
  rerender(<SearchDiagnostics run={{ ...base, outcome: "partial" }} visibleCount={2} />);
  expect(screen.getByText(/Часть источников или оригиналов недоступна/)).toBeVisible();
  rerender(<SearchDiagnostics run={{ ...base, diagnostics: undefined }} visibleCount={2} />);
  expect(screen.queryByText("Как получилась эта выдача")).not.toBeInTheDocument();
  rerender(<SearchDiagnostics run={base} visibleCount={12} />);
  const summary = screen.getByText("Как получилась эта выдача");
  expect(within(summary.closest("details")!).getByText(/Получено 12 объявлений/)).not.toBeVisible();
  await userEvent.click(summary);
  expect(screen.getByText(/Получено 12 объявлений/)).toBeVisible();
});

test("empty provider results, saved statuses and absent detail in old runs have separate messages", async () => {
  const base: SearchRun = {
    id: "run", created_at: "2026-12-04T08:00:00Z", completed_at: null, task_status: "ready",
    diagnostics: { fetched: 0, duplicates: 0, rejected: {}, retained: 0, archived: 0, applied: 0 },
  };
  const stats = base.diagnostics!;
  const { rerender } = render(<SearchDiagnostics run={base} visibleCount={0} />);
  await userEvent.click(screen.getByText("Как получилась эта выдача"));
  expect(screen.getByText(/не вернули объявления/)).toBeVisible();
  rerender(<SearchDiagnostics run={{ ...base, diagnostics: { ...stats, fetched: 2, applied: 1 } }} visibleCount={1} />);
  expect(screen.getByText(/Часть совпадений уже/)).toBeVisible();
  rerender(<SearchDiagnostics run={{ ...base, diagnostics: { ...stats, fetched: 2, rejected: { unknown_code: 2 } } }} visibleCount={0} />);
  expect(screen.getByText(/вернули мало объявлений/)).toBeVisible();
  expect(screen.getByText("unknown_code · 2")).toBeVisible();
});
