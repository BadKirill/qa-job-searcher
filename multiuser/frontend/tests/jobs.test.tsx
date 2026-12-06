import { render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { JobCard, Jobs } from "../src/Jobs";
import { makeJob, makeTask, server } from "./fixtures";

it("shows sparse vacancies honestly and renders external descriptions as text", () => {
  const job = makeJob("sparse", {
    company: "",
    location: "",
    salary: null,
    description: "",
    url: "javascript:alert(1)",
    details: {
      qa_types: [],
      languages: [],
      programming_languages: [],
      responsibilities: [],
      requirements: [],
    },
  });
  const props = {
    tasks: [],
    hasTemplate: true,
    onProfile: vi.fn(),
    onState: vi.fn(),
    onTask: vi.fn(),
    revision: 0,
  };
  const { rerender } = render(<JobCard job={job} {...props} />);
  expect(screen.getByText("Компания не указана")).toBeInTheDocument();
  expect(screen.queryByText("Компания из России")).not.toBeInTheDocument();
  expect(screen.getByText("Почему вакансия в выдаче")).toBeInTheDocument();
  expect(screen.getByText("роль: qa engineer")).toBeInTheDocument();
  expect(screen.getByText("Недостаточно данных")).toBeVisible();
  expect(screen.getByText("Ссылка недоступна")).toBeInTheDocument();
  expect(
    screen.getByText(/Полное описание пока недоступно/),
  ).toBeInTheDocument();
  expect(screen.queryByRole("link")).not.toBeInTheDocument();
  expect(screen.queryByText("Что понадобится")).not.toBeInTheDocument();
  rerender(
    <JobCard
      job={{ ...job, company: "Example Company", russian_company: true, description: "<img src=x onerror=steal()>" }}
      {...props}
    />,
  );
  expect(screen.getByText("<img src=x onerror=steal()>")).toBeInTheDocument();
  expect(screen.getByText("Компания из России")).toBeInTheDocument();
  expect(document.querySelector("img")).toBeNull();
});

it("shows a preferred spoken language and preferred skills separately from requirements", async () => {
  const base = makeJob("language-preference");
  render(<JobCard
    job={{
      ...base,
      published_at: "2026-11-01T12:00:00Z",
      updated_at: "2026-11-28T12:00:00Z",
      language_evidence: [
        { kind: "team", languages: ["ru"], evidence: "Команда общается на русском" },
        { kind: "preferred", languages: ["en"], evidence: "English B2 is a plus", level: "B2" },
        { kind: "required", languages: ["uk"], evidence: "Ukrainian B2 required", level: "B2", alternatives: [["uk"]] },
      ],
      details: { ...base.details, requirements: ["SQL"], preferred_requirements: ["Kafka"] },
    }}
    tasks={[]}
    hasTemplate={false}
    onProfile={vi.fn()}
    onState={vi.fn()}
    onTask={vi.fn()}
    revision={0}
  />);
  expect(screen.getByText(/Опубликовано · .* · Обновлено · /)).toBeInTheDocument();
  expect(screen.getByText("Будет плюсом · английский · B2")).toBeInTheDocument();
  expect(screen.getByText("Требуются · украинский · B2")).toHaveAttribute("title", "Ukrainian B2 required");
  await userEvent.click(screen.getByText("Обязанности и требования"));
  expect(screen.getByRole("heading", { name: "Что понадобится" }).parentElement).toHaveTextContent("SQL");
  expect(screen.getByRole("heading", { name: "Будет плюсом" }).parentElement).toHaveTextContent("Kafka");
});

it("shows stale search snapshots and handles missing freshness metadata", async () => {
  const backend = server();
  const props = {
    tab: "active" as const,
    tasks: [],
    hasTemplate: true,
    onProfile: vi.fn(),
    onTask: vi.fn(),
  };
  const { rerender } = render(<Jobs {...props} revision={0} />);
  expect(
    await screen.findByText("Последний поиск:", { exact: false }),
  ).toBeInTheDocument();
  backend.state.lastSearchAt = "2026-10-03T11:00:00Z";
  rerender(<Jobs {...props} revision={1} />);
  expect(
    await screen.findByText(/Просматривается сохранённый снимок/),
  ).toBeInTheDocument();
  backend.state.lastSearchAt = null;
  rerender(<Jobs {...props} revision={2} />);
  expect(
    await screen.findByText("Поиск ещё не завершался"),
  ).toBeInTheDocument();
});

it("surfaces document failure and deduplicates task snapshots", async () => {
  const backend = server();
  const task = makeTask({ status: "ready" });
  const onTask = vi.fn();
  backend.failures.push({
    path: "/jobs/job-1/documents",
    status: 422,
    detail: "Описание неполное",
  });
  render(
    <JobCard
      job={makeJob("job-1", { documents: [task] })}
      tasks={[task]}
      hasTemplate
      onProfile={vi.fn()}
      onState={vi.fn()}
      onTask={onTask}
      revision={0}
    />,
  );
  expect(screen.getAllByText("Готово")).toHaveLength(1);
  await userEvent.click(screen.getByRole("button", { name: "Сделать CV" }));
  expect(await screen.findByRole("alert")).toHaveTextContent(
    "Описание неполное",
  );
  expect(onTask).not.toHaveBeenCalled();
});

it("asks whether the user applied and changes state only after confirmation", async () => {
  const backend = server();
  const onState = vi.fn();
  render(
    <JobCard
      job={backend.state.jobs[0]}
      tasks={[]}
      hasTemplate
      onProfile={vi.fn()}
      onState={onState}
      onTask={vi.fn()}
      revision={0}
    />,
  );
  const link = screen.getByRole("link", {
    name: "Перейти на страницу вакансии",
  });

  await userEvent.click(link);
  const dialog = screen.getByRole("dialog", { name: "Ты откликнулся?" });
  expect(backend.state.jobs[0].applied_at).toBeNull();
  expect(within(dialog).getByRole("button", { name: "Нет" })).toHaveFocus();
  await userEvent.click(within(dialog).getByRole("button", { name: "Нет" }));
  expect(screen.queryByRole("dialog")).not.toBeInTheDocument();
  expect(onState).not.toHaveBeenCalled();

  await userEvent.click(link);
  await userEvent.keyboard("{Escape}");
  expect(screen.queryByRole("dialog")).not.toBeInTheDocument();
  await userEvent.click(link);
  await userEvent.click(screen.getByRole("button", { name: "Да" }));
  await waitFor(() => expect(onState).toHaveBeenCalledOnce());
  expect(backend.state.jobs[0].applied_at).toBeTruthy();
});

it("keeps the application confirmation open when saving fails", async () => {
  const backend = server();
  backend.failures.push({
    path: "/jobs/job-1/state",
    status: 503,
    detail: "Статус не сохранён",
  });
  render(
    <JobCard
      job={backend.state.jobs[0]}
      tasks={[]}
      hasTemplate
      onProfile={vi.fn()}
      onState={vi.fn()}
      onTask={vi.fn()}
      revision={0}
    />,
  );

  await userEvent.click(
    screen.getByRole("link", { name: "Перейти на страницу вакансии" }),
  );
  await userEvent.click(screen.getByRole("button", { name: "Да" }));
  expect(await screen.findByRole("alert")).toHaveTextContent(
    "Статус не сохранён",
  );
  expect(screen.getByRole("dialog", { name: "Ты откликнулся?" })).toBeVisible();
  expect(backend.state.jobs[0].applied_at).toBeNull();
});

it("cancels a pending document, preserving errors when cancellation fails", async () => {
  const backend = server();
  const onTask = vi.fn();
  const task = makeTask();
  render(
    <JobCard
      job={makeJob("job-1", { documents: [task] })}
      tasks={[]}
      hasTemplate
      onProfile={vi.fn()}
      onState={vi.fn()}
      onTask={onTask}
      revision={0}
    />,
  );
  backend.failures.push({
    path: "/tasks/task-1/cancel",
    status: 503,
    detail: "Попробуйте отменить позже",
  });
  await userEvent.click(
    screen.getByRole("button", { name: "Отменить создание" }),
  );
  expect(await screen.findByRole("alert")).toHaveTextContent(
    "Попробуйте отменить позже",
  );
  backend.fetcher.mockImplementationOnce(async () => new Response("{}"));
  await userEvent.click(
    screen.getByRole("button", { name: "Отменить создание" }),
  );
  await waitFor(() => expect(onTask).toHaveBeenCalledOnce());
  expect(screen.queryByRole("alert")).not.toBeInTheDocument();
});

it("deletes a finished document after confirmation and surfaces deletion failures", async () => {
  const backend = server();
  const onTask = vi.fn();
  const task = makeTask({ status: "failed" });
  render(
    <JobCard
      job={makeJob("job-1", { documents: [task] })}
      tasks={[]}
      hasTemplate
      onProfile={vi.fn()}
      onState={vi.fn()}
      onTask={onTask}
      revision={0}
    />,
  );
  backend.failures.push({
    path: "/tasks/task-1",
    status: 503,
    detail: "Не удалось удалить файлы",
  });

  await userEvent.click(screen.getByRole("button", { name: "Удалить" }));
  await userEvent.click(
    screen.getByRole("button", { name: "Удалить документ" }),
  );
  expect(await screen.findByRole("alert")).toHaveTextContent(
    "Не удалось удалить файлы",
  );
  expect(onTask).not.toHaveBeenCalled();

  await userEvent.click(
    screen.getByRole("button", { name: "Удалить документ" }),
  );
  await waitFor(() => expect(onTask).toHaveBeenCalledOnce());
  expect(screen.queryByRole("alert")).not.toBeInTheDocument();
  expect(backend.calls.at(-1)).toMatchObject({
    path: "/tasks/task-1",
    method: "DELETE",
  });
});

it("handles a jobs endpoint outage and reloads after explicit retry", async () => {
  const backend = server();
  backend.failures.push({
    path: "/jobs",
    status: 503,
    detail: "Поиск временно недоступен",
  });
  render(
    <Jobs
      tab="active"
      tasks={[]}
      hasTemplate
      revision={0}
      onProfile={vi.fn()}
      onTask={vi.fn()}
    />,
  );
  await screen.findByText("Поиск временно недоступен");
  await userEvent.click(screen.getByRole("button", { name: "Повторить" }));
  await screen.findByText(/11 вакансий/);
  expect(screen.queryByRole("alert")).not.toBeInTheDocument();
});

it("compresses long pagination without hiding the first or last pages", async () => {
  const backend = server();
  backend.state.jobs = Array.from({ length: 101 }, (_, index) =>
    makeJob(`j-${index}`),
  );
  render(
    <Jobs
      tab="active"
      tasks={[]}
      hasTemplate
      revision={0}
      onProfile={vi.fn()}
      onTask={vi.fn()}
    />,
  );
  const last = await screen.findByRole("button", { name: "Страница 11" });
  expect(screen.getByText("…")).toBeInTheDocument();
  await userEvent.click(last);
  await screen.findByText("Страница 11 из 11");
  expect(
    screen.getByRole("button", { name: "Следующая страница" }),
  ).toBeDisabled();
  expect(screen.getByRole("button", { name: "Страница 1" })).toBeEnabled();
});

it("keeps imported incomplete vacancies readable and prevents document generation until refreshed", async () => {
  server();
  const onTask = vi.fn();
  const props = {
    tasks: [],
    hasTemplate: true,
    onProfile: vi.fn(),
    onState: vi.fn(),
    onTask,
    revision: 0,
  };
  const historical = makeJob("historical", {
    needs_refresh: true,
    description: "",
  });
  const { rerender } = render(<JobCard job={historical} {...props} />);
  expect(screen.getByRole("alert")).toHaveTextContent(
    "Историческая вакансия без описания",
  );
  const cv = screen.getByRole("button", { name: "Сделать CV" });
  const letter = screen.getByRole("button", { name: "Сделать кавер леттер" });
  expect(cv).toBeDisabled();
  expect(letter).toBeDisabled();
  await userEvent.click(cv);
  await userEvent.click(letter);
  expect(onTask).not.toHaveBeenCalled();
  expect(
    screen.getByRole("link", { name: /Перейти на страницу вакансии/ }),
  ).toHaveAttribute("href", historical.url);
  rerender(
    <JobCard
      job={{
        ...historical,
        needs_refresh: false,
        description: "Refreshed description",
      }}
      {...props}
    />,
  );
  expect(screen.queryByRole("alert")).not.toBeInTheDocument();
  expect(screen.getByRole("button", { name: "Сделать CV" })).toBeEnabled();
  expect(
    screen.getByRole("button", { name: "Сделать кавер леттер" }),
  ).toBeEnabled();
});
