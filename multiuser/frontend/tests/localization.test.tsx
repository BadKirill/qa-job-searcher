import { act, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { App } from "../src/App";
import { JobCard } from "../src/Jobs";
import { Profile } from "../src/Profile";
import { LocaleContext, readGuestLocale, translate, writeGuestLocale, type Locale } from "../src/locale";
import { formatCreatedAt } from "../src/components";
import { makeJob, server } from "./fixtures";

const languageTrigger = () => screen.getByRole("button", { name: /Язык интерфейса|Interface language/ });
const languageMenu = () => screen.getByRole("menu", { name: /Язык интерфейса|Interface language/ });
const selectLanguage = async (name: "Русский" | "English") => {
  await userEvent.click(languageTrigger());
  await userEvent.click(within(languageMenu()).getByRole("menuitemradio", { name }));
};
const response = (data: unknown, status = 200) => new Response(JSON.stringify(data), { status });
const provider = (locale: Locale, child: React.ReactNode) => (
  <LocaleContext.Provider value={{ locale, t: translate.bind(null, locale) }}>{child}</LocaleContext.Provider>
);

beforeEach(() => {
  localStorage.removeItem("getcareer.interface-locale");
});

it("translates a CV rejection next to the upload button and clears it on retry", async () => {
  const { fetcher } = server();
  const detail = "В PDF несколько колонок. Загрузите одноколоночный PDF или DOCX.";
  fetcher.mockResolvedValueOnce(response({ code: "pdf_columns", detail, fields: { file: detail } }, 422));
  const profile = <Profile profile={{ active: null, drafts: [] }} revision={0} onChange={vi.fn()} />;
  const { rerender } = render(provider("en", profile));
  const file = new File(["test"], "cv.pdf", { type: "application/pdf" });
  await userEvent.upload(screen.getByLabelText("CV template file"), file);
  const button = screen.getByRole("button", { name: "Set up CV template" });
  expect(await screen.findByRole("alert")).toHaveTextContent("This PDF has multiple columns.");
  expect(button).toHaveAccessibleDescription("This PDF has multiple columns. Upload a single-column PDF or a DOCX file.");
  expect(button).toHaveFocus();
  rerender(provider("ru", profile));
  expect(button).toHaveAccessibleDescription(detail);
  await userEvent.upload(screen.getByLabelText("Файл эталонного CV"), file);
  await screen.findByRole("heading", { name: "Факты из вашего CV" });
  expect(button).not.toHaveAttribute("aria-invalid");
  expect(screen.queryByRole("alert")).not.toBeInTheDocument();
});

it("keeps untranslated data intact and formats dynamic validation in the selected locale", () => {
  expect(translate("en", "Минимум 12 символов.")).toBe("Use at least 12 characters.");
  expect(translate("en", "Максимум 256 символов.")).toBe("Use up to 256 characters.");
  expect(translate("en", "Максимум 8 значений.")).toBe("Enter up to 8 values.");
  expect(translate("en", "Введите целое число от 1 до 10.")).toBe("Enter a whole number between 1 and 10.");
  expect(translate("ru", "Введите целое число от 1 до 10.")).toBe("Введите целое число от 1 до 10.");
  expect(translate("en", "роль: qa engineer")).toBe("Role: qa engineer");
  expect(translate(
    "en",
    "Третье место закреплено за бета-тестером. Владелец может пригласить ещё одного после активации трёх аккаунтов.",
  )).toBe("The third place is reserved for a beta tester. The owner can invite another beta tester once all three accounts are active.");
  expect(translate(
    "en",
    "Четвёртое место закреплено за бета-тестером. Владелец может пригласить ещё одного, когда первые три аккаунта активны и четвёртый включён.",
  )).toBe("The fourth place is reserved for a beta tester. The owner can invite another beta tester when the first three accounts are active and the fourth account is enabled.");
  expect(translate(
    "en",
    "Владелец может пригласить шестого участника, когда первые три аккаунта активны, а четвёртый и пятый включены.",
  )).toBe("The owner can invite a sixth participant when the first three accounts are active and the fourth and fifth accounts are enabled.");
  expect(translate(
    "en",
    "Все шесть мест закрытого пилота зарезервированы. Для расширения нужна проверка двух основных аккаунтов.",
  )).toBe("All six private pilot places are reserved. Verify the two primary accounts to invite more people.");
  expect(translate("en", "Именованная компания")).toBe("Именованная компания");
  expect(translate("en", "toString")).toBe("toString");
  expect(formatCreatedAt("invalid", "en")).toBe("Creation time unknown");
  expect(formatCreatedAt("2026-01-02T12:00:00", "en")).toMatch(/02\/01\/2026/);
});

it("starts in English, keeps a guest choice through remount and tolerates unavailable storage", async () => {
  const backend = server();
  backend.state.session = { authenticated: false, setup_required: false, account_mode: true };
  const view = render(<App />);
  await screen.findByRole("heading", { name: "Sign in to getCareer" });
  expect(document.documentElement.lang).toBe("en");
  expect(document.title).toBe("getCareer · Job search");
  expect(readGuestLocale()).toBe("en");
  await selectLanguage("Русский");
  expect(readGuestLocale()).toBe("ru");
  view.unmount();
  render(<App />);
  await screen.findByRole("heading", { name: "Вход в getCareer" });
  expect(document.documentElement.lang).toBe("ru");
  localStorage.setItem("getcareer.interface-locale", "es");
  expect(readGuestLocale()).toBe("en");
  vi.spyOn(Storage.prototype, "getItem").mockImplementation(() => { throw new Error("blocked"); });
  vi.spyOn(Storage.prototype, "setItem").mockImplementation(() => { throw new Error("blocked"); });
  expect(readGuestLocale()).toBe("en");
  await selectLanguage("English");
  expect(document.documentElement.lang).toBe("en");
  expect(() => writeGuestLocale("ru")).not.toThrow();
});

it("lists English first and moves focus through the visible language order", async () => {
  const backend = server();
  backend.state.session = { authenticated: false, setup_required: false, account_mode: true };
  const user = userEvent.setup();
  render(<App />);
  await screen.findByRole("heading", { name: "Sign in to getCareer" });
  const trigger = languageTrigger();
  trigger.focus();
  await user.keyboard("{Enter}");
  const russian = () => within(languageMenu()).getByRole("menuitemradio", { name: "Русский" });
  const english = () => within(languageMenu()).getByRole("menuitemradio", { name: "English" });
  expect(within(languageMenu()).getAllByRole("menuitemradio")).toEqual([english(), russian()]);
  expect(trigger).toHaveAttribute("aria-expanded", "true");
  expect(english()).toHaveAttribute("aria-checked", "true");
  expect(english()).toHaveFocus();

  await user.keyboard("{ArrowDown}");
  expect(russian()).toHaveFocus();
  await user.keyboard("{ArrowDown}");
  expect(english()).toHaveFocus();
  await user.keyboard("{End}");
  expect(russian()).toHaveFocus();
  await user.keyboard("{Home}");
  expect(english()).toHaveFocus();
  await user.keyboard("{Escape}");
  expect(trigger).toHaveFocus();
  expect(trigger).toHaveAttribute("aria-expanded", "false");

  await user.keyboard("{ArrowDown}");
  expect(english()).toHaveFocus();
  await user.keyboard("{Escape}");
  await user.keyboard("{ArrowUp}");
  expect(russian()).toHaveFocus();
  await user.tab();
  expect(screen.queryByRole("menu")).not.toBeInTheDocument();
  expect(trigger).not.toHaveFocus();

  await user.click(trigger);
  await user.click(trigger);
  expect(trigger).toHaveAttribute("aria-expanded", "false");
  await user.click(trigger);
  fireEvent.pointerDown(document.body);
  expect(trigger).toHaveAttribute("aria-expanded", "false");
  expect(trigger).toHaveTextContent("EN");
});

it("defaults an account to English and keeps the current locale when saving fails", async () => {
  const backend = server();
  const user = { id: "member", login: "member", display_name: "Member", role: "user" as const };
  backend.state.session = { ...backend.state.session, user, locale: null };
  const baseFetch = window.fetch;
  let finishSave: (result: Response) => void = () => undefined;
  const requests: unknown[] = [];
  vi.stubGlobal("fetch", (url: string, init: RequestInit) => {
    if (url !== "/api/account/locale") return baseFetch(url, init);
    requests.push(JSON.parse(String(init.body)));
    return new Promise<Response>((resolve) => { finishSave = resolve; });
  });
  render(<App />);
  await screen.findByRole("navigation", { name: "Main navigation" });
  await selectLanguage("English");
  expect(requests).toHaveLength(0);
  await selectLanguage("Русский");
  expect(languageTrigger()).toHaveAttribute("aria-disabled", "true");
  expect(languageTrigger()).toHaveFocus();
  await userEvent.click(languageTrigger());
  await userEvent.keyboard("{ArrowDown}");
  expect(screen.queryByRole("menu")).not.toBeInTheDocument();
  expect(requests).toHaveLength(1);
  await act(async () => finishSave(response({}, 503)));
  await screen.findByText("Couldn't save the interface language.");
  expect(languageTrigger()).toHaveTextContent("EN");
  await selectLanguage("Русский");
  await act(async () => finishSave(response({ locale: "ru" })));
  expect(languageTrigger()).toHaveTextContent("RU");
  expect(screen.getByRole("navigation", { name: "Основная навигация" })).toBeVisible();
  expect(requests).toEqual([{ locale: "ru" }, { locale: "ru" }]);
  expect(readGuestLocale()).toBe("en");
});

it("translates the open summary, retries failures and ignores a response from an earlier language", async () => {
  const original = "Создаём инструменты для тестирования сложных продуктов.";
  const description = "О компании: " + original;
  const job = makeJob("localization", {
    description,
    match_reasons: ["Подходит по географии", "предпочтительная локация"],
    posting: {
      status: "unconfirmed", evidence: "Поиск оригинала занят. Повторите позже.",
      checked_at: "2026-12-10", url: "https://example.test/job",
    },
    summary_version: "a".repeat(64),
    summary: [{ field: "company_focus", value: original, evidence: description, url: "https://example.test/job" }],
    language_evidence: [{ kind: "required", languages: ["en", "ru"], evidence: "English and Russian", alternatives: [["en"], ["ru"]] }],
  });
  const requests: { body: object; signal: AbortSignal; resolve: (value: Response) => void }[] = [];
  vi.stubGlobal("fetch", (_url: string, init: RequestInit) => new Promise<Response>((resolve) => {
    requests.push({ body: JSON.parse(String(init.body)), signal: init.signal!, resolve });
  }));
  const props = { tasks: [], hasTemplate: false, onProfile: vi.fn(), onState: vi.fn(), onTask: vi.fn(), revision: 0 };
  const card = <JobCard personal job={job} snapshotId="snapshot" {...props} />;
  const { rerender } = render(provider("en", card));
  const details = screen.getByText("Job details").closest("details")!;
  expect(requests).toHaveLength(0);
  details.open = true;
  fireEvent(details, new Event("toggle"));
  await waitFor(() => expect(requests).toHaveLength(1));
  expect(requests[0].body).toEqual({ locale: "en", version: job.summary_version, snapshot_id: "snapshot" });
  expect(screen.getByText("Translating job highlights…")).toBeVisible();
  expect(screen.getByText("Preferred location")).toBeVisible();
  expect(screen.getByText("Location matches")).toBeVisible();
  expect(screen.getByText(/The original listing check is busy/)).toBeVisible();
  await act(async () => requests[0].resolve(response({}, 503)));
  expect(screen.getByRole("list", { name: "Job at a glance" })).toHaveTextContent(original);
  await userEvent.click(screen.getByRole("button", { name: "Retry translation" }));
  await waitFor(() => expect(requests).toHaveLength(2));
  rerender(provider("ru", card));
  await waitFor(() => expect(requests).toHaveLength(3));
  expect(requests[1].signal.aborted).toBe(true);
  await act(async () => requests[1].resolve(response({ values: ["Old response"] })));
  expect(screen.queryByText("Old response")).not.toBeInTheDocument();
  await act(async () => requests[2].resolve(response({ values: ["Русская сводка"] })));
  expect(screen.getByRole("list", { name: "Кратко о вакансии" })).toHaveTextContent("Русская сводка");
  expect(screen.getByRole("link", { name: "Источник" })).toHaveAttribute("title", description);
  expect(screen.getByText(description, { exact: true })).toBeInTheDocument();
});
