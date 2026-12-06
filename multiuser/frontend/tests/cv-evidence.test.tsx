import { render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { compareRequirement, criteriaFromCv } from "../src/cvEvidence";
import { JobCard } from "../src/Jobs";
import { SearchDiagnostics } from "../src/SearchHistory";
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
  expect(criteriaFromCv(facts, [one]).skill_keywords).toEqual(["figma"]);
  expect(criteriaFromCv(facts, [one]).focus_qa_keywords).toEqual(["design systems"]);
  expect(criteriaFromCv(facts, []).role_keywords).toEqual(["Product Designer"]);
  expect(compareRequirement("Figma", facts)).toEqual({ label: "Совпадает", fact: facts[1] });
  expect(compareRequirement("5 years with Figma", facts)).toMatchObject({ label: "Частично совпадает" });
  expect(compareRequirement("SQL", facts)).toEqual({ label: "Нет подтверждения", fact: null });
});

test("comparison distinguishes required and preferred and shows the supporting confirmed fact", async () => {
  const job = makeJob("compare");
  job.details.requirements = ["Figma"];
  job.details.preferred_requirements = ["SQL", "5 years with design systems"];
  render(<JobCard personal job={job} revision={0} tasks={[]} hasTemplate cvFacts={facts}
    onProfile={vi.fn()} onState={vi.fn()} onTask={vi.fn()} />);
  await userEvent.click(screen.getByText("Подробнее о вакансии"));
  await userEvent.click(screen.getByText("Сравнить с моим CV"));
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
