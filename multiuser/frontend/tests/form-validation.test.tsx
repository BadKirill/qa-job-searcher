import { LocaleContext, translate, type Locale } from "../src/locale";
import { fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { Login } from "../src/Login";
import { ManualJob } from "../src/ManualJob";
import { RuntimeSettings } from "../src/RuntimeSettings";
import { SearchSources } from "../src/SearchSources";
import { Profile } from "../src/Profile";
import { Chat } from "../src/Chat";
import { server, template } from "./fixtures";

const response = (data: unknown, status = 200) => new Response(JSON.stringify(data), { status });
const field = (name: string) => screen.getByLabelText(name, { exact: true });
const button = (name: string) => screen.getByRole("button", { name });
const fill = (name: string, value: string) => fireEvent.change(field(name), { target: { value } });
const submit = (name: string) => fireEvent.click(button(name));
const issue = (name: string, message: string) => {
  expect(field(name)).toHaveAttribute("aria-invalid", "true");
  const ids = field(name).getAttribute("aria-describedby")?.split(" ") ?? [];
  const alerts = ids.map((id) => document.getElementById(id)).filter((item) => item?.getAttribute("role") === "alert");
  expect(alerts.map((item) => item?.textContent)).toContain(message);
};

test("authentication keeps the server's invalid-credentials error next to the password", async () => {
  const message = "Неверный логин или пароль.";
  const fetcher = vi.fn().mockResolvedValue(response({
    code: "invalid_credentials", detail: message, fields: { password: message },
  }, 401));
  vi.stubGlobal("fetch", fetcher);
  const expired = vi.fn();
  window.addEventListener("session-expired", expired);
  try {
    render(<Login session={{ authenticated: false, setup_required: false, account_mode: true }} onLogin={vi.fn()} />);
    submit("Войти");
    issue("Логин", "Введите логин.");
    issue("Пароль", "Введите пароль.");
    expect(fetcher).not.toHaveBeenCalled();
    fill("Логин", "x".repeat(101));
    fill("Пароль", "x".repeat(257));
    submit("Войти");
    issue("Логин", "Максимум 100 символов.");
    issue("Пароль", "Максимум 256 символов.");
    expect(fetcher).not.toHaveBeenCalled();
    fill("Логин", "candidate");
    fill("Пароль", "incorrect");
    submit("Войти");
    await screen.findByText(message);
    issue("Пароль", message);
    expect(expired).not.toHaveBeenCalled();
  } finally {
    window.removeEventListener("session-expired", expired);
  }
});

test("setup, invitation and reset show the account password rule without an API request", async () => {
  const fetcher = vi.fn();
  vi.stubGlobal("fetch", fetcher);
  const session = { authenticated: false, setup_required: true, account_mode: true };
  const { unmount } = render(<Login session={session} onLogin={vi.fn()} />);
  fill("Пароль", "abc");
  submit("Создать рабочее пространство");
  issue("Пароль", "Минимум 12 символов.");
  expect(screen.getByText("Укажите код первоначальной настройки.")).toBeVisible();
  unmount();
  for (const [path, save] of [["invite", "Принять приглашение"], ["reset", "Сохранить новый пароль"]]) {
    const login = render(<Login session={{...session, setup_required: false}} onLogin={vi.fn()} accessLink={`#${path}=fixture`} />);
    fill("Пароль", "abc");
    submit(save);
    issue("Пароль", "Минимум 12 символов.");
    login.unmount();
  }
  expect(fetcher).not.toHaveBeenCalled();
});

test("manual vacancy checks both entry points and displays field-specific server errors", async () => {
  const message = "Недопустимый путь ссылки.";
  const fetcher = vi.fn().mockResolvedValue(response({ detail: message, fields: { url: message } }, 422));
  vi.stubGlobal("fetch", fetcher);
  render(<ManualJob onSave={vi.fn()} onClose={vi.fn()} />);
  fill("Ссылка на вакансию", "not-a-url");
  submit("Получить предпросмотр");
  issue("Ссылка на вакансию", "Укажите публичную ссылку HTTPS без данных входа.");
  fireEvent.click(screen.getByRole("button", { name: "Вставить текст вакансии" }));
  fireEvent.click(screen.getByRole("button", { name: "Заполнить вручную" }));
  submit("Сохранить вакансию");
  issue("Название вакансии", "Введите название вакансии.");
  issue("Компания", "Введите название компании.");
  issue("Описание вакансии", "Введите описание вакансии.");
  fill("Название вакансии", "x".repeat(241));
  fill("Компания", " ");
  fill("Локация", "x".repeat(241));
  fill("Описание вакансии", "Кратко");
  submit("Сохранить вакансию");
  issue("Название вакансии", "Максимум 240 символов.");
  issue("Компания", "Введите название компании.");
  issue("Локация", "Максимум 240 символов.");
  issue("Описание вакансии", "Минимум 40 символов.");
  expect(fetcher).not.toHaveBeenCalled();
  fill("Ссылка на вакансию", "https://example.test/job");
  submit("Получить предпросмотр");
  await screen.findByText(message);
  issue("Ссылка на вакансию", message);
});

test("sources mark board, company, tags, Telegram, file and URL errors independently", async () => {
  const unsupported = "Эта площадка не поддерживается.";
  const fetcher = vi.fn().mockResolvedValue(response({ detail: unsupported, fields: { url: unsupported } }, 422));
  vi.stubGlobal("fetch", fetcher);
  render(<SearchSources sources={{ items: [], version: 0 }} types={[
    { kind: "lever", name: "Lever", limitations: "" },
    { kind: "telegram", name: "Telegram", limitations: "" },
  ]} onChange={vi.fn()} />);
  submit("Определить источник");
  issue("Добавить по ссылке", "Введите ссылку.");
  fill("Добавить по ссылке", "https://example.test/board");
  submit("Определить источник");
  await screen.findByText(unsupported);
  issue("Добавить по ссылке", unsupported);
  submit("Указать параметры вручную");
  submit("Сохранить");
  issue("Идентификатор доски", "Введите идентификатор доски.");
  fill("Идентификатор доски", "https://jobs.lever.co/board");
  fill("Название компании", "x".repeat(121));
  fill("Теги через запятую", Array.from({ length: 13 }, (_, i) => i).join(", "));
  submit("Сохранить");
  issue("Идентификатор доски", "До 80 латинских букв, цифр, дефисов или подчёркиваний.");
  issue("Название компании", "Название компании: максимум 120 символов без управляющих знаков.");
  issue("Теги через запятую", "Укажите не более 12 тегов.");
  fill("Тип источника", "telegram");
  fill("Канал Telegram", "@abc");
  fill("Теги через запятую", "x".repeat(121));
  submit("Сохранить");
  issue("Канал Telegram", "Имя канала: 5–32 латинских букв, цифр или подчёркиваний.");
  issue("Теги через запятую", "Каждый тег: от 1 до 120 символов без управляющих знаков.");
  submit("Отмена");
  fireEvent.click(screen.getByText("Импортировать компании и источники"));
  submit("Предпросмотр импорта");
  issue("Файл CSV", "Выберите файл CSV или вставьте ссылку на каталог.");
  fill("Или публичная ссылка на таблицу или каталог", "not-a-url");
  submit("Предпросмотр импорта");
  issue("Или публичная ссылка на таблицу или каталог", "Укажите публичную ссылку HTTPS без данных входа.");
  for (const [file, text] of [
    [new File(["name,url"], "import.txt"), "Выберите файл CSV."],
    [new File([], "import.csv"), "Файл CSV пуст."],
    [new File(["x".repeat(256 * 1024 + 1)], "import.csv"), "Максимальный размер CSV — 256 КБ."],
  ] as const) {
    fireEvent.change(field("Файл CSV"), { target: { files: [file] } });
    submit("Предпросмотр импорта");
    issue("Файл CSV", text);
  }
  expect(fetcher).toHaveBeenCalledOnce();
});

test("runtime keeps empty and invalid numbers in the right form, then submits valid minutes", async () => {
  const usage = { day: "2026-11-28", daily_calls: 60, used_calls: 0, unknown_calls: 0, tokens: 0, cooldown_until: 0 };
  const schedule = { enabled: false, interval_seconds: 10800, next_run_at: 0 };
  const limits = { search_slots: 2, per_user_documents: 1, daily_calls: 600 };
  const data: Record<string, unknown> = {
    "/api/usage": usage, "/api/schedule": schedule,
    "/api/admin/runtime": { limits, users: [{ ...usage, id: "one", login: "member" }] },
  };
  const fetcher = vi.fn((path: string) => Promise.resolve(response(data[path])));
  vi.stubGlobal("fetch", fetcher);
  render(<RuntimeSettings admin />);
  await screen.findByRole("heading", { name: "Ваше расписание поиска" });
  for (const value of ["", "14", "1441", "15.5"]) {
    fill("Интервал поиска в минутах", value);
    submit("Сохранить расписание");
    issue("Интервал поиска в минутах", "Введите целое число от 15 до 1440.");
  }
  fill("Одновременные поиски", "17");
  fill("Документы одного пользователя", "5");
  fill("Общий лимит вызовов в сутки", "1000001");
  submit("Сохранить общие лимиты");
  issue("Одновременные поиски", "Введите целое число от 1 до 16.");
  issue("Документы одного пользователя", "Введите целое число от 1 до 4.");
  issue("Общий лимит вызовов в сутки", "Введите целое число от 0 до 1000000.");
  fill("Суточный лимит member", "-1");
  submit("Сохранить лимит member");
  issue("Суточный лимит member", "Введите целое число от 0 до 1000000.");
  expect(fetcher).toHaveBeenCalledTimes(3);
  fill("Интервал поиска в минутах", "15");
  submit("Сохранить расписание");
  await waitFor(() => expect(fetcher).toHaveBeenCalledWith("/api/schedule", expect.objectContaining({
    method: "PUT", body: JSON.stringify({ enabled: false, interval_seconds: 900 }),
  })));
});

test("fact and message limits preserve pasted text and reject excessive lengths", async () => {
  const backend = server();
  backend.state.profile.drafts = [structuredClone(template)];
  render(<Profile profile={{ active: null, drafts: backend.state.profile.drafts }} revision={0} onChange={vi.fn()} />);
  fireEvent.click(screen.getByRole("button", { name: /Продолжить/ }));
  fill("Факт 1", "x".repeat(6001));
  fill("Пожелания к документам", "x".repeat(6001));
  submit("Сохранить черновик");
  issue("Факт 1", "Максимум 6000 символов.");
  issue("Пожелания к документам", "Максимум 6000 символов.");
  expect(field("Факт 1")).toHaveValue("x".repeat(6001));
  expect(backend.calls.some((call) => call.method === "PATCH")).toBe(false);
  fill("Факт 1", "x".repeat(6000));
  fill("Пожелания к документам", "");
  submit("Сохранить черновик");
  await screen.findByText(/Черновик сохранён/);
  expect(backend.calls.some((call) => call.method === "PATCH")).toBe(true);
});

test("chat announces empty and oversized messages beside the editor", async () => {
  const backend = server();
  render(<Chat templateId="template-1" revision={0} />);
  await waitFor(() => expect(button("Отправить")).toBeEnabled());
  const panel = within(screen.getByRole("region", { name: "Диалог с агентом" }));
  for (const [value, expected] of [["  ", "Введите сообщение."], ["x".repeat(6001), "Максимум 6000 символов."]]) {
    fill("Сообщение агенту", value);
    submit("Отправить");
    expect(panel.getByRole("alert")).toHaveTextContent(expected);
    issue("Сообщение агенту", expected);
  }
  expect(backend.calls.some((call) => call.method === "POST" && call.path.endsWith("/messages"))).toBe(false);
});

test("showing a field error preserves its association when the interface language changes", async () => {
  const message = "Неверный логин или пароль.";
  const fetcher = vi.fn().mockResolvedValue(response({
    code: "invalid_credentials", detail: message, fields: { password: message },
  }, 401));
  vi.stubGlobal("fetch", fetcher);
  const form = <Login session={{ authenticated: false, setup_required: false, account_mode: true }} onLogin={vi.fn()} />;
  const localized = (locale: Locale) => (
    <LocaleContext.Provider value={{ locale, t: translate.bind(null, locale) }}>
      {form}
    </LocaleContext.Provider>
  );
  const { rerender } = render(localized("en"));
  submit("Sign in");
  issue("Username", "Enter a username.");
  issue("Password", "Enter a password.");
  rerender(localized("ru"));
  issue("Логин", "Введите логин.");
  issue("Пароль", "Введите пароль.");
  fill("Логин", "member");
  fill("Пароль", "incorrect");
  submit("Войти");
  await screen.findByText(message);
  rerender(localized("en"));
  issue("Password", "Incorrect username or password.");
  await waitFor(() => expect(field("Password")).toHaveFocus());
});
