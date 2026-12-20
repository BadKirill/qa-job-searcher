import { render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { JobMatch } from "../src/JobMatch";
import { LocaleContext, translate } from "../src/locale";
import type { JobMatchAssessment } from "../src/types";

test.each([
  [10, "excellent", "Очень хорошее совпадение"],
  [9, "excellent", "Очень хорошее совпадение"],
  [8, "good", "Хорошее совпадение"],
  [7, "good", "Хорошее совпадение"],
  [6, "above", "Совпадение выше среднего"],
  [5, "average", "Среднее совпадение"],
  [4, "below", "Совпадение ниже среднего"],
  [3, "low", "Низкое совпадение"],
  [2, "poor", "Плохое совпадение"],
  [1, "poor", "Плохое совпадение"],
])("score %i sets the ring length and label in the summary and the corresponding section", async (score, band, label) => {
  render(<JobMatch hasTemplate assessment={{ score, blocks: [
    { key: "skills", score, cv: ["Playwright"], vacancy: ["Playwright"], explanation: "Проверка навыков" },
  ] }} />);
  const total = screen.getByRole("img", { name: `${score} из 10` });
  expect(total).toHaveAttribute("data-band", band);
  expect(total.querySelector("circle[stroke-dasharray]")).toHaveAttribute("stroke-dasharray", `${score} 10`);
  expect(screen.getByText(label)).toBeVisible();
  await userEvent.click(screen.getByRole("button", { name: "Показать оценку по блокам" }));
  const row = screen.getByRole("region", { name: "Навыки" });
  const section = within(row).getByRole("img", { name: `${score} из 10. ${label}` });
  expect(section).toHaveAttribute("data-band", band);
  expect(section.querySelector("circle[stroke-dasharray]")).toHaveAttribute("stroke-dasharray", `${score} 10`);
});

test("expands the evidence and calculation with the keyboard and keeps unknown blocks out of the mean", async () => {
  const assessment: JobMatchAssessment = { score: 8, blocks: [
    { key: "role", score: 10, cv: ["Manual QA Engineer"], vacancy: ["QA Engineer"], explanation: "Совпадает по роли" },
    { key: "experience", score: 6, cv: ["3 years in QA", "Tested a banking app"], vacancy: ["5+ years in QA"], explanation: "3 года из 5" },
    { key: "skills", score: null, cv: ["Postman"], vacancy: [], explanation: "Вакансия без списка инструментов" },
    { key: "languages", score: null, cv: [], vacancy: ["English B2"], explanation: "Нужны сведения о языке в CV" },
  ] };
  const user = userEvent.setup();
  render(<JobMatch hasTemplate assessment={assessment} />);
  const button = screen.getByRole("button", { name: "Показать оценку по блокам" });
  expect(button).toHaveAttribute("aria-expanded", "false");
  expect(screen.queryByRole("region", { name: "Оценка совпадения" })).not.toBeInTheDocument();
  await user.tab();
  expect(button).toHaveFocus();
  await user.keyboard("{Enter}");
  expect(button).toHaveAccessibleName("Скрыть оценку по блокам");
  expect(button).toHaveAttribute("aria-expanded", "true");
  const panel = screen.getByRole("region", { name: "Оценка совпадения" });
  expect(panel.id).toBe(button.getAttribute("aria-controls"));
  expect(within(panel).getByText(/В расчёте 2 из 4 блоков/)).toBeVisible();
  expect(within(panel).getByText("(10 + 6) ÷ 2 → 8 из 10")).toBeVisible();
  const experience = within(panel).getByRole("region", { name: "Опыт работы" });
  expect(within(experience).getByText("В вашем CV").nextElementSibling).toHaveTextContent("3 years in QATested a banking app");
  expect(within(experience).getByText("В вакансии").nextElementSibling).toHaveTextContent("5+ years in QA");
  expect(within(experience).getByText("3 года из 5")).toBeVisible();
  const skills = within(panel).getByRole("region", { name: "Навыки" });
  expect(within(skills).getByText("В описании не указано")).toBeVisible();
  const languages = within(panel).getByRole("region", { name: "Языки" });
  expect(within(languages).getByText("Подтверждённых сведений нет")).toBeVisible();
  expect(within(languages).getByRole("img", { name: "Недостаточно данных" })).toHaveTextContent("—");
  await user.keyboard(" ");
  expect(button).toHaveAttribute("aria-expanded", "false");
  expect(panel).not.toBeVisible();
});

test("shows what is needed when a vacancy has no numerical assessment", async () => {
  const { rerender } = render(<JobMatch hasTemplate={false} />);
  expect(screen.getByText("Недостаточно данных")).toBeVisible();
  expect(screen.getByRole("img")).toHaveAttribute("data-band", "unknown");
  await userEvent.click(screen.getByRole("button", { name: "Показать оценку по блокам" }));
  expect(screen.getByText("Для оценки загрузите и подтвердите CV в профиле.")).toBeVisible();
  rerender(<JobMatch hasTemplate assessment={{ score: null, blocks: [] }} />);
  expect(screen.getByText(/Общий балл появится/)).toBeVisible();
});

test("shows the target role with the original vacancy title and CV evidence", async () => {
  const assessment: JobMatchAssessment = { score: 8, target_role: "SDET", blocks: [
    { key: "role", score: 8, cv: ["QA Automation Engineer"], vacancy: ["SDET / Backend Engineer"], explanation: "Близкая роль" },
    { key: "skills", score: 8, cv: ["Playwright"], vacancy: ["Playwright"], explanation: "Подтверждён навык" },
  ] };
  const { rerender } = render(<JobMatch hasTemplate assessment={assessment} />);
  await userEvent.click(screen.getByRole("button", { name: "Показать оценку по блокам" }));
  const role = screen.getByRole("region", { name: "Роль" });
  expect(within(role).getByText("Целевая роль: SDET")).toBeVisible();
  expect(within(role).getByText("В вашем CV").nextElementSibling).toHaveTextContent("QA Automation Engineer");
  expect(within(role).getByText("В вакансии").nextElementSibling).toHaveTextContent("SDET / Backend Engineer");
  expect(within(screen.getByRole("region", { name: "Навыки" })).queryByText(/Целевая роль/)).not.toBeInTheDocument();

  rerender(<JobMatch hasTemplate assessment={{ ...assessment, target_role: null }} />);
  expect(within(role).queryByText(/Целевая роль/)).not.toBeInTheDocument();
});

test("an unmet mandatory requirement takes precedence over a rounded 10", async () => {
  const assessment: JobMatchAssessment = { score: 10, blocks: [
    { key: "role", score: 10, cv: ["QA Engineer"], vacancy: ["QA Engineer"], explanation: "Совпадает по роли" },
    { key: "experience", score: 10, required_status: "met", cv: ["6 years"], vacancy: ["5 years"], explanation: "Достаточный стаж" },
    { key: "skills", score: 10, required_status: "met", cv: ["Playwright"], vacancy: ["Playwright"], explanation: "Подтверждён навык" },
    { key: "languages", score: 8, required_status: "below", cv: ["English B2"], vacancy: ["English C1"], explanation: "На одну ступень ниже" },
  ] };
  render(<JobMatch hasTemplate assessment={assessment} />);
  expect(screen.getByText("Есть невыполненные обязательные требования")).toBeVisible();
  expect(screen.getByRole("img", { name: "Среднее 10 из 10" })).toHaveAttribute("data-band", "unknown");
  expect(screen.queryByText("Очень хорошее совпадение")).not.toBeInTheDocument();
  expect(screen.getByText("Оценено 4 из 4 блоков")).toBeVisible();
  await userEvent.click(screen.getByRole("button", { name: "Показать оценку по блокам" }));
  expect(screen.getByText("(10 + 10 + 10 + 8) ÷ 4 → 10 из 10")).toBeVisible();
  const languages = screen.getByRole("region", { name: "Языки" });
  expect(within(languages).getByText("Обязательное требование не выполнено")).toBeVisible();
  expect(within(languages).getByRole("img", { name: "8 из 10. Хорошее совпадение" })).toHaveAttribute("data-band", "good");
  expect(within(screen.getByRole("region", { name: "Навыки" })).getByText("Обязательные требования подтверждены")).toBeVisible();
});

test("mandatory requirements without evidence are displayed separately from confirmed evidence", async () => {
  const assessment: JobMatchAssessment = { score: 10, blocks: [
    { key: "role", score: 10, cv: ["QA Engineer"], vacancy: ["QA Engineer"], explanation: "Совпадает по роли" },
    { key: "experience", score: null, required_status: "unconfirmed", cv: [], vacancy: ["5 years"], explanation: "Стаж не указан" },
    { key: "skills", score: 10, cv: ["Playwright"], vacancy: ["Playwright"], explanation: "Подтверждён навык" },
    { key: "languages", score: null, cv: [], vacancy: [], explanation: "Языки не указаны" },
  ] };
  const { rerender } = render(<JobMatch hasTemplate assessment={assessment} />);
  expect(screen.getByText("Есть обязательные требования без подтверждения")).toBeVisible();
  expect(screen.getByText("Оценено 2 из 4 блоков")).toBeVisible();
  expect(screen.getByRole("img", { name: "Среднее 10 из 10" })).toHaveAttribute("data-band", "unknown");
  await userEvent.click(screen.getByRole("button", { name: "Показать оценку по блокам" }));
  expect(within(screen.getByRole("region", { name: "Опыт работы" })).getByText("Обязательное требование не подтверждено")).toBeVisible();
  expect(screen.queryByRole("region", { name: "Требования для ручной проверки" })).not.toBeInTheDocument();

  rerender(<JobMatch hasTemplate assessment={{ ...assessment, blocks: assessment.blocks.filter((block) => block.key !== "experience"),
    unchecked_requirements: ["Bachelor’s degree in Computer Science is required"],
  }} />);
  expect(screen.getByText("Есть обязательные требования без подтверждения")).toBeVisible();
  const unchecked = screen.getByRole("region", { name: "Требования для ручной проверки" });
  expect(within(unchecked).getByText("Bachelor’s degree in Computer Science is required")).toBeVisible();
});

test("an assessed role alone is visible without a total score or formula", async () => {
  render(<JobMatch hasTemplate belowThreshold assessment={{ score: null, blocks: [
    { key: "role", score: 10, cv: ["QA Engineer"], vacancy: ["QA Engineer"], explanation: "Совпадает по роли" },
  ] }} />);
  expect(screen.getByText("Оценена только роль")).toBeVisible();
  expect(screen.queryByText("Ниже вашего порога")).not.toBeInTheDocument();
  const unknown = screen.getByRole("img", { name: "Недостаточно данных" });
  expect(unknown).toHaveTextContent("—");
  expect(unknown.querySelector("circle[stroke-dasharray]")).toBeNull();
  await userEvent.click(screen.getByRole("button", { name: "Показать оценку по блокам" }));
  expect(screen.getByText(/Оценка роли показана отдельно/)).toBeVisible();
  expect(within(screen.getByRole("region", { name: "Роль" })).getByRole("img", { name: "10 из 10. Очень хорошее совпадение" })).toBeVisible();
  expect(screen.queryByText(/→/)).not.toBeInTheDocument();
});


test("localizes the CV match explanation and preserves the original evidence", async () => {
  const assessment: JobMatchAssessment = { score: 8, target_role: "QA Engineer", blocks: [
    {
      key: "role", score: 10, cv: ["Инженер по тестированию"], vacancy: ["Тестировщик"],
      explanation: "Оценивается выбранная роль «QA Engineer». Подтверждена та же должность.",
    },
    {
      key: "skills", score: 6, required_status: "below", cv: ["Тестировал API"], vacancy: ["Опыт тестирования API и Selenium"],
      explanation: "Полностью подтверждено 1 из 2 групп навыков (обязательных). С учётом частичных совпадений зачтено 1.25 групп.",
      skill_requirements: [{ requirement: "Опыт тестирования API и Selenium", status: "partial", cv: ["Тестировал API"] }],
    },
  ] };
  render(
    <LocaleContext.Provider value={{ locale: "en", t: translate.bind(null, "en") }}>
      <JobMatch hasTemplate belowThreshold assessment={assessment} />
    </LocaleContext.Provider>,
  );

  expect(screen.getByText("Some required qualifications are unmet")).toBeVisible();
  expect(screen.getByText("Average score")).toBeVisible();
  expect(screen.getByRole("img", { name: "Average 8 out of 10" })).toHaveAttribute("data-band", "unknown");
  expect(screen.getByText("Below your threshold")).toBeVisible();
  await userEvent.click(screen.getByRole("button", { name: "Show score breakdown" }));
  const role = screen.getByRole("region", { name: "Role" });
  expect(within(role).getByText("Target role: QA Engineer")).toBeVisible();
  expect(within(role).getByText("Инженер по тестированию")).toBeVisible();
  expect(within(role).getByText("Тестировщик")).toBeVisible();
  expect(within(role).getByText("The selected role, “QA Engineer,” is being assessed. The same role is confirmed.")).toBeVisible();
  const skills = screen.getByRole("region", { name: "Skills" });
  const table = within(skills).getByRole("table", { name: "Skill comparison" });
  for (const [label, evidence] of [
    ["In your CV", "Тестировал API"],
    ["In the posting", "Опыт тестирования API и Selenium"],
  ]) {
    expect(within(table).getByRole("columnheader", { name: label })).toBeVisible();
    const cell = within(table).getByRole("cell", { name: new RegExp(`^${evidence}`) });
    expect(within(cell).getByText(label)).toHaveAttribute("aria-hidden", "true");
    expect(within(cell).getByText(evidence, { exact: true })).toBeVisible();
  }
  expect(within(skills).getByText("Fully confirmed 1 of 2 required skill groups. Partial matches bring the total to 1.25 groups.")).toBeVisible();
});

test("pairs every skill requirement with its CV evidence and shows partial and optional results", async () => {
  const assessment: JobMatchAssessment = { score: 8, blocks: [{
    key: "skills",
    score: 8,
    cv: ["Legacy skill quote"],
    vacancy: ["Legacy skill requirement"],
    explanation: "Два требования сопоставлены с опытом.",
    skill_requirements: [
      {
        requirement: "QA-процессы и регрессионное тестирование",
        status: "met",
        cv: ["Built the QA process.", "Performed manual and regression testing."],
        explanation: "Опыт создания QA-процессов и практического тестирования.",
      },
      {
        requirement: "Jira или аналоги на продвинутом уровне",
        status: "partial",
        cv: ["Used Linear to track defects."],
      },
      { requirement: "Опыт работы с Unity", status: "unconfirmed", cv: [], optional: true },
    ],
  }] };
  render(<JobMatch hasTemplate assessment={assessment} />);
  await userEvent.click(screen.getByRole("button", { name: "Показать оценку по блокам" }));
  const table = screen.getByRole("table", { name: "Сопоставление навыков" });
  expect(within(table).getByRole("columnheader", { name: "В вашем CV" })).toBeVisible();
  const process = within(table).getByRole("row", { name: /QA-процессы и регрессионное тестирование/ });
  expect(within(process).getByRole("cell", { name: /Built the QA process/ })).toHaveTextContent("Performed manual and regression testing.");
  expect(within(process).getByText("Опыт создания QA-процессов и практического тестирования.")).toBeVisible();
  expect(within(process).getByText("Подтверждено", { exact: true })).toBeVisible();
  const tools = within(table).getByRole("row", { name: /Jira или аналоги/ });
  expect(within(tools).getByText("Used Linear to track defects.")).toBeVisible();
  expect(within(tools).getByText("Частично подтверждено")).toBeVisible();
  const unity = within(table).getByRole("row", { name: /Unity/ });
  expect(within(unity).getByText("Желательно ·")).toBeVisible();
  expect(within(unity).getByText("Сведений недостаточно")).toBeVisible();
  expect(within(unity).getByText("Подтверждённых сведений нет")).toBeVisible();
  expect(screen.queryByText(/Legacy skill/)).not.toBeInTheDocument();
});
