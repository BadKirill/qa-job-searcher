import { act, render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { Chat } from "../src/Chat";
import { TaskStatus } from "../src/components";
import { JobCard } from "../src/Jobs";
import { LocaleContext, translate } from "../src/locale";
import { makeJob, makeTask, server } from "./fixtures";

it("pins the displayed snapshot for generation and discussion from a job card", async () => {
  const backend = server();
  render(
    <JobCard
      snapshotId="historical-snapshot"
      job={makeJob("job-1")}
      tasks={[makeTask({ status: "ready" })]}
      hasTemplate
      revision={0}
      onProfile={vi.fn()}
      onState={vi.fn()}
      onTask={vi.fn()}
    />,
  );
  await userEvent.click(screen.getByRole("button", { name: "Сделать CV" }));
  expect(
    backend.calls.find((call) => call.path.endsWith("/documents"))?.body,
  ).toMatchObject({ kind: "cv", snapshot_id: "historical-snapshot" });
  await userEvent.click(screen.getByRole("button", { name: /доработать/ }));
  await screen.findByText("Здесь сохранится ваш диалог.");
  expect(
    backend.calls.find((call) => call.path === "/conversations")?.body,
  ).toEqual({ job_id: "job-1", snapshot_id: "historical-snapshot" });
});

it("regenerates against the conversation and snapshot selected by the user", async () => {
  const backend = server();
  render(
    <Chat jobId="job-1" snapshotId="old" documentKind="cv" revision={0} />,
  );
  await screen.findByText("Здесь сохранится ваш диалог.");
  await userEvent.click(
    screen.getByRole("button", { name: "Сгенерировать заново" }),
  );
  await screen.findByText("Повторная генерация запущена.");
  expect(
    backend.calls.find((call) => call.path.endsWith("/documents"))?.body,
  ).toMatchObject({
    kind: "cv",
    language: "en",
    snapshot_id: "old",
    conversation_id: "conversation-1",
  });
});

it("clears another version's messages and unsent input while its conversation loads", async () => {
  const backend = server();
  backend.state.messages = [
    {
      id: "old-message",
      role: "user",
      text: "Original instructions",
      created_at: "2026-10-03",
    },
  ];
  const { rerender } = render(
    <Chat jobId="job-1" snapshotId="old" revision={0} />,
  );
  await screen.findByText("Original instructions");
  await userEvent.type(screen.getByRole("textbox"), "Unsent old instruction");
  let finish!: (value: Response) => void;
  backend.fetcher.mockImplementationOnce(
    () =>
      new Promise<Response>((resolve) => {
        finish = resolve;
      }),
  );
  rerender(<Chat jobId="job-1" snapshotId="new" revision={0} />);
  expect(screen.queryByText("Original instructions")).not.toBeInTheDocument();
  expect(screen.getByRole("textbox")).toHaveValue("");
  expect(screen.getByRole("textbox")).toBeDisabled();
  backend.state.messages = [];
  await act(async () =>
    finish(new Response(JSON.stringify({ id: "new-conversation" }))),
  );
  await screen.findByText("Здесь сохранится ваш диалог.");
  expect(screen.getByRole("textbox")).toBeEnabled();
});

it("shows the template and vacancy pinned to a document with safe legacy fallbacks", () => {
  const task = makeTask({
    input_summary: {
      template_id: "private-template-id",
      template_version: "private-version-id",
      template_filename: "Original Designer.docx",
      confirmed_at: "2026-10-03T10:00:00Z",
      job_title: "Product Designer",
      job_version: { snapshot_id: "private-snapshot", content_hash: "hash" },
    },
  });
  const { rerender } = render(<TaskStatus task={task} />);
  expect(screen.getByText(/Эталон: Original Designer.docx/)).toHaveTextContent("подтверждён");
  expect(screen.getByText("Вакансия: Product Designer")).toBeInTheDocument();
  expect(screen.getByText("Версия вакансии закреплена")).toBeInTheDocument();
  expect(screen.queryByText(/private-/)).not.toBeInTheDocument();
  rerender(
    <TaskStatus
      task={{
        ...task,
        input_summary: {
          template_id: "",
          template_version: "",
          template_filename: "",
          confirmed_at: null,
          job_title: "",
          job_version: null,
        },
      }}
    />,
  );
  expect(screen.getByText("Эталон: CV")).toBeInTheDocument();
  rerender(<TaskStatus task={makeTask()} />);
  expect(screen.queryByText(/Эталон:/)).not.toBeInTheDocument();
});

it("explains a historical vacancy verification failure and preserves the explicit saved-description action", async () => {
  const task = makeTask({
    status: "needs_input",
    result: { posting_confirmation: true },
    error: "Оригинал недоступен или изменился. Проверьте сохранённое описание.",
    input_summary: { template_filename: "Confirmed CV.pdf", confirmed_at: "2026-10-03T10:00:00Z" },
  });
  const useSaved = vi.fn();
  render(<TaskStatus task={task} onUseSaved={useSaved} />);
  expect(screen.getByText("Проверьте описание вакансии")).toBeInTheDocument();
  expect(screen.getByText("Не удалось подтвердить оригинал вакансии.")).toBeInTheDocument();
  expect(screen.getByText(/Эталон: Confirmed CV.pdf · подтверждён/)).toBeInTheDocument();
  expect(useSaved).not.toHaveBeenCalled();
  await userEvent.click(screen.getByRole("button", { name: "Создать по сохранённому описанию" }));
  expect(useSaved).toHaveBeenCalledOnce();
});

it("localizes a vacancy verification failure and keeps discussion available without saved text", async () => {
  const task = makeTask({
    kind: "cover_letter",
    status: "needs_input",
    result: { posting_confirmation: true },
    error: "Не удалось подтвердить оригинал вакансии.",
  });
  const discuss = vi.fn();
  render(
    <LocaleContext.Provider value={{ locale: "en", t: translate.bind(null, "en") }}>
      <TaskStatus task={task} onDiscuss={discuss} />
    </LocaleContext.Provider>,
  );
  expect(screen.getByText("Check the job description")).toBeInTheDocument();
  expect(screen.getByText("Couldn't verify the original job listing.")).toBeInTheDocument();
  expect(screen.queryByRole("button", { name: "Generate from the saved description" })).not.toBeInTheDocument();
  await userEvent.click(screen.getByRole("button", { name: /Discuss with/ }));
  expect(discuss).toHaveBeenCalledOnce();
});

it("preserves the ordinary status and message when generation needs candidate details", () => {
  const task = makeTask({ status: "needs_input", error: "Подтвердите стаж работы." });
  render(<TaskStatus task={task} />);
  expect(screen.getByText("Нужны данные")).toBeInTheDocument();
  expect(screen.getByText("Подтвердите стаж работы.")).toBeInTheDocument();
  expect(screen.queryByText("Проверьте описание вакансии")).not.toBeInTheDocument();
});
