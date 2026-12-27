import { chooseRussianGuestLocale, clickWithRussianAccountLocale, openWorkspacePage, skipWorkspaceTour } from "./workspace-navigation";
import { expect, test, type Browser, type Locator, type Page } from "@playwright/test";
import { execFileSync } from "node:child_process";
import { readFileSync } from "node:fs";
import path from "node:path";
import type { Task } from "../src/types";
import { expectFocusAtEdge, expectReadableColors } from "./visual-accessibility";
import { expectLayoutIntegrity, expectSearchResultsOrder, expectStableControls, inspectDisclosures } from "./layout-integrity";

const origin = "http://127.0.0.1:8014";
const password = "accounts-synthetic-password";

test("privacy, pilot terms and security contact are available before sign-in", async ({ page, browser }) => {
  const initial = await (await page.request.get(`${origin}/api/session`)).json();
  if (initial.setup_required) {
    const bootstrap = await browser.newPage();
    try {
      await signIn(bootstrap);
    } finally {
      await bootstrap.close();
    }
  }

  await page.setViewportSize({ width: 375, height: 844 });
  await page.goto(origin);
  const submit = page.getByRole("button", { name: "Sign in", exact: true });
  const information = submit.locator("xpath=following-sibling::*[1]");
  await expect(information).toHaveClass(/\blogin-public-info\b/);
  await expect(information).toHaveText("Please review our privacy policy, pilot terms and security information.");
  await expect(information.getByRole("link")).toHaveCount(3);
  const privacy = information.getByRole("link", { name: "privacy policy", exact: true });
  await expect(privacy).toHaveAttribute("href", "/privacy");
  await expect(information.getByRole("link", { name: "pilot terms", exact: true })).toHaveAttribute("href", "/terms");
  await expect(information.getByRole("link", { name: "security information", exact: true })).toHaveAttribute("href", "/security");
  expect(await page.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth)).toBe(true);

  await submit.focus();
  await page.keyboard.press("Tab");
  await expect(privacy).toBeFocused();
  await privacy.click();
  await expect(page.getByRole("heading", { name: "Privacy", exact: true })).toBeVisible();
  await expect(page.getByText(/OpenAI receives the summary text. This also applies to manually entered postings/)).toBeVisible();
  await page.getByRole("link", { name: "Русский" }).click();
  await expect(page.getByRole("heading", { name: "Конфиденциальность", exact: true })).toBeVisible();
  await page.getByRole("link", { name: "English" }).click();
  await page.getByRole("link", { name: "Pilot terms" }).click();
  await expect(page.getByRole("heading", { name: "Pilot terms", exact: true })).toBeVisible();
  await page.getByRole("link", { name: "Security", exact: true }).click();
  await expect(page.getByRole("heading", { name: "Report a vulnerability" })).toBeVisible();
  const contact = await page.getByRole("link", { name: "private report on GitHub" }).getAttribute("href");
  expect(contact).toContain("/security/advisories/new");
  const policy = await page.request.get(`${origin}/.well-known/security.txt`);
  expect(policy.status()).toBe(200);
  expect(policy.headers()["content-type"]).toMatch(/^text\/plain\b/);
  expect(await policy.text()).toContain(`Contact: ${contact}`);
  expect(await (await page.request.get(`${origin}/api/session`)).json()).toMatchObject({ authenticated: false });

  await chooseRussianGuestLocale(page);
  await page.goto(origin);
  const russianSubmit = page.getByRole("button", { name: "Войти", exact: true });
  const russianInformation = russianSubmit.locator("xpath=following-sibling::*[1]");
  await expect(russianInformation).toHaveClass(/\blogin-public-info\b/);
  await expect(russianInformation).toHaveText("Пожалуйста, ознакомьтесь с политикой конфиденциальности, условиями пилота и информацией о безопасности.");
  await expect(russianInformation.getByRole("link")).toHaveCount(3);
  await expect(russianInformation.getByRole("link", { name: "политикой конфиденциальности", exact: true })).toHaveAttribute("href", "/privacy-ru.html");
  await expect(russianInformation.getByRole("link", { name: "условиями пилота", exact: true })).toHaveAttribute("href", "/terms-ru.html");
  await expect(russianInformation.getByRole("link", { name: "информацией о безопасности", exact: true })).toHaveAttribute("href", "/security-ru.html");
});

test("public information links appear once in the shared authenticated footer", async ({ page }) => {
  await signIn(page);
  const footer = page.locator(".main-footer");
  const links = [
    ["Конфиденциальность", "/privacy-ru.html"],
    ["Условия пилота", "/terms-ru.html"],
    ["Безопасность", "/security-ru.html"],
  ];
  const footerNavigation = footer.getByRole("navigation", { name: "О сервисе" });
  await expect(footer.getByText("getCareer", { exact: true })).toBeVisible();
  await expect(footerNavigation).toBeVisible();
  await expect(footerNavigation.getByRole("link")).toHaveCount(links.length);
  for (const [name, href] of links) {
    await expect(footerNavigation.getByRole("link", { name, exact: true })).toHaveAttribute("href", href);
  }

  await openWorkspacePage(page, "Аккаунт и доступ");
  await expect(page.getByRole("heading", { name: "Аккаунт и доступ" })).toBeVisible();
  await expect(footer.getByText("getCareer", { exact: true })).toBeVisible();
  await expect(footerNavigation).toBeVisible();
  for (const [name, href] of links) {
    await expect(footerNavigation.getByRole("link", { name, exact: true })).toHaveAttribute("href", href);
    await expect(page.getByRole("link", { name, exact: true })).toHaveCount(1);
  }
});

test("an extra workspace tab restores live updates after an earlier tab closes", async ({ page, context }) => {
  const eventsUrl = `${origin}/api/events`;
  await signIn(page);
  const first = page.waitForResponse(eventsUrl);
  await page.reload();
  expect((await first).status()).toBe(200);

  const tabs = await Promise.all(Array.from({ length: 3 }, () => context.newPage()));
  await Promise.all(tabs.map(async (tab) => {
    const ready = tab.waitForResponse(eventsUrl);
    await tab.goto(origin);
    expect((await ready).status()).toBe(200);
  }));

  const extra = await context.newPage();
  await extra.clock.install();
  const full = extra.waitForResponse(eventsUrl);
  await extra.goto(origin);
  expect((await full).status()).toBe(429);
  const status = extra.getByText(/Связь с обновлениями потеряна/);
  await expect(status).toBeVisible();

  await tabs[0].close();
  await expect(async () => {
    const resumed = extra.waitForResponse(eventsUrl, { timeout: 3000 });
    await extra.clock.fastForward(30000);
    expect((await resumed).status()).toBe(200);
  }).toPass({ timeout: 10000 });
  await expect(status).toHaveCount(0);
});

test("administrator inspects live operational counts while members cannot open diagnostics", async ({
  page,
  browser,
}) => {
  const health = await page.request.get(`${origin}/health/ready`);
  expect(health.status()).toBe(200);
  expect(await health.json()).toEqual({ ready: true });
  await signIn(page);
  await openWorkspacePage(page, "Аккаунт и доступ");
  await page
    .getByRole("button", { name: "Расписание и лимиты", exact: true })
    .click();
  await page
    .getByRole("button", { name: "Открыть диагностику", exact: true })
    .click();
  const panel = page.getByRole("region", {
    name: "Диагностика исполнения",
    exact: true,
  });
  await expect(panel.getByText(/Просроченные задания/)).toBeVisible();
  await expect(panel.getByText("Telegram: 0")).toBeVisible();
  await panel.getByRole("button", { name: "Обновить диагностику" }).click();
  await expect(
    panel.getByText(/Ошибки источников за всю историю/),
  ).toBeVisible();
  await page.screenshot({
    path: "test-results/stage9-diagnostics.png",
    fullPage: true,
  });
  const invitation = await invite(page, "stage9-diagnostics");
  const context = await browser.newContext();
  try {
    const member = await context.newPage();
    await accept(member, invitation.token);
    await openWorkspacePage(member, "Аккаунт и доступ");
    await member
      .getByRole("button", { name: "Расписание и лимиты", exact: true })
      .click();
    await expect(
      member.getByRole("button", { name: "Открыть диагностику" }),
    ).toHaveCount(0);
    expect(
      (await member.request.get(`${origin}/api/admin/diagnostics`)).status(),
    ).toBe(403);
    await page.getByRole("button", { name: "Закрыть диагностику" }).click();
    await expect(
      page.getByRole("heading", { name: "Диагностика исполнения" }),
    ).toHaveCount(0);
  } finally {
    await context.close();
  }
});

async function signIn(page: Page, login = "admin", secret = password) {
  await chooseRussianGuestLocale(page);
  await page.goto(origin);
  const session = await (
    await page.request.get(`${origin}/api/session`)
  ).json();
  if (session.setup_required) {
    await page
      .getByLabel("Код первоначальной настройки")
      .fill("e2e-setup-token-for-tests");
  } else {
    await page.getByLabel("Логин", { exact: true }).fill(login);
  }
  await page.getByLabel("Пароль", { exact: false }).fill(secret);
  await clickWithRussianAccountLocale(page, page.getByRole("button", {
    name: session.setup_required ? "Создать рабочее пространство" : "Войти",
    exact: true,
  }));
  if (session.setup_required) await skipWorkspaceTour(page);
  await expect(
    page.getByLabel(/^Меню аккаунта ·/),
  ).toBeVisible();
}

async function headers(page: Page) {
  const session = await (
    await page.request.get(`${origin}/api/session`)
  ).json();
  return { origin, "x-csrf-token": session.csrf_token };
}

async function invite(page: Page, login: string) {
  const response = await page.request.post(`${origin}/api/admin/invitations`, {
    headers: await headers(page),
    data: { login, display_name: login },
  });
  expect(response.status()).toBe(201);
  return response.json();
}

async function accept(page: Page, token: string, showTour = false) {
  await chooseRussianGuestLocale(page);
  await page.goto(`${origin}/#invite=${encodeURIComponent(token)}`);
  await expect(
    page.getByRole("heading", { name: "Принять приглашение" }),
  ).toBeVisible();
  expect(new URL(page.url()).hash).toBe("");
  await page.getByLabel("Пароль", { exact: true }).fill(password);
  await clickWithRussianAccountLocale(page, page.getByRole("button", {
    name: "Принять приглашение", exact: true,
  }));
  if (showTour) {
    await expect(page.getByRole("dialog", { name: "Настройте поиск" })).toBeVisible();
    return;
  }
  await skipWorkspaceTour(page);
  await expect(
    page.getByLabel(/^Меню аккаунта ·/),
  ).toBeVisible();
}

test("workspace headings use Arial and keep keyboard focus without a title outline", async ({ page }) => {
  await signIn(page);
  await openWorkspacePage(page, "Выйти из аккаунта");
  await page.getByLabel("Логин", { exact: true }).fill("admin");
  const secret = page.getByLabel("Пароль", { exact: true });
  await secret.fill(password);
  await secret.press("Enter");
  const title = page.getByRole("heading", { level: 1, name: "Подходящие вакансии", exact: true });
  await expect(title).toBeFocused();
  await expect(title).toHaveCSS("font-family", /^Arial\b/);
  await expect(title).toHaveCSS("outline-style", "none");

  await page.keyboard.press("Tab");
  const refresh = page.getByRole("button", { name: "Обновить поиск", exact: true });
  await expect(refresh).toBeFocused();
  await expect(refresh).toHaveCSS("outline-style", "solid");
});

test("first sign-in highlights the main controls, traps focus, and remembers completion and skip", async ({ page, browser }) => {
  await signIn(page);
  const invitation = await invite(page, "tour-new-member");
  const context = await browser.newContext({ viewport: { width: 390, height: 750 } });
  try {
    const member = await context.newPage();
    await accept(member, invitation.token, true);
    const tour = member.getByRole("dialog");
    const spot = member.locator(".workspace-tour-spot");
    async function highlights(name: string) {
      const target = member.locator(`[data-tour-target="${name}"]`);
      await expect(async () => {
        await expect(target).toBeVisible({ timeout: 1000 });
        await expect(spot).toBeVisible({ timeout: 1000 });
        const box = (await target.boundingBox())!;
        const opening = (await spot.boundingBox())!;
        const panel = (await member.locator(".workspace-tour-panel").boundingBox())!;
        expect(opening.x).toBeLessThanOrEqual(box.x);
        expect(opening.y).toBeLessThanOrEqual(box.y);
        expect(opening.x + opening.width).toBeGreaterThanOrEqual(box.x + box.width);
        expect(opening.y + opening.height).toBeGreaterThanOrEqual(box.y + box.height);
        const separate = panel.x + panel.width <= opening.x || opening.x + opening.width <= panel.x
          || panel.y + panel.height <= opening.y || opening.y + opening.height <= panel.y;
        expect(separate).toBe(true);
        expect(panel.x).toBeGreaterThanOrEqual(0);
        expect(panel.x + panel.width).toBeLessThanOrEqual(member.viewportSize()!.width);
      }).toPass({ timeout: 4000 });
    }
    await highlights("settings");
    await expect(tour.getByRole("heading")).toBeFocused();
    await member.keyboard.press("Tab");
    await expect(tour.getByRole("button", { name: "Далее" })).toBeFocused();
    await member.keyboard.press("Tab");
    await expect(tour.getByRole("button", { name: "Пропустить" })).toBeFocused();
    await member.keyboard.press("Shift+Tab");
    await expect(tour.getByRole("button", { name: "Далее" })).toBeFocused();
    await member.mouse.click(3, 740);
    await expect(tour.getByText("Шаг 1 из 4")).toBeVisible();
    expect(new URL(member.url()).search).toBe("");

    await spot.click();
    await expect(tour.getByRole("heading", { name: "Получите вакансии" })).toBeVisible();
    await highlights("refresh");
    await member.setViewportSize({ width: 1260, height: 820 });
    await highlights("refresh");
    await tour.getByRole("button", { name: "Далее" }).click();
    await highlights("template");
    await tour.getByRole("button", { name: "Далее" }).click();
    await highlights("applied");
    const finished = member.waitForResponse((response) =>
      response.url().endsWith("/api/account/onboarding") && response.request().method() === "DELETE");
    await tour.getByRole("button", { name: "Открыть настройки поиска" }).click();
    expect((await finished).status()).toBe(204);
    await expect(member.getByRole("heading", { name: "Настройки поиска", exact: true })).toBeVisible();
    await member.reload();
    await expect(member.getByRole("heading", { name: "Настройки поиска", exact: true })).toBeVisible();
    expect(await (await member.request.get(`${origin}/api/account/onboarding`)).json()).toEqual({ pending: false });
    await expect(tour).toHaveCount(0);
  } finally {
    await context.close();
  }

  const skipInvitation = await invite(page, "tour-skip-member");
  const nextContext = await browser.newContext();
  try {
    const member = await nextContext.newPage();
    await accept(member, skipInvitation.token, true);
    const skipped = member.waitForResponse((response) =>
      response.url().endsWith("/api/account/onboarding") && response.request().method() === "DELETE");
    await member.keyboard.press("Escape");
    expect((await skipped).status()).toBe(204);
    await expect(member.getByRole("heading", { name: "Подходящие вакансии" })).toBeFocused();
    await openWorkspacePage(member, "Выйти из аккаунта");
    await signIn(member, "tour-skip-member");
    await expect(member.getByRole("dialog")).toHaveCount(0);
    expect(await (await member.request.get(`${origin}/api/account/onboarding`)).json()).toEqual({ pending: false });
  } finally {
    await nextContext.close();
  }
});

test("search templates update a named draft, and only the bottom save records a revision", async ({ page, browser }) => {
  await signIn(page);
  const invitation = await invite(page, "profile-version-designer");
  const context = await browser.newContext({ viewport: { width: 390, height: 844 } });
  try {
    const member = await context.newPage();
    await accept(member, invitation.token);
    const openCriteria = () => openWorkspacePage(member, "Настройки поиска");
    await openCriteria();
    const examples = member.getByLabel("Шаблон поиска", { exact: true });
    const roles = member.getByLabel("Названия ролей и синонимы");
    const designRoles = "product designer, ux designer, ui/ux designer, продуктовый дизайнер";
    const designAliases = `${designRoles}, designer product, ux/ui designer, ui designer`;
    const templates = member.getByRole("group", { name: "Шаблоны поиска" });
    const saveBar = member.locator(".criteria-save-bar");
    const save = saveBar.getByRole("button", { name: "Сохранить", exact: true });
    const create = member.getByRole("button", { name: "Создать версию", exact: true });
    await expect(create).toHaveCount(0);
    await examples.selectOption("designer");
    await templates.getByRole("button", { name: "Применить шаблон" }).click();
    const applied = templates.getByRole("status");
    await expect(applied).toHaveText(/^Шаблон применён к черновику · /);
    await expect(applied).toBeInViewport();
    await expect(saveBar.getByText(/^Шаблон применён/)).toHaveCount(0);
    await templates.getByRole("button", { name: "Закрыть уведомление" }).click();
    await expect(applied).toBeEmpty();
    await expect(roles).toHaveValue(designAliases);
    await expect(member.getByLabel("Навыки и инструменты")).toHaveValue(/figma, figjam, prototyping/);
    await expect(member.getByLabel("Приоритетные направления")).toHaveValue(/design systems/);
    await member.getByText("Дополнительные настройки", { exact: true }).click();
    await expect(member.getByLabel("Запросы для сайтов вакансий")).toHaveValue(designRoles);
    expect((await (await member.request.get(`${origin}/api/search-profile/history`)).json()).items).toHaveLength(0);
    expect((await (await member.request.get(`${origin}/api/sources`)).json()).items).toHaveLength(0);
    await expect(saveBar).toHaveCSS("background-color", "rgba(0, 0, 0, 0)");
    await expect(member.locator("html")).toHaveCSS("scrollbar-gutter", "stable");
    const bottomGap = () => saveBar.evaluate((element) => Math.round(innerHeight - element.getBoundingClientRect().bottom));
    for (const width of [320, 390, 1440]) {
      await member.setViewportSize({ width, height: 720 });
      await roles.evaluate((element) => window.scrollBy(0, element.getBoundingClientRect().top - 150));
      const mobile = width <= 620;
      await expect(saveBar).toHaveCSS("position", mobile ? "static" : "sticky");
      await expect(saveBar).toHaveCSS("pointer-events", mobile ? "auto" : "none");
      if (mobile) await expect(save).not.toBeInViewport();
      else await expect.poll(bottomGap).toBe(16);
      const scrollBefore = await member.evaluate(() => window.scrollY);
      await member.evaluate(() => window.scrollBy(0, 120));
      await expect.poll(() => member.evaluate(() => window.scrollY)).toBeGreaterThan(scrollBefore);
      if (mobile) {
        await expect(save).not.toBeInViewport();
        await save.scrollIntoViewIfNeeded();
        const previousField = await member.getByLabel("Порог слабого совпадения с CV").boundingBox();
        const actions = await saveBar.boundingBox();
        expect(actions!.y - previousField!.y - previousField!.height).toBeGreaterThanOrEqual(16);
      } else {
        await expect.poll(bottomGap).toBe(16);
      }
      await expect(save).toBeInViewport({ ratio: 1 });
      const { scrollWidth, clientWidth } = await member.evaluate(() => ({
        scrollWidth: document.documentElement.scrollWidth,
        clientWidth: document.documentElement.clientWidth,
      }));
      expect(scrollWidth).toBeLessThanOrEqual(clientWidth);
    }
    await member.setViewportSize({ width: 390, height: 844 });
    await member.getByLabel("Англоязычные").check();
    const threshold = member.getByLabel("Порог слабого совпадения с CV");
    await threshold.fill("5");
    await save.click();
    await expect(member.getByText(/^Сохранено · Версия 1/)).toBeVisible();
    await member.reload();
    await expect(roles).toHaveValue(designAliases);
    await expect(examples).toHaveValue("designer");
    await expect(threshold).toHaveValue("5");
    await member.getByText("Другие версии", { exact: true }).click();
    const currentVersion = member.locator(".profile-versions [data-active='true']");
    await currentVersion.locator("summary").click();
    await expect(currentVersion.getByText("5 из 10", { exact: true })).toBeVisible();
    await expect(roles).not.toBeInViewport();
    await currentVersion.getByRole("button", { name: "Редактировать эту версию" }).click();
    await expect(roles).toBeInViewport({ ratio: 1 });
    await expect(roles).toBeFocused();
    await member.getByText("Другие версии", { exact: true }).click();
    await roles.fill("product designer, designer product");
    await save.click();
    await expect(member.getByText(/^Сохранено · Версия 1/)).toBeVisible();
    await expect(member.getByText(/На основе шаблона.*изменён/)).toBeVisible();
    const versions = async () => (await (await member.request.get(`${origin}/api/search-profile/versions`)).json()).items;
    expect(await versions()).toHaveLength(1);
    expect((await versions())[0]).toMatchObject({ name: "Версия 1", preset_id: "designer", active: true });
    await create.click();
    let dialog = member.getByRole("dialog", { name: "Новая версия поиска" });
    await dialog.getByLabel("Название версии").fill("Другой вариант");
    await dialog.getByRole("button", { name: "Создать", exact: true }).click();
    await expect(member.getByText(/^Сохранено · Другой вариант/)).toBeVisible();
    await member.getByText("Другие версии", { exact: true }).click();
    const row = member.locator(".profile-versions li").filter({ hasText: "Другой вариант" }).first();
    await row.locator("summary").click();
    await row.getByRole("button", { name: "Удалить вариант" }).click();
    dialog = member.getByRole("dialog", { name: "Удалить версию?" });
    await dialog.getByRole("button", { name: "Отмена" }).click();
    await expect(row).toBeVisible();
    await row.getByRole("button", { name: "Удалить вариант" }).click();
    await dialog.getByRole("button", { name: "Удалить" }).click();
    await expect(row).toHaveCount(0);
    expect(await versions()).toHaveLength(1);
  } finally {
    await context.close();
  }
});

async function choosePlace(page: Page, field: string, term: string, option: string | RegExp) {
  const input = page.getByRole("combobox", { name: field, exact: true });
  await input.fill(term);
  await page.getByRole("option", { name: option }).click();
}

async function applyExample(page: Page, preset: string) {
  await page.getByLabel("Шаблон поиска").selectOption(preset);
  await page.getByRole("button", { name: "Применить шаблон" }).click();
  await page.getByRole("button", { name: "Сохранить", exact: true }).click();
  await expect(page.getByText(/^Сохранено ·/)).toBeVisible();
  await openSources(page);
  await page.getByRole("button", { name: "Подключить рекомендованный набор" }).click();
  await page.getByRole("dialog", { name: "Рекомендованные источники" })
    .getByRole("button", { name: "Подключить", exact: true }).click();
  await expect(page.getByText("Подключено источников · 5")).toBeVisible();
}

async function openSources(page: Page) {
  const heading = page.getByRole("heading", { name: "Источники", level: 1, exact: true });
  if (!await heading.isVisible()) await page.getByRole("button", { name: "Источники", exact: true }).click();
}

async function addBoard(page: Page, token: string, name?: string, region = "global") {
  const fromCriteria = !await page.getByRole("heading", { name: "Источники", level: 1, exact: true }).isVisible();
  await openSources(page);
  await page.getByRole("button", { name: "Указать параметры вручную" }).click();
  const dialog = page.getByRole("dialog", { name: "Добавить подключение" });
  await dialog.getByLabel("Тип источника").selectOption("lever");
  await dialog.getByLabel("Идентификатор доски").fill(token);
  if (name) await dialog.getByLabel("Название компании").fill(name);
  await dialog.getByLabel("Регион").selectOption(region);
  await dialog.getByRole("button", { name: "Сохранить", exact: true }).click();
  await expect(page.getByText("Источник сохранён.")).toBeVisible();
  if (fromCriteria) await page.getByRole("button", { name: "Критерии", exact: true }).click();
}

function pythonBytes(script: string, input?: Buffer) {
  return execFileSync(
    process.env.QA_E2E_PYTHON || "../.venv/bin/python",
    ["-c", script],
    { input, maxBuffer: 16 * 1024 * 1024 },
  );
}

test("CV upload explains blank pages and opens a vector-only PDF for review on retry", async ({ page, browser }) => {
  await signIn(page);
  const invitation = await invite(page, "cv-upload-retry");
  const member = await browser.newPage();
  try {
    await accept(member, invitation.token);
    await openWorkspacePage(member, "Эталон CV");
    await member.getByRole("button", { name: "Язык интерфейса (RU)" }).click();
    await member.getByRole("menuitemradio", { name: "English" }).click();
    const file = member.getByLabel("CV template file");
    const button = member.getByRole("button", { name: "Set up CV template" });
    const upload = async (buffer: Buffer) => {
      const response = member.waitForResponse(`${origin}/api/template-drafts`);
      await file.setInputFiles({ name: "cv.pdf", mimeType: "application/pdf", buffer });
      return response;
    };
    const blank = pythonBytes(`import io, sys
from pypdf import PdfWriter
pdf = PdfWriter()
pdf.add_blank_page(595, 842)
output = io.BytesIO()
pdf.write(output)
sys.stdout.buffer.write(output.getvalue())`);
    const rejected = await upload(blank);
    expect(rejected.status()).toBe(422);
    expect((await rejected.json()).code).toBe("pdf_text_required");
    await expect(button).toHaveAccessibleDescription(
      "Some PDF pages have no selectable text. Remove blank pages or upload a CV with selectable text.",
    );
    await expect(button).toBeFocused();
    await member.setViewportSize({ width: 320, height: 720 });
    await expect(member.getByRole("alert")).toBeInViewport({ ratio: 1 });
    expect(await member.evaluate(() => document.documentElement.scrollWidth <= innerWidth)).toBe(true);
    const outlines = pythonBytes(`import sys
sys.path.insert(0, "../tests")
from outline_fixture import outlined_pdf
sys.stdout.buffer.write(outlined_pdf())`);
    const accepted = await upload(outlines);
    expect(accepted.status()).toBe(201);
    expect(await accepted.json()).toMatchObject({ status: "draft", ocr: true, reference: { page_count: 2 } });
    await expect(member.getByRole("heading", { name: "Facts from your CV" })).toBeVisible();
    await expect(member.getByText(/Text was recognized from page images/)).toBeVisible();
    await expect(member.getByRole("checkbox")).not.toBeChecked();
    await expect(member.getByRole("img", { name: "Original PDF, page 1" })).toBeVisible();
    expect((await (await member.request.get(`${origin}/api/profile`)).json()).active).toBeNull();
    await expect(member.getByRole("alert")).toHaveCount(0);
    await expect(button).not.toHaveAttribute("aria-invalid", "true");
  } finally {
    await member.close();
  }
});

async function activatePersonalCV(
  page: Page,
  name: string,
  experience: string | string[],
  filename = `${name}.docx`,
) {
  await openWorkspacePage(page, "Эталон CV");
  const paragraphs = Array.isArray(experience) ? experience : [experience];
  const buffer = pythonBytes(
    `import io,sys\nfrom docx import Document\nd=Document()\nfor paragraph in ${JSON.stringify([name, ...paragraphs])}:\n    d.add_paragraph(paragraph)\nb=io.BytesIO()\nd.save(b)\nsys.stdout.buffer.write(b.getvalue())`,
  );
  await page.getByLabel("Файл эталонного CV").setInputFiles({
    name: filename,
    mimeType:
      "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
    buffer,
  });
  await page
    .getByRole("checkbox", {
      name: "Подтверждаю достоверность указанных фактов.",
    })
    .check();
  await page
    .getByRole("button", { name: "Сохранить эталон", exact: true })
    .click();
  await expect(
    page.getByText("Активный эталон", { exact: true }),
  ).toBeVisible();
  return (await (await page.request.get(`${origin}/api/profile`)).json())
    .active;
}

test("two professions generate independent documents, revise their own chats and delete only their own files", async ({
  page,
  browser,
}) => {
  await signIn(page);
  const invitations = [
    await invite(page, "stage6-designer"),
    await invite(page, "stage6-developer"),
  ];
  const contexts = [await browser.newContext(), await browser.newContext()];
  try {
    const people = [
      {
        page: await contexts[0].newPage(),
        name: "Alice Example",
        experience:
          "Product Designer building accessible interfaces with Figma.",
        preset: "designer",
        title: "Product Designer",
      },
      {
        page: await contexts[1].newPage(),
        name: "Bob Example",
        experience:
          "Backend Engineer building Python services with PostgreSQL.",
        preset: "developer",
        title: "Backend Engineer",
      },
    ];
    for (const [index, person] of people.entries()) {
      await accept(person.page, invitations[index].token);
      await openWorkspacePage(person.page, "Настройки поиска");
      await applyExample(person.page, person.preset);
      await activatePersonalCV(person.page, person.name, person.experience);
      await person.page
        .getByRole("button", { name: /Вакансии/ })
        .first()
        .click();
      await launchSearch(person.page);
      await expect(
        person.page.getByRole("article", { name: person.title, exact: true }),
      ).toBeVisible();
    }
    await Promise.all(
      people.map(async (person) => {
        const card = person.page.getByRole("article", {
          name: person.title,
          exact: true,
        });
        await card
          .getByRole("button", { name: "Сделать CV", exact: true })
          .click();
        await expect(
          card.getByRole("link", { name: "Скачать PDF", exact: true }),
        ).toBeVisible();
      }),
    );
    const documents: Task[] = [];
    for (const [index, person] of people.entries()) {
      const other = people[1 - index];
      const jobs = await (
        await person.page.request.get(`${origin}/api/jobs`)
      ).json();
      const task = jobs.items[0].documents[0];
      expect(task.input_summary.template_filename).toBe(`${person.name}.docx`);
      documents.push(task);
      const card = person.page.getByRole("article", {
        name: person.title,
        exact: true,
      });
      await card
        .getByRole("button", { name: "Содержание и подтверждённые факты" })
        .click();
      await expect(
        card
          .getByRole("paragraph")
          .filter({ hasText: new RegExp(`^${person.name}$`) }),
      ).toBeVisible();
      await expect(card.getByText(other.name, { exact: true })).toHaveCount(0);
      for (const artifact of task.artifacts) {
        const route = `${origin}/api/artifacts/${artifact.id}/download`;
        expect((await other.page.request.get(route)).status()).toBe(404);
        const response = await person.page.request.get(route);
        expect(response.status()).toBe(200);
        const script =
          artifact.format === "pdf"
            ? "import io,sys\nfrom pypdf import PdfReader\nprint(' '.join(p.extract_text() for p in PdfReader(io.BytesIO(sys.stdin.buffer.read())).pages))"
            : "import io,sys\nfrom docx import Document\nprint(' '.join(p.text for p in Document(io.BytesIO(sys.stdin.buffer.read())).paragraphs))";
        const text = pythonBytes(script, await response.body()).toString();
        expect(text).toContain(person.name);
        expect(text).toContain(person.experience);
        expect(text).not.toContain(other.name);
      }
      await card.getByRole("button", { name: /доработать/ }).click();
      await expect(
        card.getByRole("textbox", { name: "Сообщение агенту" }),
      ).toBeEnabled();
      await card
        .getByRole("textbox", { name: "Сообщение агенту" })
        .fill(`Keep ${person.name}'s confirmed experience.`);
      await card
        .getByRole("button", { name: "Отправить", exact: true })
        .click();
      await expect(
        card.getByText(
          "Я могу помочь с шаблоном. Изменения фактов подтвердите в форме эталона.",
        ),
      ).toBeVisible();
      await expect(
        other.page.getByText(`Keep ${person.name}'s confirmed experience.`),
      ).toHaveCount(0);
      await card.getByRole("button", { name: "Сгенерировать заново" }).click();
      await expect
        .poll(
          async () =>
            (
              await (await person.page.request.get(`${origin}/api/jobs`)).json()
            ).items[0].documents.filter(
              (item: { status: string }) => item.status === "ready",
            ).length,
        )
        .toBe(2);
    }
    const firstCard = people[0].page.getByRole("article", {
      name: people[0].title,
      exact: true,
    });
    const originalDocument = firstCard.locator(".task-status").filter({
      has: people[0].page.locator(
        `a[href="/api/artifacts/${documents[0].artifacts[0].id}/download"]`,
      ),
    });
    await originalDocument
      .getByRole("button", { name: "Удалить", exact: true })
      .click();
    await originalDocument
      .getByRole("button", { name: "Удалить документ", exact: true })
      .click();
    await expect
      .poll(async () =>
        (
          await people[0].page.request.get(
            `${origin}/api/tasks/${documents[0].id}`,
          )
        ).status(),
      )
      .toBe(404);
    expect(
      (
        await people[1].page.request.get(
          `${origin}/api/artifacts/${documents[1].artifacts[0].id}/download`,
        )
      ).status(),
    ).toBe(200);
  } finally {
    await Promise.allSettled(contexts.map((context) => context.close()));
  }
});

test("two invited accounts keep independent workspaces, files and sessions on one server", async ({
  page,
  browser,
}) => {
  await signIn(page);
  await openWorkspacePage(page, "Аккаунт и доступ");
  await page.getByLabel("Логин нового пользователя").fill("browser-designer");
  await page
    .getByLabel("Имя пользователя", { exact: true })
    .fill("Browser Designer");
  await page.getByRole("button", { name: "Создать приглашение" }).click();
  const link = await page.getByLabel("Одноразовая ссылка").inputValue();
  const token = new URLSearchParams(new URL(link).hash.slice(1)).get("invite")!;
  const other = await invite(page, "browser-developer");
  const firstContext = await browser.newContext();
  const secondContext = await browser.newContext();
  try {
    const designer = await firstContext.newPage();
    const developer = await secondContext.newPage();
    await accept(designer, token);
    await accept(developer, other.token);
    expect(
      (await designer.request.get(`${origin}/api/admin/users`)).status(),
    ).toBe(403);
    await expect(designer.getByRole("article")).toHaveCount(0);
    await expect(developer.getByRole("article")).toHaveCount(0);
    for (const [memberPage, preset] of [
      [designer, "designer"],
      [developer, "developer"],
    ] as const) {
      await openWorkspacePage(memberPage, "Настройки поиска");
      await applyExample(memberPage, preset);
      await memberPage
        .getByRole("button", { name: /Вакансии/ })
        .first()
        .click();
    }
    await designer
      .getByRole("button", { name: "Обновить поиск", exact: true })
      .click();
    const card = designer.getByRole("article", {
      name: "Product Designer",
      exact: true,
    });
    await expect
      .poll(
        async () =>
          (await (await designer.request.get(`${origin}/api/jobs`)).json())
            .total,
      )
      .toBe(1);
    await expect(card).toBeVisible();
    await developer
      .getByRole("button", { name: "Обновить поиск", exact: true })
      .click();
    await expect
      .poll(
        async () =>
          (await (await developer.request.get(`${origin}/api/jobs`)).json())
            .total,
      )
      .toBe(1);
    await expect(
      developer.getByRole("article", { name: "Backend Engineer", exact: true }),
    ).toBeVisible();
    await expect(
      developer.getByRole("article", { name: "Product Designer", exact: true }),
    ).toHaveCount(0);
    await card.getByRole("button", { name: "Сделать CV", exact: true }).click();
    await designer
      .getByLabel("Файл эталонного CV")
      .setInputFiles(path.resolve("../tests/fixtures/candidate.pdf"));
    await designer.getByRole("checkbox").check();
    await designer
      .getByRole("button", { name: "Сохранить эталон", exact: true })
      .click();
    await expect(
      designer.getByText("Активный эталон", { exact: true }),
    ).toBeVisible();
    await designer
      .getByRole("button", { name: /Вакансии/ })
      .first()
      .click();
    await card.getByRole("button", { name: "Сделать CV", exact: true }).click();
    const download = card.getByRole("link", {
      name: "Скачать PDF",
      exact: true,
    });
    await expect(download).toBeVisible();
    const event = designer.waitForEvent("download");
    await download.click();
    expect(await (await event).failure()).toBeNull();
    const profile = await (
      await designer.request.get(`${origin}/api/profile`)
    ).json();
    const jobs = await (
      await designer.request.get(`${origin}/api/jobs`)
    ).json();
    const task = jobs.items[0].documents[0];
    const foreign = [
      `/api/templates/${profile.active.id}/source`,
      `/api/templates/${profile.active.id}/pages/1`,
      `/api/tasks/${task.id}`,
      `/api/tasks/${task.id}/review`,
      `/api/tasks/${task.id}/document-preview`,
      `/api/jobs?snapshot_id=${jobs.snapshot_id}`,
      (await download.getAttribute("href")) ?? "",
    ];
    for (const route of foreign) {
      expect(
        (await developer.request.get(origin + route)).status(),
        route,
      ).toBe(404);
      expect((await page.request.get(origin + route)).status(), route).toBe(
        404,
      );
    }
    await designer.reload();
    await expect(card).toBeVisible();
    await openWorkspacePage(designer, "Выйти из аккаунта");
    await designer
      .getByLabel("Логин", { exact: true })
      .fill("browser-developer");
    await designer.getByLabel("Пароль", { exact: true }).fill(password);
    await designer.getByRole("button", { name: "Войти", exact: true }).click();
    await expect(
      designer.getByRole("article", { name: "Backend Engineer", exact: true }),
    ).toBeVisible();
    await expect(
      designer.getByRole("article", { name: "Product Designer", exact: true }),
    ).toHaveCount(0);
    expect(
      (await (await designer.request.get(`${origin}/api/profile`)).json())
        .active,
    ).toBeNull();
  } finally {
    await Promise.allSettled([firstContext.close(), secondContext.close()]);
  }
});

test("password changes, reset links and administrator disable terminate live sessions", async ({
  page,
  browser,
}) => {
  await signIn(page);
  const issued = await invite(page, "browser-recovery");
  const firstContext = await browser.newContext();
  const secondContext = await browser.newContext();
  try {
    const member = await firstContext.newPage();
    const second = await secondContext.newPage();
    await accept(member, issued.token);
    await signIn(second, "browser-recovery");
    await openWorkspacePage(member, "Аккаунт и доступ");
    await member.getByLabel("Текущий пароль").fill(password);
    await member.getByLabel("Новый пароль").fill(password + "-new");
    await member
      .getByRole("button", { name: "Изменить пароль", exact: true })
      .click();
    await expect(
      member.getByText("Пароль изменён. Остальные сессии завершены."),
    ).toBeVisible();
    await expect(second.getByLabel("Логин", { exact: true })).toBeVisible();
    expect((await second.request.get(`${origin}/api/jobs`)).status()).toBe(401);
    await openWorkspacePage(page, "Аккаунт и доступ");
    const memberRow = page
      .getByRole("listitem")
      .filter({ hasText: "browser-recovery" });
    await memberRow
      .getByRole("button", { name: "Ссылка восстановления" })
      .click();
    const firstLink = await page.getByLabel("Одноразовая ссылка").inputValue();
    const revokedToken = new URLSearchParams(
      new URL(firstLink).hash.slice(1),
    ).get("reset")!;
    await page
      .getByRole("button", { name: "Отозвать ссылку восстановления" })
      .click();
    await expect(
      page.getByText("Ссылка восстановления отозвана."),
    ).toBeVisible();
    expect(
      (
        await second.request.post(`${origin}/api/password-resets/accept`, {
          headers: { origin },
          data: { token: revokedToken, password },
        })
      ).status(),
    ).toBe(403);
    await memberRow
      .getByRole("button", { name: "Ссылка восстановления" })
      .click();
    const nextLink = await page.getByLabel("Одноразовая ссылка").inputValue();
    const access = {
      token: new URLSearchParams(new URL(nextLink).hash.slice(1)).get("reset")!,
    };
    await second.goto(`${origin}/#reset=${access.token}`);
    await second.getByLabel("Пароль", { exact: true }).fill(password);
    await clickWithRussianAccountLocale(second, second.getByRole("button", { name: "Сохранить новый пароль" }));
    await expect(second.getByLabel("Текущий пользователь")).toHaveText("browser-recovery");
    await expect(member.getByLabel("Логин", { exact: true })).toBeVisible();
    await signIn(member, "browser-recovery");
    const disabled = await page.request.patch(
      `${origin}/api/admin/users/${issued.user_id}`,
      { headers: await headers(page), data: { disabled: true } },
    );
    expect(disabled.status()).toBe(200);
    await expect(member.getByLabel("Логин", { exact: true })).toBeVisible();
    expect((await member.request.get(`${origin}/api/tasks`)).status()).toBe(
      401,
    );
    expect(
      (
        await member.request.post(`${origin}/api/login`, {
          headers: { origin },
          data: { login: "browser-recovery", password },
        })
      ).status(),
    ).toBe(401);
    expect(
      (
        await page.request.patch(
          `${origin}/api/admin/users/${issued.user_id}`,
          { headers: await headers(page), data: { disabled: false } },
        )
      ).status(),
    ).toBe(200);
    await signIn(member, "browser-recovery");
    await openWorkspacePage(member, "Аккаунт и доступ");
    await member.getByRole("button", { name: "Завершить все сессии" }).click();
    const confirmSessions = member.getByRole("dialog", { name: "Завершить все сессии?" });
    await expect(confirmSessions.getByRole("button", { name: "Отмена" })).toBeFocused();
    await member.keyboard.press("Escape");
    await expect(confirmSessions).toHaveCount(0);
    await expect(member.getByRole("heading", { name: "Аккаунт и доступ" })).toBeVisible();
    await member.getByRole("button", { name: "Завершить все сессии" }).click();
    await confirmSessions.getByRole("button", { name: "Завершить сессии" }).click();
    await expect(member.getByLabel("Логин", { exact: true })).toBeVisible();
  } finally {
    await Promise.allSettled([firstContext.close(), secondContext.close()]);
  }
});

test("revoked, expired and reused invitations never open a workspace", async ({
  page,
  browser,
}) => {
  await signIn(page);
  const revoked = await invite(page, "browser-revoked");
  expect(
    (
      await page.request.delete(
        `${origin}/api/admin/invitations/${revoked.id}`,
        { headers: await headers(page) },
      )
    ).status(),
  ).toBe(204);
  const used = await invite(page, "browser-once");
  const isolated = await browser.newContext();
  try {
    const visitor = await isolated.newPage();
    await accept(visitor, used.token);
    await openWorkspacePage(visitor, "Выйти из аккаунта");
    await expect(visitor.getByLabel("Логин", { exact: true })).toBeVisible();
    for (const token of [
      revoked.token,
      used.token,
      "expired-synthetic-token",
    ]) {
      await visitor.goto(`${origin}/#invite=${token}`);
      await expect.poll(() => new URL(visitor.url()).hash).toBe("");
      await expect(
        visitor.getByRole("heading", { name: "Принять приглашение" }),
      ).toBeVisible();
      await visitor.getByLabel("Пароль", { exact: true }).fill(password);
      await visitor
        .getByRole("button", { name: "Принять приглашение", exact: true })
        .click();
      await expect(visitor.getByRole("alert")).toHaveText(
        /Ссылка недействительна/,
      );
      expect((await visitor.request.get(`${origin}/api/jobs`)).status()).toBe(
        401,
      );
      await expect(visitor.getByRole("article")).toHaveCount(0);
    }
  } finally {
    await Promise.allSettled([isolated.close()]);
  }
});

test("personal settings drive real source adapters and matching, persist versions and reject stale edits", async ({
  page,
  browser,
}) => {
  await signIn(page);
  const first = await invite(page, "settings-junior");
  const second = await invite(page, "settings-office");
  const contexts = [await browser.newContext(), await browser.newContext()];
  try {
    const junior = await contexts[0].newPage();
    const office = await contexts[1].newPage();
    await accept(junior, first.token);
    await accept(office, second.token);
    for (const member of [junior, office]) {
      await openWorkspacePage(member, "Настройки поиска");
      await expect(member.getByLabel("Названия ролей и синонимы")).toHaveValue(
        "",
      );
      await openSources(member);
      await expect(member.getByText("Источники пока не добавлены.")).toBeVisible();
      await addBoard(member, "synthetic_company", "Личная доска", "eu");
      await member.getByRole("button", { name: "Критерии", exact: true }).click();
    }
    await junior
      .getByLabel("Названия ролей и синонимы")
      .fill("backend engineer");
    await office
      .getByLabel("Названия ролей и синонимы")
      .fill("product designer");
    await choosePlace(junior, "Где готов ездить в офис при гибриде", "Berlin", /^Берлин, Германия$/);
    await choosePlace(office, "Где готов работать в офисе", "Berlin", /^Берлин, Германия$/);
    for (const member of [junior, office]) {
      await member
        .getByRole("button", { name: "Сохранить", exact: true })
        .click();
      await expect(member.getByText(/^Сохранено ·/) ).toBeVisible();
      await openSources(member);
      await member
        .getByRole("button", { name: "Проверить Личная доска" })
        .click();
      await expect(
        member.getByText(
          /Источник доступен. Объявлений в пробном ответе: 3/,
        ),
      ).toBeVisible();
      expect(
        (await (await member.request.get(`${origin}/api/jobs`)).json()).total,
      ).toBe(0);
    }
    const stale = await contexts[0].newPage();
    await stale.goto(origin);
    await openWorkspacePage(stale, "Настройки поиска");
    await expect(stale.getByLabel("Названия ролей и синонимы")).toHaveValue(
      "backend engineer",
    );
    await openWorkspacePage(junior, "Настройки поиска");
    await junior.getByLabel("Навыки и инструменты").fill("python");
    await junior
      .getByRole("button", { name: "Сохранить", exact: true })
      .click();
    await expect(junior.getByText(/^Сохранено ·/) ).toBeVisible();
    await stale.getByLabel("Навыки и инструменты").fill("draft stale");
    await stale
      .getByRole("button", { name: "Сохранить", exact: true })
      .click();
    await expect(stale.getByRole("alert")).toContainText(
      "Настройки изменились в другой вкладке",
    );
    await expect(stale.getByRole("alert")).toBeInViewport();
    await expect(stale.getByLabel("Навыки и инструменты")).toHaveValue("draft stale");
    await stale
      .getByRole("button", { name: "Загрузить актуальные настройки" })
      .click();
    await expect(stale.getByText(
      "Актуальный вариант загружен в историю. Черновик сохранён в форме.",
      { exact: true },
    )).toBeVisible();
    await expect(stale.getByLabel("Навыки и инструменты")).toHaveValue("draft stale");
    await stale.getByText("Другие версии", { exact: true }).click();
    const latest = stale.locator(".profile-versions [data-active='true']");
    await latest.locator("summary").click();
    const editVersion = latest.getByRole("button", { name: "Редактировать эту версию" });
    const replace = stale.getByRole("dialog", { name: "Заменить несохранённые поля?" });
    await editVersion.click();
    await replace.getByRole("button", { name: "Оставить черновик" }).click();
    await expect(stale.getByLabel("Навыки и инструменты")).toHaveValue("draft stale");
    await expect(stale.getByLabel("Названия ролей и синонимы")).not.toBeFocused();
    await editVersion.click();
    await replace.getByRole("button", { name: "Заменить", exact: true }).click();
    await expect(stale.getByLabel("Навыки и инструменты")).toHaveValue("python");
    await expect(stale.getByLabel("Названия ролей и синонимы")).toBeFocused();
    await expect(stale.getByLabel("Названия ролей и синонимы")).toBeInViewport({ ratio: 1 });
    const sources = (
      await (await junior.request.get(`${origin}/api/sources`)).json()
    ).items;
    expect(
      (
        await office.request.get(
          `${origin}/api/sources/${sources[0].id}/history`,
        )
      ).status(),
    ).toBe(404);
    for (const [member, title, rejection] of [
      [junior, "Junior Backend Engineer", "Формат работы"],
      [office, "Product Designer", "Роль, обязанности и навыки"],
    ] as const) {
      await member
        .getByRole("button", { name: /Вакансии/ })
        .first()
        .click();
      await member
        .getByRole("button", { name: "Обновить поиск", exact: true })
        .click();
      await expect
        .poll(
          async () =>
            (await (await member.request.get(`${origin}/api/jobs`)).json())
              .total,
        )
        .toBe(1);
      await expect(
        member.getByRole("article", { name: title, exact: true }),
      ).toBeVisible();
      await expect(member.getByRole("article")).toHaveCount(1);
      const diagnostics = member.locator("details").filter({
        has: member.getByText("Как получилась эта выдача", { exact: true }),
      });
      await diagnostics.locator("summary").click();
      await expect(diagnostics.getByText("Получено 3 объявлений · дублей 0 · совпадений 1")).toBeVisible();
      await expect(diagnostics.getByText(`${rejection} · 2`, { exact: true })).toBeVisible();
      await member.reload();
      await expect(
        member.getByRole("article", { name: title, exact: true }),
      ).toBeVisible();
    }
    await openWorkspacePage(junior, "Настройки поиска");
    await openSources(junior);
    await junior.getByRole("button", { name: "Изменить Личная доска" }).click();
    const edit = junior.getByRole("dialog", { name: "Изменить подключение" });
    await edit.getByLabel("Идентификатор доски").fill("../private");
    await edit.getByRole("button", { name: "Сохранить", exact: true }).click();
    await expect(edit.getByRole("alert")).toContainText(
      "До 80 латинских букв, цифр, дефисов или подчёркиваний.",
    );
    await edit.getByLabel("Идентификатор доски").fill("synthetic_updated");
    await edit.getByRole("button", { name: "Сохранить", exact: true }).click();
    await expect(junior.getByText("Источник сохранён.")).toBeVisible();
    await junior.getByRole("button", { name: "Выключить Личная доска" }).click();
    await expect(junior.getByRole("button", { name: "Включить Личная доска" })).toBeVisible();
    expect(
      (
        await junior.request.post(`${origin}/api/search-runs`, {
          headers: await headers(junior),
        })
      ).status(),
    ).toBe(409);
    await junior.getByRole("button", { name: "Удалить Личная доска" }).click();
    await junior.getByRole("dialog", { name: "Удалить Личная доска?" })
      .getByRole("button", { name: "Удалить", exact: true }).click();
    await expect(
      junior.getByText("Источники пока не добавлены."),
    ).toBeVisible();
    expect(
      (
        await (
          await junior.request.get(
            `${origin}/api/sources/${sources[0].id}/history`,
          )
        ).json()
      ).items.at(-1).deleted,
    ).toBe(true);
    expect(
      (await (await office.request.get(`${origin}/api/sources`)).json()).items,
    ).toHaveLength(1);
    await junior.getByRole("button", { name: "Указать параметры вручную" }).click();
    const channel = junior.getByRole("dialog", { name: "Добавить подключение" });
    await channel.getByLabel("Тип источника").selectOption("telegram");
    await channel.getByLabel("Канал Telegram").fill("https://127.0.0.1/private");
    await channel.getByRole("button", { name: "Сохранить", exact: true }).click();
    await expect(channel.getByRole("alert")).toContainText("Имя канала: 5–32 латинских букв, цифр или подчёркиваний.");
    await channel.getByLabel("Канал Telegram").fill("public_jobs");
    await channel.getByRole("button", { name: "Сохранить", exact: true }).click();
    await junior
      .getByRole("button", { name: "Проверить Telegram · @public_jobs" })
      .click();
    await expect(
      junior.getByText("Источник ответил. Пробная выборка пуста."),
    ).toBeVisible();
    await junior.reload();
    await openWorkspacePage(junior, "Настройки поиска");
    await openSources(junior);
    await expect(
      junior.getByRole("heading", { name: "Telegram · @public_jobs" }),
    ).toBeVisible();
  } finally {
    await Promise.allSettled(contexts.map((context) => context.close()));
  }
});

async function configureSearch(page: Page, token: string, extraToken?: string) {
  await openWorkspacePage(page, "Настройки поиска");
  await page.getByLabel("Названия ролей и синонимы").fill("backend engineer");
  await page.getByRole("button", { name: "Сохранить", exact: true }).click();
  await expect(page.getByText(/^Сохранено ·/) ).toBeVisible();
  await addBoard(page, token);
  if (extraToken) await addBoard(page, extraToken);
  await page
    .getByRole("button", { name: /Вакансии/ })
    .first()
    .click();
}
async function launchSearch(page: Page, wait = true) {
  const response = page.waitForResponse(
    (response) =>
      response.url() === `${origin}/api/search-runs` &&
      response.request().method() === "POST",
  );
  await page
    .getByRole("button", { name: "Обновить поиск", exact: true })
    .click();
  const task = await (await response).json();
  if (wait) {
    await expect
      .poll(
        async () =>
          (
            await (
              await page.request.get(`${origin}/api/tasks/${task.id}`)
            ).json()
          ).status,
      )
      .toBe("ready");
    await expect(page.getByText(/^Поиск завершён/)).toBeVisible();
  }
  return task.id as string;
}

test("working language choices persist and exclude only explicit conflicts", async ({
  page,
  browser,
}) => {
  await signIn(page);
  const invitation = await invite(page, "working-languages");
  const context = await browser.newContext();
  try {
    const member = await context.newPage();
    await accept(member, invitation.token);
    await configureSearch(member, "working-languages");
    const jobCards = member.getByRole("article");
    const russian = member.getByRole("checkbox", { name: "Русскоязычные" });
    const english = member.getByRole("checkbox", { name: "Англоязычные" });
    const openCriteria = () => openWorkspacePage(member, "Настройки поиска");
    const search = async () => {
      await launchSearch(member);
    };
    const save = async () => {
      await member.getByRole("button", { name: "Сохранить", exact: true }).click();
      await expect(member.getByText(/^Сохранено ·/) ).toBeVisible();
    };
    const showMatches = async (labels: string[]) => {
      await expect(jobCards).toHaveCount(labels.length);
      for (const label of labels) {
        await expect(member.getByRole("article", {
          name: `Backend Engineer · ${label}`,
          exact: true,
        })).toBeVisible();
      }
    };
    await search();
    await expect(jobCards).toHaveCount(9);
    await expect(member.getByText("Компания из России", { exact: true })).toHaveCount(2);
    await openCriteria();
    await russian.check();
    await save();
    await member.reload();
    await openCriteria();
    await expect(russian).toBeChecked();
    await expect(english).not.toBeChecked();
    await member.getByText("Другие версии", { exact: true }).click();
    const versions = member.locator(".profile-versions li");
    await expect(versions).toHaveCount(1);
    const active = member.locator(".profile-versions [data-active='true']");
    await active.locator("summary").click();
    await expect(active.getByText("Русскоязычные", { exact: true })).toBeVisible();
    await member.getByRole("button", { name: /Вакансии/ }).first().click();
    await search();
    await showMatches([
      "Russian post", "English post", "Russian team", "Bilingual team", "Unknown language",
      "Russian company", "Russian customers",
    ]);
    await expect(member.getByText("Компания из России", { exact: true })).toHaveCount(1);

    await openCriteria();
    await russian.uncheck();
    await english.check();
    await save();
    await member.getByRole("button", { name: /Вакансии/ }).first().click();
    await search();
    await showMatches([
      "Russian post", "English post", "English team", "Bilingual team", "Unknown language",
      "Russian company", "English at Russian company", "Russian customers",
    ]);
    await expect(member.getByText("Компания из России", { exact: true })).toHaveCount(2);
  } finally {
    await context.close();
  }
});

test("personal schedules and administrator quotas persist while exhausted quotas block document calls", async ({
  page,
  browser,
}) => {
  await signIn(page);
  const issued = await invite(page, "stage7-quota-user");
  const context = await browser.newContext();
  try {
    const member = await context.newPage();
    await accept(member, issued.token);
    await activatePersonalCV(
      member,
      "Quota Example",
      "Backend Engineer with confirmed Python experience.",
    );
    await configureSearch(member, "stage7-quota");
    await launchSearch(member);
    const card = member.getByRole("article", {
      name: "Backend Engineer 00",
      exact: true,
    });
    await expect(card).toBeVisible();
    await openWorkspacePage(page, "Аккаунт и доступ");
    await page
      .getByRole("button", { name: "Расписание и лимиты", exact: true })
      .click();
    const quota = page.getByLabel("Суточный лимит stage7-quota-user");
    await expect(quota).toHaveValue("60");
    await quota.fill("0");
    await page
      .getByRole("button", { name: "Сохранить лимит stage7-quota-user" })
      .click();
    await expect
      .poll(
        async () =>
          (await (await member.request.get(`${origin}/api/usage`)).json())
            .daily_calls,
      )
      .toBe(0);
    await card.getByRole("button", { name: "Сделать CV", exact: true }).click();
    await expect(
      card.getByText(/Ваш суточный лимит OpenAI исчерпан/),
    ).toBeVisible();
    await expect(
      card.getByRole("link", { name: "Скачать PDF", exact: true }),
    ).toHaveCount(0);
    expect(
      (await (await member.request.get(`${origin}/api/usage`)).json())
        .used_calls,
    ).toBe(0);
    await quota.fill("3");
    await page
      .getByRole("button", { name: "Сохранить лимит stage7-quota-user" })
      .click();
    await expect
      .poll(
        async () =>
          (await (await member.request.get(`${origin}/api/usage`)).json())
            .daily_calls,
      )
      .toBe(3);
    await card.getByRole("button", { name: "Сделать CV", exact: true }).click();
    await expect(
      card.getByRole("link", { name: "Скачать PDF", exact: true }),
    ).toBeVisible();
    expect(
      (await (await member.request.get(`${origin}/api/usage`)).json())
        .used_calls,
    ).toBe(3);
    await openWorkspacePage(member, "Аккаунт и доступ");
    await member
      .getByRole("button", { name: "Расписание и лимиты", exact: true })
      .click();
    await expect(member.getByText(/Вызовы за .*: 3 из 3/)).toBeVisible();
    await expect(
      member.getByText("Общие ограничения исполнения", { exact: true }),
    ).toHaveCount(0);
    await member.getByLabel("Автоматический поиск").uncheck();
    await member.getByLabel("Интервал поиска в минутах").fill("60");
    await member.getByRole("button", { name: "Сохранить расписание" }).click();
    await expect(
      member.getByText("Настройки исполнения сохранены."),
    ).toBeVisible();
    await member.reload();
    await openWorkspacePage(member, "Аккаунт и доступ");
    await member
      .getByRole("button", { name: "Расписание и лимиты", exact: true })
      .click();
    await expect(member.getByLabel("Автоматический поиск")).not.toBeChecked();
    await expect(member.getByLabel("Интервал поиска в минутах")).toHaveValue(
      "60",
    );
    expect(
      (await member.request.get(`${origin}/api/admin/runtime`)).status(),
    ).toBe(403);
    expect(
      (await (await page.request.get(`${origin}/api/schedule`)).json()).enabled,
    ).toBe(true);
    await member.getByRole("button", { name: "Вакансии", exact: false }).first().click();
    await expect(member.getByText("Автоматическое обновление выключено", { exact: true })).toBeVisible();
  } finally {
    await context.close();
  }
});

test("frozen pages, partial source failures, missing feeds and personal run history survive reload", async ({
  page,
  browser,
}) => {
  await signIn(page);
  const invitation = await invite(page, "stage5-browser-history");
  const context = await browser.newContext();
  try {
    const member = await context.newPage();
    await accept(member, invitation.token);
    const originalTemplate = await activatePersonalCV(
      member,
      "Historical Example",
      "Backend Engineer with confirmed Python experience.",
    );
    await configureSearch(member, "stage5-history", "stage5-empty");
    const first = await launchSearch(member);
    await expect(member.getByRole("article")).toHaveCount(10);
    await expect(member.locator(".job-list")).toHaveAttribute(
      "aria-busy",
      "false",
    );
    await expectSearchResultsOrder(member, true);
    await member
      .getByRole("button", { name: "Страница 2", exact: true })
      .click();
    await expect(member.getByText("Страница 2 из 3")).toBeVisible();
    await expect(member).toHaveURL(/\?page=2$/);
    await member.reload();
    await expect(member.getByText("Страница 2 из 3")).toBeVisible();
    const firstPage = await (
      await member.request.get(`${origin}/api/jobs?run_id=${first}&page=2`)
    ).json();
    const titles = firstPage.items.map((item: { title: string }) => item.title);
    await expect(
      member.getByRole("article").getByRole("heading", { level: 2 }),
    ).toHaveText(titles);
    const firstFetched = firstPage.items[0].fetched_at;
    const second = await launchSearch(member);
    await expect(member.getByText("Страница 1 из 3")).toBeVisible();
    await expect(member.getByText(/Поиск завершён частично/)).toBeVisible();
    await expect(
      member.getByText(/Сохранённая вакансия: источник недоступен/),
    ).toHaveCount(10);
    const savedSecondPage = await (
      await member.request.get(`${origin}/api/jobs?run_id=${first}&page=2`)
    ).json();
    expect(savedSecondPage.items.map((item: { title: string }) => item.title)).toEqual(titles);
    const failedSummary = member.getByRole("region", { name: "Результат поискового запуска" });
    await expectStableControls(member.locator(".page-heading button, .pagination button"), async () => {
    await failedSummary.getByText("Проблемы источников: 1").click();
    await expect(failedSummary.getByText(/на стороне источника произошёл сбой/)).toBeVisible();
    }, "Проблемы источников");
    expect(
      (await (await member.request.get(`${origin}/api/jobs`)).json()).items[0]
        .fetched_at,
    ).toBe(firstFetched);
    const third = await launchSearch(member);
    await expect(member.getByText(/закрытие не установлено/)).toHaveCount(10);
    const fourth = await launchSearch(member);
    const currentCard = member.getByRole("article").first();
    await currentCard.getByText("Подробнее о вакансии", { exact: true }).click();
    await expect(
      currentCard.getByText("Changed requirements.", { exact: true }),
    ).toHaveText("Changed requirements.");
    await member.getByText("История поиска", { exact: true }).click();
    await member
      .getByRole("button", {
        name: `Открыть выдачу запуска ${first.slice(0, 8)}`,
      })
      .click();
    await expect(member.locator(".job-list")).toHaveAttribute("aria-busy", "false");
    await member.getByRole("article").first().getByText("Подробнее о вакансии", { exact: true }).click();
    await expect(
      member
        .getByRole("article")
        .first()
        .getByText("Original Python requirements.", { exact: true }),
    ).toHaveText("Original Python requirements.");
    const historicalCard = member.getByRole("article").first();
    const generationResponse = member.waitForResponse(
      (response) =>
        response.url().endsWith("/documents") &&
        response.request().method() === "POST",
    );
    await historicalCard
      .getByRole("button", { name: "Сделать CV", exact: true })
      .click();
    const queuedHistoricalTask = await (await generationResponse).json();
    await expect(
      historicalCard.getByRole("link", { name: "Скачать PDF", exact: true }),
    ).toBeVisible();
    const historicalListing = await (
      await member.request.get(
        `${origin}/api/jobs?snapshot_id=${queuedHistoricalTask.input_summary.job_version.snapshot_id}`,
      )
    ).json();
    const historicalTask = historicalListing.items[0].documents[0];
    expect(historicalTask.input_summary.job_version.run_id).toBe(first);
    expect(historicalTask.input_summary.job_version.snapshot_id).toBe(
      historicalListing.snapshot_id,
    );
    expect(historicalTask.input_summary.template_id).toBe(originalTemplate.id);
    await expect(
      historicalCard.getByText(/Эталон: Historical Example.docx/),
    ).toBeVisible();
    expect(
      (
        await (
          await member.request.get(`${origin}/api/search-runs/${second}`)
        ).json()
      ).errors,
    ).toHaveLength(1);
    for (const run of [first, second, third, fourth]) {
      expect(
        (await page.request.get(`${origin}/api/search-runs/${run}`)).status(),
      ).toBe(404);
    }
    await member
      .getByRole("article")
      .first()
      .getByRole("button", { name: "Не подходит", exact: true })
      .click();
    await member.getByRole("button", { name: "Архив", exact: true }).click();
    await expect(member.getByRole("article")).toHaveCount(1);
    await expect(member).toHaveURL(/\?view=archive$/);
    await member.reload();
    await expect(member.getByRole("heading", { name: "Архив вакансий" })).toBeVisible();
    await expect(member.getByRole("article")).toHaveCount(1);
  } finally {
    await context.close();
  }
});

test("full source failure keeps the last published results distinct from an empty success", async ({ page, browser }) => {
  await signIn(page);
  const invitation = await invite(page, "stage5-browser-total-failure");
  const context = await browser.newContext();
  try {
    const member = await context.newPage();
    await accept(member, invitation.token);
    await configureSearch(member, "stage5-total-failure");
    const failed = await launchSearch(member, false);
    await expect(member.getByRole("alert")).toContainText("Ни один источник не удалось загрузить");
    await expect(member.getByRole("heading", { name: "Выдача пока недоступна" })).toBeVisible();
    const before = await (await member.request.get("/api/jobs")).json();
    expect(before.last_search_at).toBeNull();

    await member.getByRole("button", { name: "Повторить поиск", exact: true }).click();
    await expect(member.getByText("Поиск завершён. Совпадений по вашим критериям нет.")).toBeVisible();
    await expect(member.getByRole("heading", { name: "Подходящих вакансий пока нет" })).toBeVisible();
    await launchSearch(member);
    const card = member.getByRole("article", { name: "Backend Engineer 00" });
    await expect(card).toBeVisible();
    const published = await (await member.request.get("/api/jobs")).json();

    await launchSearch(member, false);
    await expect(member.getByRole("alert")).toContainText("Показана предыдущая выдача.");
    await expect(card).toBeVisible();
    const retained = await (await member.request.get("/api/jobs")).json();
    expect(retained.last_search_at).toBe(published.last_search_at);
    expect(retained.latest_run_id).toBe(published.latest_run_id);
    await member.getByText("История поиска", { exact: true }).click();
    await expect(member.getByText("Совпадений нет", { exact: false })).toBeVisible();
    await expect(member.getByRole("button", { name: `Открыть выдачу запуска ${failed.slice(0, 8)}` })).toHaveCount(0);
    await member.reload();
    await expect(member.getByRole("alert")).toContainText("Показана предыдущая выдача.");
  } finally {
    await context.close();
  }
});

test("a run with changed settings is saved as superseded without publishing its old matches", async ({
  page,
  browser,
}) => {
  await signIn(page);
  const invitation = await invite(page, "stage5-browser-stale");
  const context = await browser.newContext();
  try {
    const member = await context.newPage();
    await accept(member, invitation.token);
    await configureSearch(member, "stage5-slow");
    const id = await launchSearch(member, false);
    await expect
      .poll(
        async () =>
          (await (await member.request.get(`${origin}/api/tasks/${id}`)).json())
            .status,
      )
      .toBe("running");
    const reads = await Promise.all([
      member.request.get(`${origin}/api/workspace`),
      member.request.get(`${origin}/api/jobs`),
    ]);
    expect(reads.map((response) => response.status())).toEqual([200, 200]);
    await openWorkspacePage(member, "Настройки поиска");
    await member
      .getByLabel("Названия ролей и синонимы")
      .fill("product designer");
    await member
      .getByRole("button", { name: "Сохранить", exact: true })
      .click();
    await expect(member.getByText(/^Сохранено ·/) ).toBeVisible();
    await expect
      .poll(
        async () =>
          (
            await (
              await member.request.get(`${origin}/api/search-runs/${id}`)
            ).json()
          ).state,
      )
      .toBe("superseded");
    expect(
      (await (await member.request.get(`${origin}/api/jobs`)).json()).total,
    ).toBe(0);
    await member
      .getByRole("button", { name: /Вакансии/ })
      .first()
      .click();
    await member.getByText("История поиска", { exact: true }).click();
    await expect(
      member.getByText(/Настройки изменились: сохранён в истории/),
    ).toBeVisible();
    await member
      .getByRole("button", { name: `Открыть выдачу запуска ${id.slice(0, 8)}` })
      .click();
    await expect(
      member.getByRole("article", { name: "Backend Engineer 00", exact: true }),
    ).toBeVisible();
    await expect(member.getByText(/текущая выдача не заменена/)).toBeVisible();
    await member
      .getByRole("button", { name: "Показать текущую выдачу" })
      .click();
    await expect(member.getByRole("article")).toHaveCount(0);
  } finally {
    await context.close();
  }
});

test("a new mobile member configures separate pages with keyboard, gets a first document and updates their own identity", async ({
  page,
  browser,
}) => {
  await signIn(page);
  const invitation = await invite(page, "stage8-mobile-designer");
  const context = await browser.newContext({
    viewport: { width: 390, height: 844 },
  });
  try {
    const member = await context.newPage();
    await accept(member, invitation.token);
    await expect(member.getByLabel("Текущий пользователь")).toHaveText(
      "stage8-mobile-designer",
    );
    const setup = member.getByRole("region", {
      name: "Состояние личного кабинета",
    });
    await expect(
      setup.getByRole("heading", { name: "Подготовьте личный кабинет" }),
    ).toBeVisible();
    await expect(setup.getByRole("region", { name: "Подготовьте личный кабинет" }).getByRole("button")).toHaveCount(1);
    const criteria = setup.getByRole("button", { name: "Настроить критерии" });
    await criteria.focus();
    await member.keyboard.press("Enter");
    await expect(
      member.getByRole("heading", { name: "Критерии", exact: true }),
    ).toBeFocused();
    await expect(setup.getByRole("heading", { name: "Подготовьте личный кабинет" })).toHaveCount(0);
    await expect(member.getByLabel("Названия ролей и синонимы")).toBeVisible();
    await expect(
      member.getByLabel("Учитывать дополнительные QA-названия"),
    ).toHaveCount(0);
    await member
      .getByLabel("Названия ролей и синонимы")
      .fill("product designer");
    await choosePlace(member, "Откуда могу работать удалённо", "Serbia", "Сербия");
    await member
      .getByRole("button", { name: "Сохранить", exact: true })
      .click();
    await expect(member.getByText(/^Сохранено ·/) ).toBeVisible();
    const sections = member.getByRole("navigation", { name: "Разделы поиска" });
    await sections
      .getByRole("button", { name: "Источники", exact: true })
      .click();
    await expect(
      member.getByRole("heading", { name: "Источники", exact: true }),
    ).toBeFocused();
    await expect(
      member.getByText("Источники пока не добавлены."),
    ).toBeVisible();
    await member.getByRole("button", { name: "Включить Remotive", exact: true }).click();
    const longName = "PersonalDesignerBoard".repeat(4);
    await addBoard(member, "synthetic_company", longName);
    await expect(
      member.getByRole("heading", { name: longName, exact: true }),
    ).toBeVisible();
    await member.screenshot({
      path: "test-results/stage8-mobile-sources.png",
      fullPage: true,
    });
    expect(
      await member.evaluate(
        () => document.documentElement.scrollWidth <= window.innerWidth,
      ),
    ).toBe(true);
    await sections
      .getByRole("button", { name: "Критерии", exact: true })
      .click();
    await member
      .getByLabel("Названия ролей и синонимы")
      .fill("product designer, UX designer");
    await sections
      .getByRole("button", { name: "Источники", exact: true })
      .click();
    await sections
      .getByRole("button", { name: "Критерии", exact: true })
      .click();
    await expect(member.getByLabel("Названия ролей и синонимы")).toHaveValue(
      "product designer, UX designer",
    );
    await member.getByRole("button", { name: "Вакансии", exact: true }).click();
    await expect(member.getByRole("heading", { name: "Подходящие вакансии" })).toBeVisible();
    await member.goBack();
    await expect(member).toHaveURL(/\?view=criteria$/);
    await expect(member.getByLabel("Названия ролей и синонимы")).toHaveValue("product designer, UX designer");
    await member
      .getByRole("button", { name: "Сохранить", exact: true })
      .click();
    await expect(member.getByText(/^Сохранено ·/) ).toBeVisible();
    await member
      .getByRole("button", { name: /Вакансии/ })
      .first()
      .click();
    await launchSearch(member);
    await expect(member.locator(".job-list")).toHaveAttribute("aria-busy", "false");
    const card = member.getByRole("article", {
      name: "Product Designer",
      exact: true,
    });
    await expect(card).toBeVisible();
    await expect(card).not.toContainText("Manual");
    await member.evaluate(() => window.scrollTo(0, 0));
    await expect(card).toBeInViewport();
    const details = card.getByText("Подробнее о вакансии", { exact: true });
    const searchReason = card.getByText("Почему вакансия в выдаче", { exact: true });
    await expect(searchReason).toBeHidden();
    await details.press("Enter");
    await expect(searchReason).toBeVisible();
    await member.getByRole("button", { name: "Открыть эталон CV" }).click();
    await activatePersonalCV(
      member,
      "Designer First",
      "Product Designer building accessible interfaces with Figma.",
    );
    await member
      .getByRole("button", { name: /Вакансии/ })
      .first()
      .click();
    await expect(
      setup.getByRole("heading", { name: "Подготовьте личный кабинет" }),
    ).toHaveCount(0);
    await card.getByRole("button", { name: "Сделать CV", exact: true }).click();
    await expect(
      card.getByRole("link", { name: "Скачать PDF", exact: true }),
    ).toBeVisible();
    await openWorkspacePage(member, "Аккаунт и доступ");
    const displayName = "Александра" + "ОченьДлинноеИмя".repeat(5);
    await member.getByLabel("Отображаемое имя").fill(displayName);
    await member.getByRole("button", { name: "Сохранить имя" }).click();
    await expect(member.getByLabel("Текущий пользователь")).toHaveText(
      displayName,
    );
    await member.reload();
    await expect(member.getByLabel("Текущий пользователь")).toHaveText(
      displayName,
    );
    expect(
      await member.evaluate(
        () => document.documentElement.scrollWidth <= window.innerWidth,
      ),
    ).toBe(true);
    await member
      .getByRole("button", { name: "OpenAI за сутки: 3 из 60" })
      .click();
    await expect(
      member.getByRole("heading", { name: "Использование OpenAI" }),
    ).toBeVisible();
    await member.screenshot({
      path: "test-results/stage8-mobile-account.png",
      fullPage: true,
    });
    await member.locator(".skip-link").focus();
    await member.keyboard.press("Enter");
    await expect(member.locator("#main-content")).toBeFocused();
    await openWorkspacePage(member, "Выйти из аккаунта");
    await expect(member.getByLabel("Логин", { exact: true })).toBeVisible();
    await expect(member.getByLabel("Текущий пользователь")).toHaveCount(0);
    await expect(member.getByRole("article")).toHaveCount(0);
  } finally {
    await context.close();
  }
});

test("access links leave URLs before slow startup, can be cancelled and recover a password without leaking tokens", async ({
  page,
  browser,
}) => {
  await signIn(page);
  const invitation = await invite(page, "stage8-access");
  const context = await browser.newContext();
  try {
    const member = await context.newPage();
    const requests: string[] = [];
    member.on("request", (request) => requests.push(request.url()));
    let resume!: () => void;
    const held = new Promise<void>((resolve) => {
      resume = resolve;
    });
    await member.route("**/api/session", async (route) => {
      await held;
      await route.continue();
    });
    await chooseRussianGuestLocale(member);
    await member.goto(`${origin}/#invite=${invitation.token}`, {
      waitUntil: "domcontentloaded",
    });
    await expect.poll(() => new URL(member.url()).hash).toBe("");
    await expect(
      member.getByRole("heading", { name: "Принять приглашение" }),
    ).toHaveCount(0);
    resume();
    await expect(
      member.getByRole("button", { name: "Вернуться ко входу" }),
    ).toBeVisible();
    await member.unroute("**/api/session");
    await member.getByRole("button", { name: "Вернуться ко входу" }).click();
    await expect(member.getByLabel("Логин", { exact: true })).toBeVisible();
    expect(requests.some((url) => url.includes(invitation.token))).toBe(false);
    await accept(member, invitation.token);
    await openWorkspacePage(member, "Выйти из аккаунта");
    const issued = await page.request.post(
      `${origin}/api/admin/users/${invitation.user_id}/password-resets`,
      { headers: await headers(page) },
    );
    expect(issued.status()).toBe(201);
    const recovery = await issued.json();
    await member.goto(`${origin}/#reset=${recovery.token}`);
    await expect.poll(() => new URL(member.url()).hash).toBe("");
    await member
      .getByLabel("Пароль", { exact: true })
      .fill(password + "-recovered");
    await clickWithRussianAccountLocale(member, member.getByRole("button", { name: "Сохранить новый пароль", exact: true }));
    await expect(member.getByLabel("Текущий пользователь")).toHaveText("stage8-access");
    await openWorkspacePage(member, "Выйти из аккаунта");
    await member.getByLabel("Логин", { exact: true }).fill("stage8-access");
    await member.getByLabel("Пароль", { exact: true }).fill(password);
    await member.getByRole("button", { name: "Войти", exact: true }).click();
    await expect(member.getByLabel("Пароль", { exact: true })).toHaveAttribute(
      "aria-invalid",
      "true",
    );
    await member
      .getByLabel("Пароль", { exact: true })
      .fill(password + "-recovered");
    await member.getByLabel("Пароль", { exact: true }).press("Enter");
    await expect(member.getByLabel("Текущий пользователь")).toHaveText(
      "stage8-access",
    );
    expect(requests.some((url) => url.includes(recovery.token))).toBe(false);
    const summary = await member.request.get(`${origin}/api/workspace`);
    expect(summary.status()).toBe(200);
    expect(summary.headers()["cache-control"]).toBe("no-store");
    expect(summary.headers()["referrer-policy"]).toBe("no-referrer");
  } finally {
    await context.close();
  }
});

test("large board and partial Telegram search publish together with compact source diagnostics", async ({ page, browser }) => {
  await signIn(page);
  const issued = await invite(page, "stage-search-fix");
  const context = await browser.newContext();
  try {
    const member = await context.newPage();
    await accept(member, issued.token);
    await configureSearch(member, "stage-search-fix");
    for (const source of [
      { kind: "greenhouse", config: { token: "stage-search-fix" } },
      { kind: "telegram", config: { handle: "partial_jobs" } },
    ]) {
      const added = await member.request.post(`${origin}/api/sources`, {
        headers: await headers(member), data: source,
      });
      expect(added.status()).toBe(201);
    }
    await member.reload();
    const runId = await launchSearch(member);
    const result = await (await member.request.get(`${origin}/api/search-runs/${runId}`)).json();
    expect(result.sources.find((source: {kind: string}) => source.kind === "greenhouse").count).toBe(300);
    const telegram = result.sources.find((source: {kind: string}) => source.kind === "telegram");
    expect(telegram.count).toBe(1);
    expect(telegram.error).toBe("HTTP_429");
    const summary = member.getByRole("region", { name: "Результат поискового запуска" });
    await expect(summary.getByText("Проблемы источников: 1")).toBeVisible();
    const reason = summary.getByText(/Telegram · @partial_jobs: источник временно/);
    await expect(reason).not.toBeVisible();
    await summary.getByText("Проблемы источников: 1").click();
    await expect(reason).toBeVisible();
    await summary.getByText("Источники поиска: 3").click();
    await expect(summary.getByText(/Telegram · @partial_jobs · получено частично · объявлений: 1/)).toBeVisible();
    await member.screenshot({ path: "test-results/search-source-diagnostics.png", fullPage: true });
    await member.reload();
    await expect(member.getByRole("article")).toHaveCount(10);
  } finally {
    await context.close();
  }
});

test("criteria disclosures respond to hover and focus follows the form field borders", async ({ page, browser }) => {
  await signIn(page);
  const issued = await invite(page, "criteria-focus");
  const context = await browser.newContext();
  try {
    const member = await context.newPage();
    await accept(member, issued.token);
    await openWorkspacePage(member, "Настройки поиска");
    const summary = member.locator("summary").filter({ hasText: "Дополнительные настройки" });
    const queries = member.getByLabel("Запросы для сайтов вакансий");
    const preset = member.getByRole("combobox", { name: "Шаблон поиска", exact: true });
    const remote = member.getByRole("checkbox", { name: "Удалённо", exact: true });
    const geography = member.getByRole("group", { name: "География вакансии и рабочие часы" });
    const workplace = member.getByRole("group", { name: "Формат работы по локациям" });
    async function layout() {
      const [advanced, locations, formats] = await Promise.all([
        summary.locator("..").boundingBox(), geography.boundingBox(), workplace.boundingBox(),
      ]);
      expect(advanced).not.toBeNull();
      expect(locations).not.toBeNull();
      expect(formats).not.toBeNull();
      return { advanced: advanced!, locations: locations!, formats: formats! };
    }
    for (const width of [320, 800, 801, 1440]) {
      await member.setViewportSize({ width, height: 900 });
      await expect(queries).toBeHidden();
      await member.mouse.move(0, 0);
      const restingFill = await summary.evaluate((element) => getComputedStyle(element).backgroundColor);
      await summary.hover();
      await expect(summary).toHaveCSS("cursor", "pointer");
      await expect(summary).not.toHaveCSS("background-color", restingFill);
      const closed = await layout();
      const gap = closed.locations.y - closed.advanced.y - closed.advanced.height;
      expect(closed.locations.x).toBeCloseTo(closed.advanced.x, 0);
      expect(closed.locations.width).toBeCloseTo(closed.advanced.width, 0);
      expect(gap).toBeCloseTo(20, 0);
      await summary.click();
      await expect(queries).toBeVisible();
      const opened = await layout();
      expect(opened.advanced.height).toBeGreaterThan(closed.advanced.height);
      expect(opened.locations.y - opened.advanced.y - opened.advanced.height).toBeCloseTo(gap, 0);
      if (width > 800) {
        expect(opened.formats.x).toBeGreaterThan(opened.locations.x + opened.locations.width);
        expect(opened.formats.y).toBeCloseTo(opened.advanced.y, 0);
      } else {
        expect(opened.formats.x).toBeCloseTo(opened.locations.x, 0);
        expect(opened.formats.y).toBeGreaterThanOrEqual(opened.locations.y + opened.locations.height);
      }
      await summary.press("Enter");
      await expect(queries).toBeHidden();
      await expectFocusAtEdge(summary);
      const reclosed = await layout();
      expect(reclosed.locations.y - reclosed.advanced.y).toBeCloseTo(closed.locations.y - closed.advanced.y, 0);

      for (const name of ["Откуда могу работать удалённо", "Предпочтения по локации вакансии"]) {
        const field = member.getByRole("combobox", { name, exact: true });
        await field.click();
        await expectFocusAtEdge(field);
      }
      await preset.focus();
      await member.keyboard.press("Shift+Tab");
      await member.keyboard.press("Tab");
      await expectFocusAtEdge(preset);

      await expect(remote).toBeChecked();
      await remote.press("Space");
      await expect(remote).not.toBeChecked();
      await expectFocusAtEdge(remote);
      const uncheckedColor = await remote.evaluate((element) => getComputedStyle(element).outlineColor);
      await remote.press("Space");
      await expect(remote).toBeChecked();
      await expectFocusAtEdge(remote);
      await expect(remote).not.toHaveCSS("outline-color", uncheckedColor);
    }
  } finally {
    await context.close();
  }
});

test("layout stays aligned across workspace pages at compact widths", async ({ page, browser }) => {
  test.setTimeout(180000);
  await checkWorkspaceLayout(page, browser, {
    widths: [320, 360, 390, 620, 621, 768, 800],
    login: "design-layout-compact",
  });
});

test("layout stays aligned across workspace pages at wide widths", async ({ page, browser }) => {
  test.setTimeout(180000);
  await checkWorkspaceLayout(page, browser, {
    widths: [801, 900, 1024, 1150, 1151, 1440, 1920],
    login: "design-layout-wide",
    checkOverview: true,
  });
});

async function checkWorkspaceLayout(
  page: Page,
  browser: Browser,
  { widths, login: memberLogin, checkOverview }: {
    widths: number[];
    login: string;
    checkOverview?: boolean;
  },
) {
  await signIn(page);
  const issued = await invite(page, memberLogin);
  const context = await browser.newContext();
  const guest = await browser.newContext();
  try {
    const member = await context.newPage();
    const login = await guest.newPage();
    await accept(member, issued.token);
    await member.request.patch(`${origin}/api/account`, {
      headers: await headers(member), data: { display_name: "LayoutParticipant".repeat(6) },
    });
    await member.reload();
    await context.route("https://example.com/**", (route) => route.fulfill({ body: "Synthetic vacancy" }));
    await chooseRussianGuestLocale(login);
    await login.goto(origin);
    await expect(login).toHaveTitle("getCareer · Поиск работы");
    await expect(member).toHaveTitle("getCareer · Поиск работы");
    await expect(member.locator(".main-footer").getByText("getCareer", { exact: true })).toBeVisible();
    const memberBrand = member.getByRole("link", { name: "getCareer", exact: true });
    const loginBrand = login.getByRole("link", { name: "getCareer", exact: true });
    async function contained(target: Page) {
      await expectReadableColors(target);
      await expectLayoutIntegrity(target);
      const { width, content, fieldsets, controls } = await target.evaluate(() => {
        function visibleBounds(element: Element) {
          const { x, y, width, height } = element.getBoundingClientRect();
          if (!width || !height || getComputedStyle(element).visibility !== "visible") return null;
          return { x, y, width };
        }

        const fieldsets = Array.from(document.querySelectorAll(".search-settings fieldset"))
          .flatMap((panel) => {
            const panelBox = visibleBounds(panel);
            if (!panelBox) return [];
            const title = panel.querySelector(":scope > :is(.criteria-section-title, legend)");
            const inset = parseFloat(getComputedStyle(panel).paddingInlineStart);
            return [{ panelBox, titleBox: title && visibleBounds(title), inset }];
          });
        const controls = Array.from(document.querySelectorAll(
          "input:not([type=hidden]):not([type=file]), select, textarea",
        )).map(visibleBounds).filter((bounds) => bounds !== null);
        return {
          width: document.documentElement.clientWidth,
          content: document.documentElement.scrollWidth,
          fieldsets,
          controls,
        };
      });
      expect(content).toBeLessThanOrEqual(width + 1);
      for (const { panelBox, titleBox, inset } of fieldsets) {
        expect(titleBox).not.toBeNull();
        expect(titleBox!.y - panelBox.y).toBeGreaterThanOrEqual(16);
        expect(titleBox!.x - panelBox.x).toBeGreaterThanOrEqual(inset);
        expect(titleBox!.x + titleBox!.width).toBeLessThanOrEqual(panelBox.x + panelBox.width - inset);
      }
      for (const bounds of controls) {
        expect(bounds.x).toBeGreaterThanOrEqual(0);
        expect(bounds.x + bounds.width).toBeLessThanOrEqual(width + 1);
      }
    }
    for (const width of widths) {
      await member.setViewportSize({ width, height: 960 });
      await login.setViewportSize({ width, height: 960 });
      await expect(member.getByRole("heading", { name: "Подготовьте личный кабинет" })).toBeVisible();
      await expect(memberBrand).toBeVisible();
      await expect(loginBrand).toBeVisible();
      if (width <= 620) {
        const brand = await memberBrand.boundingBox();
        const account = await member.locator(".topbar-account").boundingBox();
        expect(brand!.x + brand!.width).toBeLessThan(account!.x);
        const navigation = member.getByRole("navigation", { name: "Основная навигация" });
        const sections = navigation.getByRole("button");
        await expect(sections).toHaveCount(3);
        const sectionTops = await sections.evaluateAll((buttons) => buttons.map((button) => button.getBoundingClientRect().top));
        expect(Math.max(...sectionTops) - Math.min(...sectionTops)).toBeLessThanOrEqual(1);
        await expect(sections.first()).toHaveCSS("box-shadow", /0px -3px/);
        const accountToggle = member.getByLabel(/^Меню аккаунта ·/);
        await accountToggle.click();
        const menu = member.getByRole("navigation", { name: "Меню аккаунта" });
        await expect(menu.getByRole("button")).toHaveCount(4);
        for (const button of [...await sections.all(), ...await menu.getByRole("button").all()]) {
          const box = await button.boundingBox();
          expect(box!.x).toBeGreaterThanOrEqual(0);
          expect(box!.x + box!.width).toBeLessThanOrEqual(width);
          expect(box!.height).toBeGreaterThanOrEqual(44);
        }
        await member.keyboard.press("Escape");
        await expect(menu).toBeHidden();
      }
      await contained(member);
      await contained(login);
      const passwordField = login.getByLabel("Пароль", { exact: true });
      await passwordField.focus();
      await passwordField.press("Shift+Tab");
      await login.keyboard.press("Tab");
      await expectFocusAtEdge(passwordField);
      const submit = login.locator(".primary");
      await login.mouse.move(0, 0);
      const restingFill = await submit.evaluate((element) => getComputedStyle(element).backgroundColor);
      await submit.hover();
      await expect.poll(() => submit.evaluate((element) => getComputedStyle(element).backgroundColor)).not.toBe(restingFill);
      await expectReadableColors(login);
      await passwordField.hover();
      const guide = member.getByRole("region", { name: "Подготовьте личный кабинет" });
      const action = guide.getByRole("button", { name: "Настроить критерии" });
      await expect(guide.getByRole("button")).toHaveCount(1);
      const buttonBox = (await action.boundingBox())!;
      const copyBox = (await guide.locator(":scope > div").boundingBox())!;
      expect(buttonBox.height).toBeGreaterThanOrEqual(44);
      expect(Math.max(buttonBox.x - copyBox.x - copyBox.width, buttonBox.y - copyBox.y - copyBox.height)).toBeGreaterThanOrEqual(8);
      await member.screenshot({ path: `test-results/design-setup-${width}.png`, fullPage: true });
      await login.screenshot({ path: `test-results/design-login-${width}.png`, fullPage: true });
    }
    await member.setViewportSize({ width: 1440, height: 1050 });
    await activatePersonalCV(member, "Layout Example", "Backend Engineer with confirmed Python experience.", `${"DetailedCandidateReference_".repeat(4)}LayoutExample.docx`);
    await configureSearch(member, "stage-design-layout");
    const sourceList = (await (await member.request.get(`${origin}/api/sources`)).json()).items;
    await member.request.patch(`${origin}/api/sources/${sourceList[0].id}`, {
      headers: await headers(member),
      data: { expected_version: sourceList[0].version, config: { ...sourceList[0].config, name: "VeryLongSourceName".repeat(6) } },
    });
    await member.reload();
    await launchSearch(member);
    await member.getByRole("article").first().getByRole("button", { name: "Сделать CV", exact: true }).click();
    await expect(member.getByRole("link", { name: "Скачать PDF", exact: true })).toBeVisible();
    await openWorkspacePage(member, "Эталон CV");
    await member.getByLabel("Файл эталонного CV").setInputFiles({
      name: `${"DetailedCandidateDraft_".repeat(4)}LayoutExample.docx`,
      mimeType: "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
      buffer: readFileSync(path.resolve("../tests/fixtures/candidate.docx")),
    });
    await expect(member.getByRole("heading", { name: "Факты из вашего CV" })).toBeVisible();
    const message = member.getByRole("textbox", { name: "Сообщение агенту", exact: true });
    await message.fill(`Сохраните подтверждённые сведения. Обсудим пример: https://example.com/${"long-reference-".repeat(12)}`);
    await expectFocusAtEdge(message);
    await member.getByRole("button", { name: "Отправить", exact: true }).click();
    await expect(member.locator(".message-assistant")).toBeVisible();
    for (const width of widths) {
      await member.setViewportSize({ width, height: 1050 });
      const inspectExpanded = width === 390 || width === 1440;
      for (const [button, heading, image] of [
        ["Вакансии", "Подходящие вакансии", "jobs"],
        ["Отклики", "Отклики", "applied"],
        ["Архив", "Архив вакансий", "archive"],
        ["Эталон CV", "Эталон CV", "profile"],
        ["Настройки поиска", "Настройки поиска", "criteria"],
        ["Аккаунт и доступ", "Аккаунт и доступ", "account"],
      ]) {
        await openWorkspacePage(member, button);
        await expect(member.getByRole("heading", { level: 1, name: heading, exact: true })).toBeVisible();
        await expect(member.getByRole("status").filter({ hasText: /Загружаем/ })).toHaveCount(0);
        if (image === "applied" || image === "archive") {
          await expect(member.getByRole("button", { name: "Перейти к вакансиям" })).toBeVisible();
        }
        await contained(member);
        if (image === "profile") {
          await member.locator(".draft-item").first().click();
          await expect(member.getByRole("heading", { name: "Факты из вашего CV" })).toBeVisible();
          await contained(member);
          if (inspectExpanded) {
            const template = member.locator(".template-summary");
            const editor = member.locator(".facts-editor");
            const icon = await template.locator(".template-symbol").boundingBox();
            expect(icon?.width).toBe(icon?.height);
            await expect(template.locator("h2")).toHaveCSS("font-family", /^Arial\b/);
            await expect(template.locator(".template-summary-text > p").first()).toHaveCSS("font-size", "14px");
            await expect(template.locator(".template-summary-text > p").first()).toHaveCSS("font-weight", "400");
            const [templateBox, editorBox] = await Promise.all([template.boundingBox(), editor.boundingBox()]);
            expect(editorBox!.y - templateBox!.y - templateBox!.height).toBeGreaterThanOrEqual(20);
            await inspectDisclosures(member, template, template.locator(".template-actions .button"));
            await inspectDisclosures(member, editor, editor.locator(".editor-actions button"));
          }
        }
        if (image === "jobs") {
          await expectSearchResultsOrder(member);
          if (inspectExpanded) {
            const controls = member.locator(
              ".page-heading button, .job-top-actions button, .job-actions .button, .job-footer button, .task-status button, .download-link",
            );
            await inspectDisclosures(member, member.locator("body"), controls);
            const preview = member.getByRole("button", { name: "Содержание и подтверждённые факты", exact: true });
            const previewPanel = member.getByRole("region", { name: "Проверенное содержание документа" });
            await preview.scrollIntoViewIfNeeded();
            await expectStableControls(controls, async () => {
              await preview.click();
              await expect(previewPanel.locator("details").first()).toBeVisible();
            }, "Содержание документа");
            await inspectDisclosures(member, previewPanel, controls);
            await preview.click();
          }
          const popupWait = member.waitForEvent("popup");
          await member.getByRole("link", { name: "Перейти на страницу вакансии" }).click();
          await (await popupWait).close();
          const dialog = member.getByRole("dialog", { name: "Ты откликнулся?" });
          await expect(dialog).toBeVisible();
          await expectLayoutIntegrity(member);
          const bounds = await dialog.boundingBox();
          expect(bounds!.x).toBeGreaterThanOrEqual(0);
          expect(bounds!.x + bounds!.width).toBeLessThanOrEqual(width + 1);
          await member.screenshot({ path: `test-results/design-dialog-${width}.png` });
          await member.getByRole("button", { name: "Нет", exact: true }).click();
          await expect(member.locator(".job-list")).toHaveAttribute("aria-busy", "false");
          await expect(member.locator(".job-list")).toHaveCSS("opacity", "1");
          await contained(member);
          if (width === 320 || width === 1440) {
            await member.getByRole("button", { name: "Добавить вакансию" }).click();
            const addDialog = member.getByRole("dialog", { name: "Добавить вакансию" });
            await expect(addDialog).toHaveCSS("border-radius", "24px");
            await expect(addDialog).not.toHaveCSS("box-shadow", "none");
            await expectLayoutIntegrity(member);
            await member.screenshot({ path: `test-results/design-manual-${width}.png` });
            await addDialog.getByRole("button", { name: "Отмена" }).click();
          }
        }
        if (image === "criteria") {
          if (inspectExpanded) {
            await inspectDisclosures(member, member.locator(".search-settings"), member.locator(".version-heading button, .settings-sections button"));
            const remote = member.getByRole("combobox", { name: "Откуда могу работать удалённо", exact: true });
            await remote.scrollIntoViewIfNeeded();
            await expectStableControls(member.locator(".workplace-options input, .version-heading button"), async () => {
              await remote.fill("Berlin");
              await expect(member.getByRole("option", { name: /^Берлин, Германия$/ })).toBeVisible();
            }, "Подсказки географии");
            await remote.press("Escape");
            await remote.clear();
          }
          await member.getByRole("button", { name: "Источники", exact: true }).click();
          const sourceToggle = member.getByRole("button", { name: /^Выключить VeryLongSourceName/ });
          await expect(sourceToggle).toBeVisible();
          const toggleBox = await sourceToggle.boundingBox();
          expect(toggleBox!.height).toBeGreaterThanOrEqual(44);
          expect(toggleBox!.x + toggleBox!.width).toBeLessThanOrEqual(width + 1);
          await contained(member);
          if (inspectExpanded) {
            await inspectDisclosures(member, member.locator(".search-settings"), member.locator(".source-actions .button, .source-connect button"));
          }
          await member.screenshot({ path: `test-results/design-sources-${width}.png`, fullPage: true });
          await member.getByRole("button", { name: "Критерии", exact: true }).click();
          await member.getByText("Другие версии", { exact: true }).hover();
          await contained(member);
        }
        if (image === "account") {
          await expectStableControls(member.locator(".account-sections button"), async () => {
          await member.getByRole("button", { name: "Расписание и лимиты", exact: true }).click();
          await expect(member.getByRole("heading", { name: "Ваше расписание поиска" })).toBeVisible();
          }, "Расписание и лимиты");
          await contained(member);
          await member.getByLabel("Интервал поиска в минутах").fill("1");
          await member.getByRole("button", { name: "Сохранить расписание", exact: true }).click();
          expect(await member.getByLabel("Интервал поиска в минутах").evaluate((input: HTMLInputElement) => input.validity.rangeUnderflow)).toBe(true);
          await member.getByLabel("Интервал поиска в минутах").fill("180");
        }
        if (width >= 1024) {
          const mainBox = await member.locator("main").boundingBox();
          const headingBox = await member.getByRole("heading", { level: 1 }).boundingBox();
          expect(headingBox!.x).toBeGreaterThan(mainBox!.x);
        }
        await member.evaluate(() => window.scrollTo(0, 0));
        await member.screenshot({ path: `test-results/design-${image}-${width}.png`, fullPage: true });
      }
    }
    if (checkOverview) {
      await openWorkspacePage(page, "Аккаунт и доступ");
      await page.getByRole("button", { name: "Расписание и лимиты", exact: true }).click();
      await page.getByRole("button", { name: "Открыть диагностику", exact: true }).click();
      for (const width of [390, 1440]) {
        await page.setViewportSize({ width, height: 1050 });
        await contained(page);
        await page.evaluate(() => window.scrollTo(0, 0));
        await page.screenshot({ path: `test-results/design-admin-${width}.png`, fullPage: true });
      }
      const renamed = await member.request.patch(`${origin}/api/account`, {
        headers: await headers(member), data: { display_name: "Алексей Смирнов" },
      });
      expect(renamed.ok()).toBe(true);
      await member.reload();
      await member.getByRole("button", { name: "Вакансии", exact: true }).click();
      await expect(member.getByRole("heading", { name: "Подходящие вакансии", exact: true })).toBeVisible();
      await expect(member.getByRole("status").filter({ hasText: /Загружаем|Подбираем/ })).toHaveCount(0);
      await expect(member.getByRole("article").first()).toBeVisible();
      await member.locator(".list-meta").click();
      for (const width of [390, 1440]) {
        await member.setViewportSize({ width, height: 1050 });
        await contained(member);
        await member.screenshot({ path: `test-results/palette-overview-${width}.png`, fullPage: true });
      }
    }
  } finally {
    await Promise.all([context.close(), guest.close()]);
  }
}

test("manual vacancy preview saves privately and both documents use the checked pipeline", async ({ page, browser }) => {
  await signIn(page);
  const invitation = await invite(page, "feedback-manual");
  const context = await browser.newContext({ acceptDownloads: true });
  try {
    const member = await context.newPage();
    await accept(member, invitation.token);
    await member.getByRole("button", { name: "Добавить вакансию" }).click();
    let dialog = member.getByRole("dialog", { name: "Добавить вакансию" });
    await dialog.getByLabel("Ссылка на вакансию").fill("https://job-boards.greenhouse.io/stage-feedback/jobs/100");
    await dialog.getByRole("button", { name: "Получить предпросмотр" }).click();
    await expect(dialog.getByLabel("Название вакансии")).toHaveValue("Platform Specialist");
    await expect(dialog.getByLabel("Название вакансии")).toBeFocused();
    await expect(dialog.getByLabel("Название вакансии")).toBeInViewport({ ratio: 1 });
    expect((await (await member.request.get(`${origin}/api/jobs?tab=manual`)).json()).total).toBe(0);
    await dialog.getByRole("button", { name: "Сохранить вакансию" }).click();
    let card = member.getByRole("article", { name: "Platform Specialist", exact: true });
    await expect(card).toBeVisible();
    await card.getByRole("button", { name: "Сделать CV", exact: true }).click();
    await card.getByRole("button", { name: "Открыть профиль" }).click();
    await activatePersonalCV(member, "Manual Candidate", "I built reliable educational platforms with Python.");
    await member.getByRole("button", { name: "Вернуться к добавленным вакансиям" }).click();
    card = member.getByRole("article", { name: "Platform Specialist", exact: true });
    await card.getByRole("button", { name: "Сделать CV", exact: true }).click();
    await card.getByRole("button", { name: "Сделать письмо", exact: true }).click();
    await expect(card.getByRole("link", { name: "Скачать PDF" })).toHaveCount(2);
    for (const kind of ["CV", "Сопроводительное письмо"]) {
      const document = card.locator(".task-status").filter({
        has: member.getByText(kind, { exact: true }),
      });
      await expect(document.getByRole("link")).toHaveText([
        "Просмотреть PDF", "Скачать PDF", "Скачать DOCX",
      ]);
      const received = member.waitForEvent("download");
      await document.getByRole("link", { name: "Скачать PDF" }).click();
      expect(await (await received).failure()).toBeNull();
    }
    const job = (await (await member.request.get(`${origin}/api/jobs?tab=manual`)).json()).items[0];
    expect((await page.request.post(`${origin}/api/jobs/${job.id}/check-posting`, {
      headers: await headers(page), data: { request_id: "foreign-posting" },
    })).status()).toBe(404);
    await member.getByRole("button", { name: "Добавить вакансию" }).click();
    dialog = member.getByRole("dialog", { name: "Добавить вакансию" });
    await dialog.getByLabel("Ссылка на вакансию").fill("https://example.test/absent");
    await dialog.getByRole("button", { name: "Получить предпросмотр" }).click();
    await expect(dialog.getByText(/Вставьте текст вакансии/)).toBeVisible();
    await expect(dialog.getByLabel("Текст вакансии")).toBeFocused();
    await expect(dialog.getByLabel("Текст вакансии")).toBeInViewport({ ratio: 1 });
    await dialog.getByRole("button", { name: "Заполнить вручную" }).click();
    await dialog.getByLabel("Название вакансии").fill("Platform Specialist by text");
    await dialog.getByLabel("Компания").fill("Example Company");
    await dialog.getByLabel("Описание вакансии").fill("Build reliable software with Python and test releases before deploying them.");
    await dialog.getByRole("button", { name: "Сохранить вакансию" }).click();
    await expect(member.getByRole("article", { name: "Platform Specialist by text" })).toBeVisible();
    await member.reload();
    await expect(member.getByRole("heading", { name: "Добавленные вручную" })).toBeVisible();
    await expect(member.getByRole("article", { name: "Platform Specialist by text" })).toBeVisible();
    await expect(member.getByRole("link", { name: "Скачать PDF" })).toHaveCount(2);
  } finally {
    await context.close();
  }
});

test("CSV preview allows partial confirmation and a second import reports its duplicate", async ({ page, browser }) => {
  await signIn(page);
  const invitation = await invite(page, "feedback-import");
  const context = await browser.newContext();
  try {
    const member = await context.newPage();
    await accept(member, invitation.token);
    await openWorkspacePage(member, "Настройки поиска");
    await openSources(member);
    await member.getByText("Импортировать компании и источники", { exact: true }).click();
    await member.getByLabel("Файл CSV").setInputFiles({
      name: "sources.csv",
      mimeType: "text/csv",
      buffer: Buffer.from("Компания,Ссылка,Теги\nBoard,https://jobs.eu.lever.co/example,design\nChannel,https://t.me/public_jobs,remote\nDup,@public_jobs,\nUnknown,,\n"),
    });
    const preview = () => member.getByRole("button", { name: "Предпросмотр импорта" }).click();
    await preview();
    const rows = member.getByRole("list", { name: "Строки импорта" });
    await expect(rows.getByRole("listitem").first()).toBeInViewport();
    await expect(rows.getByRole("checkbox", { name: /Укажите карьерную страницу/ })).toBeDisabled();
    await expect(rows.getByRole("checkbox", { name: /Dup/ })).toBeDisabled();
    await rows.getByRole("checkbox", { name: /Board/ }).uncheck();
    await member.getByRole("button", { name: "Добавить выбранные" }).click();
    await expect(member.getByRole("heading", { name: "Telegram · @public_jobs" })).toBeVisible();
    await expect(member.getByRole("heading", { name: "Board", exact: true })).toHaveCount(0);
    await preview();
    await expect(rows.getByRole("checkbox", { name: /Channel/ })).toBeDisabled();
    await expect(rows.getByRole("checkbox", { name: /Board/ })).toBeChecked();
  } finally {
    await context.close();
  }
});

test("geography and required hours filter the actual search with keyboard selection", async ({ page, browser }) => {
  await signIn(page);
  const invitation = await invite(page, "feedback-geography");
  const context = await browser.newContext();
  try {
    const member = await context.newPage();
    await accept(member, invitation.token);
    await configureSearch(member, "stage-feedback-geography");
    await openWorkspacePage(member, "Настройки поиска");
    const input = member.getByRole("combobox", { name: "Откуда могу работать удалённо" });
    await input.fill("Tbilsi");
    await expect(member.getByText("Возможно, вы имели в виду", { exact: true })).toBeVisible();
    await input.press("ArrowDown");
    await input.press("Enter");
    await expect(member.getByRole("button", { name: "Убрать Тбилиси, Грузия" })).toBeVisible();
    const preference = member.getByRole("combobox", { name: "Предпочтения по локации вакансии" });
    await preference.fill("ме");
    await expect(member.getByRole("option", { name: /MENA · Ближний Восток/ })).toBeVisible();
    await preference.fill("");
    await member.getByText("Часы доступности", { exact: true }).click();
    await member.getByRole("checkbox", { name: "Учитывать часы доступности" }).check();
    await member.getByLabel("Часовой пояс", { exact: true }).fill("Asia/Tbilisi");
    await member.getByLabel("Доступен с", { exact: true }).fill("09:00");
    await member.getByLabel("Доступен до", { exact: true }).fill("17:00");
    await member.getByRole("button", { name: "Сохранить", exact: true }).click();
    const saveBar = member.locator(".criteria-save-bar");
    const saved = saveBar.getByRole("status").filter({ hasText: /^Сохранено ·/ });
    await expect(saved).toBeVisible();
    await saveBar.getByRole("button", { name: "Закрыть уведомление" }).click();
    await expect(saved).toHaveCount(0);
    await member.getByRole("button", { name: /Вакансии/ }).first().click();
    await launchSearch(member);
    const cards = member.getByRole("article");
    await expect(cards).toHaveCount(4);
    await expect(member.getByRole("article", { name: "Backend Engineer · Europe", exact: true })).toContainText("Проверьте географию");
    await expect(member.getByRole("article", { name: "Backend Engineer · Incomplete hours", exact: true })).toContainText("Проверьте рабочие часы");
    await expect(member.getByRole("article", { name: "Backend Engineer · US team", exact: true })).toBeVisible();
    await expect(member.getByRole("article", { name: "Backend Engineer · Serbia or Georgia", exact: true })).toBeVisible();
  } finally {
    await context.close();
  }
});

test("a search checks every mandatory work window in the same sentence", async ({ page, browser }) => {
  await signIn(page);
  const invitation = await invite(page, "feedback-work-hours");
  const context = await browser.newContext();
  try {
    const member = await context.newPage();
    await accept(member, invitation.token);
    await configureSearch(member, "stage-feedback-hours");
    await openWorkspacePage(member, "Настройки поиска");
    await member.getByText("Часы доступности", { exact: true }).click();
    await member.getByRole("checkbox", { name: "Учитывать часы доступности" }).check();
    await member.getByLabel("Часовой пояс", { exact: true }).fill("UTC");
    await member.getByLabel("Доступен с", { exact: true }).fill("09:00");
    await member.getByLabel("Доступен до", { exact: true }).fill("13:00");
    await member.getByRole("button", { name: "Сохранить", exact: true }).click();
    await expect(member.getByRole("status").filter({ hasText: /^Сохранено ·/ })).toBeVisible();
    await member.getByRole("button", { name: /Вакансии/ }).first().click();
    await launchSearch(member);
    await expect(member.getByRole("article")).toHaveCount(2);
    await expect(member.getByRole("article", { name: /Two incompatible windows/ })).toHaveCount(0);
    await expect(member.getByRole("article", { name: /Both windows fit/ })).toBeVisible();
    await expect(member.getByRole("article", { name: /Alternative window fits/ })).toBeVisible();
  } finally {
    await context.close();
  }
});

test("remote country restrictions apply to selected work locations and vacancy preferences", async ({ page, browser }) => {
  await signIn(page);
  const invitation = await invite(page, "remote-countries");
  const member = await browser.newPage({ viewport: { width: 390, height: 844 } });
  try {
    await accept(member, invitation.token);
    await openWorkspacePage(member, "Настройки поиска");
    await member.getByLabel("Названия ролей и синонимы").fill("localization engineer");
    const save = member.getByRole("button", { name: "Сохранить", exact: true });
    await save.click();
    await expect(member.getByText(/^Сохранено ·/)).toBeVisible();
    await openSources(member);
    await member.getByRole("button", { name: "Включить Remotive", exact: true }).click();
    await expect(member.getByRole("button", { name: "Выключить Remotive", exact: true })).toBeVisible();
    await openWorkspacePage(member, "Вакансии");
    await launchSearch(member);
    const cards = member.getByRole("article", { name: "Localization Engineer", exact: true });
    await expect(cards).toHaveCount(7);

    const countries = ["Сербия", "Казахстан", "Кипр"];
    const remote = "Откуда могу работать удалённо";
    const preferred = "Предпочтения по локации вакансии";
    for (const field of [remote, preferred]) {
      await openWorkspacePage(member, "Настройки поиска");
      if (field === preferred) {
        for (const country of countries) await member.getByRole("button", { name: `Убрать ${country}` }).click();
      }
      for (const country of countries) await choosePlace(member, field, country, country);
      await save.click();
      await expect(member.getByText(/^Сохранено ·/)).toBeVisible();
      await member.reload();
      await openWorkspacePage(member, "Настройки поиска");
      await expect(member.getByRole("checkbox", { name: "Удалённо", exact: true })).toBeChecked();
      for (const name of ["В офисе", "Гибрид"]) {
        await expect(member.getByRole("checkbox", { name, exact: true })).not.toBeChecked();
      }
      const selected = member.getByRole("list", { name: `Выбрано · ${field}` });
      const unused = member.getByRole("list", { name: `Выбрано · ${field === remote ? preferred : remote}` });
      await expect(unused.getByRole("button")).toHaveCount(0);
      for (const country of countries) {
        await expect(selected.getByRole("button", { name: `Убрать ${country}` })).toBeVisible();
      }
      await openWorkspacePage(member, "Вакансии");
      await launchSearch(member);
      await expect(cards).toHaveCount(4);
      for (const country of ["Serbia", "Kazakhstan", "Cyprus", "Worldwide"]) {
        await expect(cards.getByText(country, { exact: true })).toBeVisible();
      }
      await expect(cards.getByText(/^(Ukraine|Poland|Bulgaria)$/)).toHaveCount(0);
    }
  } finally {
    await member.close();
  }
});

test("office in Tbilisi and remote work in the EU use independent locations", async ({ page, browser }) => {
  await signIn(page);
  const invitation = await invite(page, "workplace-by-location");
  const context = await browser.newContext({ viewport: { width: 390, height: 844 } });
  try {
    const member = await context.newPage();
    await accept(member, invitation.token);
    await configureSearch(member, "stage-workplace-places");
    await openWorkspacePage(member, "Настройки поиска");
    await choosePlace(member, "Откуда могу работать удалённо", "ес", /^Европейский союз/);
    await choosePlace(member, "Где готов работать в офисе", "тбил", "Тбилиси, Грузия");
    const officeLocation = await member.getByRole("combobox", { name: "Где готов работать в офисе" }).boundingBox();
    const selectedOffice = await member.getByRole("button", { name: "Убрать Тбилиси, Грузия" }).boundingBox();
    expect(officeLocation!.y - selectedOffice!.y - selectedOffice!.height).toBeGreaterThanOrEqual(8);
    await expect(member.getByRole("checkbox", { name: "В офисе", exact: true })).toBeChecked();
    const save = member.getByRole("button", { name: "Сохранить", exact: true });
    await save.click();
    await expect(member.getByText(/^Сохранено ·/)).toBeVisible();
    await member.reload();
    await openWorkspacePage(member, "Настройки поиска");
    await expect(member.getByRole("button", { name: /^Убрать Европейский союз/ })).toBeVisible();
    await expect(member.getByRole("button", { name: "Убрать Тбилиси, Грузия" })).toBeVisible();
    await member.getByRole("button", { name: "Вакансии", exact: true }).click();
    await launchSearch(member);
    const card = (name: string) => member.getByRole("article", { name: `Backend Engineer · ${name}`, exact: true });
    for (const name of ["EU remote", "Germany remote", "Tbilisi office"]) await expect(card(name)).toBeVisible();
    await expect(member.getByRole("article")).toHaveCount(3);
    await openWorkspacePage(member, "Настройки поиска");
    await member.getByRole("checkbox", { name: "В офисе", exact: true }).uncheck();
    await expect(member.getByRole("button", { name: "Убрать Тбилиси, Грузия" })).toHaveCount(0);
    await choosePlace(member, "Где готов ездить в офис при гибриде", "берлин", "Берлин, Германия");
    await expect(member.getByRole("checkbox", { name: "Гибрид", exact: true })).toBeChecked();
    await save.click();
    await expect(member.getByText(/^Сохранено ·/)).toBeVisible();
    await member.getByRole("button", { name: "Вакансии", exact: true }).click();
    await launchSearch(member);
    await expect(card("Berlin hybrid")).toBeVisible();
    await expect(card("Tbilisi office")).toHaveCount(0);
    await expect(card("Berlin office")).toHaveCount(0);
    await expect(member.getByRole("article")).toHaveCount(3);
  } finally {
    await context.close();
  }
});

test("automatic ATS checks enrich a fragment and hide a confirmed closure", async ({ page, browser }) => {
  await signIn(page);
  const invitation = await invite(page, "feedback-posting");
  const context = await browser.newContext();
  try {
    const member = await context.newPage();
    await accept(member, invitation.token);
    await openWorkspacePage(member, "Настройки поиска");
    await member.getByLabel("Названия ролей и синонимы").fill("platform specialist");
    await member.getByRole("button", { name: "Сохранить", exact: true }).click();
    await expect(member.getByText(/^Сохранено ·/)).toBeVisible();
    await openSources(member);
    await member.getByRole("button", { name: "Включить Remotive", exact: true }).click();
    await expect(member.getByRole("button", { name: "Выключить Remotive", exact: true })).toBeVisible();
    await member.getByRole("button", { name: /Вакансии/ }).first().click();
    await launchSearch(member);
    const open = member.getByRole("article", { name: "Platform Specialist · Open" });
    await expect(open.locator(".job-actions .button").first()).toBeVisible();
    await expectStableControls(open.locator(".job-actions .button"), async () => {
      await open.getByText("Подробнее о вакансии", { exact: true }).click();
      await expect(open.locator(".posting-check")).toBeVisible();
    }, "Проверка оригинала в карточке");
    await expect(open.getByRole("list", { name: "Кратко о вакансии" })).toContainText("fintech");
    await expect(open.getByText(/100 employees/).first()).toBeVisible();
    await expect(open.getByText(/Часовой пояс · UTC\+01:00/)).toBeVisible();
    await expect(open.getByText(/Требуются · английский и русский/)).toBeVisible();
    await expect(open.getByText("Вакансия открыта", { exact: true })).toBeVisible();
    const postingCheck = open.locator(".posting-check");
    const vacancyLink = open.getByRole("link", { name: "Перейти на страницу вакансии" });
    const viewport = member.viewportSize()!;
    for (const width of [viewport.width, 621, 320]) {
      await member.setViewportSize({ width, height: viewport.height });
      const highlights = open.getByRole("list", { name: "Кратко о вакансии" });
      const rows = await highlights.getByRole("listitem").evaluateAll((items) =>
        items.map((item) => {
          const { top, bottom, width } = item.getBoundingClientRect();
          const text = item.querySelector("p")!.getBoundingClientRect();
          return { top, bottom, width, textWidth: text.width };
        }));
      expect(rows.length).toBeGreaterThan(1);
      for (const [index, row] of rows.entries()) {
        if (index) expect(row.top).toBeGreaterThanOrEqual(rows[index - 1].bottom);
        expect(row.textWidth).toBeGreaterThan(row.width * 0.5);
      }
      await expectLayoutIntegrity(member);
      await expectReadableColors(member);
      const checkBounds = (await postingCheck.boundingBox())!;
      const actionBounds = (await vacancyLink.boundingBox())!;
      expect(checkBounds.y - (actionBounds.y + actionBounds.height)).toBeGreaterThanOrEqual(16);
    }
    await member.setViewportSize(viewport);
    const unknown = member.getByRole("article", { name: "Platform Specialist · Unknown" });
    await unknown.getByText("Подробнее о вакансии", { exact: true }).click();
    await expect(unknown.getByText("Не удалось подтвердить оригинал", { exact: true })).toBeVisible();
    await expect(unknown.getByText("Фрагмент описания", { exact: false })).toBeVisible();
    const closed = member.getByRole("article", { name: "Platform Specialist · Closed" });
    await expect(closed).toHaveCount(0);
    await expect(member.getByRole("article")).toHaveCount(2);
  } finally {
    await context.close();
  }
});

test("multipart accepts a 10 MiB CV, rejects one more byte and keeps the active template", async ({ page, browser }) => {
  await signIn(page);
  const invitation = await invite(page, "feedback-upload-limit");
  const context = await browser.newContext();
  try {
    const member = await context.newPage();
    await accept(member, invitation.token);
    const previous = await activatePersonalCV(member, "Prior Candidate", "I wrote automated tests and maintained a QA workflow.");
    const padded = pythonBytes(`
import io, sys, zipfile
from docx import Document
document = Document()
document.add_paragraph("Size Boundary Candidate")
document.add_paragraph("I write reliable integration tests for distributed applications.")
initial = io.BytesIO()
document.save(initial)
with zipfile.ZipFile(initial, "a", zipfile.ZIP_STORED) as archive:
    archive.writestr("padding-one.bin", bytes(5_000_000))
def append_padding(size):
    target = io.BytesIO(initial.getvalue())
    with zipfile.ZipFile(target, "a", zipfile.ZIP_STORED) as archive:
        archive.writestr("padding-two.bin", bytes(size))
    return target.getvalue()
wanted = 10 * 1024 * 1024
sys.stdout.buffer.write(append_padding(wanted - len(append_padding(0))))
`);
    expect(padded.length).toBe(10 * 1024 * 1024);
    const selection = member.getByLabel("Файл эталонного CV");
    const mimeType = "application/vnd.openxmlformats-officedocument.wordprocessingml.document";
    await selection.setInputFiles({ name: "boundary.docx", mimeType, buffer: Buffer.concat([padded, Buffer.from([0])]) });
    await expect(member.getByRole("alert")).toContainText("10 МБ");
    const proxy = await member.request.post(`${origin}/api/template-drafts`, {
      headers: await headers(member),
      multipart: { file: { name: "boundary.docx", mimeType, buffer: Buffer.concat([padded, Buffer.from([0])]) } },
    });
    expect(proxy.status()).toBe(413);
    expect((await (await member.request.get(`${origin}/api/profile`)).json()).active.id).toBe(previous.id);
    await selection.setInputFiles({ name: "boundary.docx", mimeType, buffer: padded });
    await expect(member.getByRole("heading", { name: "Факты из вашего CV" })).toBeVisible();
    expect((await (await member.request.get(`${origin}/api/profile`)).json()).active.id).toBe(previous.id);
  } finally {
    await context.close();
  }
});

test("validation stays next to fields and a corrected search profile can be saved", async ({ page, browser }) => {
  await signIn(page);
  const guest = await browser.newContext();
  try {
    const visitor = await guest.newPage();
    await chooseRussianGuestLocale(visitor);
    await visitor.goto(origin);
    await visitor.getByLabel("Логин", { exact: true }).fill("admin");
    const password = visitor.getByLabel("Пароль", { exact: true });
    await password.fill("incorrect-validation-fixture");
    await visitor.getByRole("button", { name: "Войти", exact: true }).click();
    await expect(password).toHaveAccessibleDescription("Неверный логин или пароль.");
    await expect(visitor.getByText("Сессия закончилась. Войдите снова.")).toHaveCount(0);
  } finally {
    await guest.close();
  }

  const invitation = await invite(page, "validation-e2e");
  const context = await browser.newContext();
  try {
    const member = await context.newPage();
    await accept(member, invitation.token);
    await openWorkspacePage(member, "Настройки поиска");
    const roles = member.getByLabel("Названия ролей и синонимы");
    const score = member.getByLabel("Порог слабого совпадения с CV");
    await roles.fill(",");
    await score.fill("");
    const save = member.getByRole("button", { name: "Сохранить", exact: true });
    await save.click();
    await expect(roles).toHaveAccessibleDescription(/Укажите хотя бы одну роль/);
    await expect(roles).toBeFocused();
    await expect(member.getByText("Укажите хотя бы одну роль.", { exact: true })).toBeInViewport();
    await expect(score).toHaveAccessibleDescription(/Введите целое число от 1 до 10/);
    await expect(score).toHaveValue("");
    await roles.fill("QA engineer");
    await score.fill("1");
    const advanced = member.getByText("Дополнительные настройки", { exact: true });
    await advanced.click();
    const queries = member.getByLabel("Запросы для сайтов вакансий");
    await queries.fill("x".repeat(121));
    await advanced.click();
    await save.click();
    await expect(queries).toBeFocused();
    await expect(queries).toBeInViewport({ ratio: 1 });
    await queries.clear();
    await member.getByLabel("Удалённо", { exact: true }).uncheck();
    await save.click();
    await expect(member.getByText("Выберите хотя бы один формат работы.", { exact: true })).toBeVisible();
    await member.getByLabel("Удалённо", { exact: true }).check();
    await member.getByText("Часы доступности", { exact: true }).click();
    await member.getByLabel("Учитывать часы доступности").check();
    const end = member.getByLabel("Доступен до");
    await end.fill(await member.getByLabel("Доступен с").inputValue());
    await save.click();
    await expect(end).toHaveAccessibleDescription(/Начало и конец доступности должны различаться/);
    await end.fill("18:00");
    await save.click();
    await expect(member.getByText(/^Сохранено · Версия 1/)).toBeVisible();
    await member.getByRole("button", { name: "Создать версию", exact: true }).click();
    const dialog = member.getByRole("dialog", { name: "Новая версия поиска" });
    const variant = dialog.getByLabel("Название версии");
    await variant.fill(" ");
    await dialog.getByRole("button", { name: "Создать", exact: true }).click();
    await expect(variant).toHaveAccessibleDescription("Введите имя варианта.");
    await variant.fill("Проверка валидации");
    await dialog.getByRole("button", { name: "Создать", exact: true }).click();
    await expect(member.getByText("Сохранено · Проверка валидации", { exact: true })).toBeVisible();
    const stored = (await (await member.request.get(`${origin}/api/search-profile`)).json()).profile;
    expect(stored.min_cv_score).toBe(1);
    expect(stored).not.toHaveProperty("min_score");

    await member.getByRole("button", { name: "Вакансии", exact: true }).click();
    await member.getByRole("button", { name: "Добавить вакансию" }).click();
    const vacancy = member.getByRole("dialog", { name: "Добавить вакансию" });
    const url = vacancy.getByLabel("Ссылка на вакансию");
    const requests: string[] = [];
    member.on("request", (request) => {
      if (request.url().endsWith("/api/manual-jobs/preview")) requests.push(request.url());
    });
    await url.fill("not-a-url");
    await vacancy.getByRole("button", { name: "Получить предпросмотр" }).click();
    await expect(url).toHaveAccessibleDescription("Укажите публичную ссылку HTTPS без данных входа.");
    expect(requests).toHaveLength(0);
    await vacancy.getByRole("button", { name: "Отмена" }).click();

    await openWorkspacePage(member, "Эталон CV");
    const upload = member.getByLabel("Файл эталонного CV");
    await upload.setInputFiles({ name: "broken.pdf", mimeType: "application/pdf", buffer: Buffer.from("Unreadable") });
    await expect(upload).toHaveAccessibleDescription("Не удалось прочитать файл. Загрузите исправный PDF или DOCX.");
    await openWorkspacePage(member, "Аккаунт и доступ");
    const name = member.getByLabel("Отображаемое имя");
    await name.fill(" ");
    await member.getByRole("button", { name: "Сохранить имя" }).click();
    await expect(name).toHaveAccessibleDescription("Введите имя.");
    await member.getByRole("button", { name: "Расписание и лимиты", exact: true }).click();
    const interval = member.getByLabel("Интервал поиска в минутах");
    await interval.fill("14");
    await member.getByRole("button", { name: "Сохранить расписание" }).click();
    await expect(interval).toHaveAccessibleDescription("Введите целое число от 15 до 1440.");
    await interval.fill("15");
    await member.getByRole("button", { name: "Сохранить расписание" }).click();
    await expect(member.getByText("Настройки исполнения сохранены.", { exact: true })).toBeVisible();
  } finally {
    await context.close();
  }
});


test("public company directories are read by each search and produce vacancy cards", async ({ page, browser }) => {
  await signIn(page);
  const invitation = await invite(page, "public-directory-search");
  const context = await browser.newContext();
  try {
    const member = await context.newPage();
    await accept(member, invitation.token);
    await openWorkspacePage(member, "Настройки поиска");
    await member.getByLabel("Названия ролей и синонимы").fill("qa engineer");
    await member.getByRole("button", { name: "Сохранить", exact: true }).click();
    await expect(member.getByText(/^Сохранено ·/)).toBeVisible();

    await openSources(member);
    const input = member.getByLabel("Добавить по ссылке");
    const resolve = member.getByRole("button", { name: "Определить источник" });
    await input.fill("https://airtable.com/appPrivate");
    await resolve.click();
    await expect(input).toHaveAccessibleDescription(/Укажите публичную ссылку на каталог/);
    for (const [title, link] of [
      ["Google Sheets", "https://docs.google.com/spreadsheets/u/0/d/SyntheticSheet123/htmlview?pli=1"],
      ["Airtable", "https://airtable.com/appABCDEFGHIJKLMN/shrABCDEFGHIJKLMN/tblABCDEFGHIJKLMN/viwABCDEFGHIJKLMN"],
      ["Buildin", "https://buildin.ai/careers/share/10000000-0000-0000-0000-000000000000"],
    ]) {
      await input.fill(link);
      await resolve.click();
      await member.getByRole("button", { name: "Подключить источник", exact: true }).click();
      const source = member.getByRole("listitem").filter({
        has: member.getByRole("heading", { name: title, exact: true }),
      });
      await source.getByRole("button", { name: `Проверить ${title}`, exact: true }).click();
      await expect(source.getByText(/Каталог доступен\. Карьерных ссылок: 1\./)).toBeVisible();
    }
    await member.getByRole("button", { name: /Вакансии/ }).first().click();
    const id = await launchSearch(member);
    const result = await (await member.request.get(`${origin}/api/search-runs/${id}`)).json();
    expect(result.sources.map((source: { kind: string; count: number }) => [source.kind, source.count]))
      .toEqual(Array(3).fill(["directory", 1]));
    for (const title of ["Sheets Employer", "Airtable Employer", "Buildin Employer"]) {
      await expect(member.getByRole("article", { name: `QA Engineer · ${title}` })).toBeVisible();
    }
  } finally {
    await context.close();
  }
});

async function showRoleReason(card: Locator, reason: string) {
  const details = card.locator("details.job-card-details");
  await expect(async () => {
    if (await details.getAttribute("open") === null) {
      await details.locator(":scope > summary").press("Enter", { timeout: 2500 });
    }
    await expect(details.getByText(reason, { exact: true })).toBeVisible({ timeout: 1500 });
  }).toPass({ timeout: 15000 });
}

test("design feed is optional and publishes verified employer postings", async ({ page, browser }) => {
  await signIn(page);
  const invitation = await invite(page, "design-feed-search");
  const context = await browser.newContext({ viewport: { width: 390, height: 844 } });
  try {
    const member = await context.newPage();
    await accept(member, invitation.token);
    await openWorkspacePage(member, "Настройки поиска");
    await member.getByLabel("Шаблон поиска", { exact: true }).selectOption("designer");
    await member.getByRole("button", { name: "Применить шаблон", exact: true }).click();
    await member.getByRole("checkbox", { name: "Англоязычные", exact: true }).check();
    await member.getByRole("checkbox", { name: "Русскоязычные", exact: true }).check();
    await member.getByRole("button", { name: "Сохранить", exact: true }).click();
    await expect(member.getByText(/^Сохранено ·/)).toBeVisible();

    await openSources(member);
    const source = member.getByRole("listitem").filter({
      has: member.getByRole("heading", { name: "Дизайн и UX · Stapply", exact: true }),
    });
    await expect(source.getByText("Ещё не подключён")).toBeVisible();
    await source.getByRole("button", { name: "Включить Дизайн и UX · Stapply", exact: true }).click();
    await source.getByRole("button", { name: "Проверить Дизайн и UX · Stapply", exact: true }).click();
    await expect(source.getByText(/Снимок ленты от .* Записей во всём снимке: 6/)).toBeVisible();
    await member.getByRole("button", { name: "Вакансии", exact: true }).click();
    const run = await launchSearch(member);
    const response = await member.request.get(`${origin}/api/search-runs/${run}`);
    const result = await response.json();
    expect(result.sources).toEqual([expect.objectContaining({
      kind: "design_feed", count: 3, snapshot_date: expect.stringMatching(/^\d{4}-\d{2}-\d{2}$/),
    })]);
    await expect(member.locator(".job-list")).toHaveAttribute("aria-busy", "false");
    await expect(member.getByRole("article", { name: "Senior Designer, Product", exact: true })).toBeVisible();
    const adjacent = member.getByRole("article", { name: "Digital Designer", exact: true });
    await showRoleReason(adjacent, "смежная роль: user journeys, prototypes");
    const ukrainianRole = member.getByRole("article", { name: "Experience Designer", exact: true });
    await expect(ukrainianRole).toHaveCount(0);
    await openWorkspacePage(member, "Настройки поиска");
    await member.getByRole("checkbox", { name: "Украиноязычные", exact: true }).check();
    await member.getByRole("button", { name: "Сохранить", exact: true }).click();
    await expect(member.getByText(/^Сохранено ·/)).toBeVisible();
    await member.getByRole("button", { name: "Вакансии", exact: true }).click();
    await launchSearch(member);
    await expect(member.locator(".job-list")).toHaveAttribute("aria-busy", "false");
    await expect(ukrainianRole).toBeVisible();
    await showRoleReason(ukrainianRole, "смежная роль: дизайн системы");
    await expect(ukrainianRole.getByText("Требуются · украинский · B2")).toBeVisible();
  } finally {
    await context.close();
  }
});

test("QA specialties expand into selectable search skills and persist after save", async ({ page, browser }) => {
  await signIn(page);
  const invitation = await invite(page, "qa-specialties-search");
  const context = await browser.newContext({ viewport: { width: 390, height: 844 } });
  try {
    const member = await context.newPage();
    await accept(member, invitation.token);
    const original = await activatePersonalCV(member, "QA Example",
      "Specialities: Manual QA, web testing, Android/iOS testing, API testing, test documentation, JavaScript, Cypress, Python, Playwright, Postman, project\tcoordination.");
    await openWorkspacePage(member, "Настройки поиска");
    const preview = member.locator("details.settings-presets");
    await preview.getByText("Заполнить из CV", { exact: true }).click();
    const direct = preview.getByRole("group", { name: "Навыки и инструменты", exact: true });
    await expect(direct.getByRole("checkbox", { name: "Manual testing", exact: true })).toBeChecked();
    await expect(direct.getByRole("checkbox", { name: "Android testing", exact: true })).toBeChecked();
    await expect(direct.getByRole("checkbox", { name: "iOS testing", exact: true })).toBeChecked();
    await preview.getByText(/^Дополнительные навыки по специальностям/).click();
    const smoke = preview.getByRole("checkbox", { name: "Smoke testing", exact: true });
    await expect(smoke).not.toBeChecked();
    await preview.getByRole("button", { name: "Выбрать все дополнительные навыки" }).click();
    await expect(smoke).toBeChecked();
    await smoke.uncheck();
    await preview.getByRole("button", { name: "Добавить в черновик" }).click();
    const skills = member.getByLabel("Навыки и инструменты");
    await expect(skills).toHaveValue(/regression testing, sanity testing, exploratory testing/);
    expect((await (await member.request.get(`${origin}/api/search-profile`)).json()).configured).toBe(false);
    const draft = await skills.inputValue();
    await member.getByRole("button", { name: "Сохранить", exact: true }).click();
    await expect(member.getByText(/^Сохранено ·/)).toBeVisible();
    const saved = (await (await member.request.get(`${origin}/api/search-profile`)).json()).profile.skill_keywords;
    expect(saved.length).toBeGreaterThan(80);
    expect(saved).toEqual(expect.arrayContaining(["decision tables", "devtools", "swagger", "test plans", "project coordination", "release coordination"]));
    expect(saved).not.toContain("smoke testing");
    const profile = await (await member.request.get(`${origin}/api/profile`)).json();
    expect(profile.active.facts).toEqual(original.facts);
    await member.reload();
    if (!await skills.isVisible()) await openWorkspacePage(member, "Настройки поиска");
    await expect(skills).toHaveValue(draft);
  } finally {
    await context.close();
  }
});

test("overflowing vacancy names show the full text on hover, keyboard focus and tap", async ({ page, browser }) => {
  await signIn(page);
  const invitation = await invite(page, "overflowing-vacancy-names");
  const title = "Senior Staff Software Engineer for Global Reliability, Distributed Payments, Developer Productivity, Compliance Automation and Mobile Platform Architecture Research and Development";
  const company = "International Infrastructure, Reliability, Observability, Customer Experience and Platform Engineering Research and Development Corporation for Central and Eastern European Distributed Systems Technologies";
  const shortTitle = "QA Engineer";
  const shortCompany = "QA Studio";
  const context = await browser.newContext({ viewport: { width: 1440, height: 900 } });
  try {
    const member = await context.newPage();
    await accept(member, invitation.token);
    const requestHeaders = await headers(member);
    for (const listing of [
      { title, company, request_id: "long-vacancy-names" },
      { title: shortTitle, company: shortCompany, request_id: "short-vacancy-names" },
    ]) {
      const response = await member.request.post(`${origin}/api/manual-jobs`, {
        headers: requestHeaders,
        data: { ...listing, description: "Develop automated checks and help maintain a reliable release process." },
      });
      expect(response.status()).toBe(201);
    }
    await member.getByRole("button", { name: "Добавленные вручную", exact: true }).click();
    const card = member.getByRole("article", { name: title, exact: true });
    const titleLabel = card.getByRole("heading", { name: title, exact: true }).locator(".job-name-label");
    const companyLabel = card.locator(".company-line .job-name-label");
    const tooltip = card.locator(".job-name-tooltip");
    const reject = card.getByRole("button", { name: "Не подходит", exact: true });

    async function expectRejectAtTopRight(jobCard: Locator, touch = false) {
      const header = jobCard.locator(".job-topline");
      const action = jobCard.getByRole("button", { name: "Не подходит", exact: true });
      await expect(action).toHaveCount(1);
      await expect(header.getByRole("button", { name: "Не подходит", exact: true })).toBeVisible();
      const [headerBox, companyBox, actionBox] = await Promise.all([
        header.boundingBox(),
        header.locator(".company-line").boundingBox(),
        action.boundingBox(),
      ]);
      expect(Math.abs(actionBox!.y - headerBox!.y)).toBeLessThanOrEqual(1);
      expect(Math.abs(actionBox!.x + actionBox!.width - headerBox!.x - headerBox!.width)).toBeLessThanOrEqual(1);
      expect(actionBox!.x).toBeGreaterThanOrEqual(companyBox!.x + companyBox!.width - 1);
      if (touch) expect(actionBox!.height).toBeGreaterThanOrEqual(44);
    }

    await expectRejectAtTopRight(card);
    for (const label of [titleLabel, companyLabel]) {
      await expect(label).toHaveCSS("text-overflow", "ellipsis");
      await expect(label).toHaveCSS("white-space", "nowrap");
      await expect.poll(() => label.evaluate((element) => element.scrollWidth > element.clientWidth)).toBe(true);
    }
    await titleLabel.hover();
    await expect(tooltip).toBeVisible();
    await expect(tooltip).toHaveText(title);
    await member.mouse.move(0, 0);
    await expect(tooltip).toBeHidden();

    await companyLabel.focus();
    await expect(tooltip).toHaveText(company);
    await member.keyboard.press("Tab");
    await expect(reject).toBeFocused();
    await expect(tooltip).toBeHidden();
    await member.keyboard.press("Tab");
    await expect(titleLabel).toBeFocused();
    await expect(tooltip).toHaveText(title);
    await member.keyboard.press("Escape");
    await expect(tooltip).toBeHidden();
    await expect(titleLabel).toBeFocused();

    const shortCard = member.getByRole("article", { name: shortTitle, exact: true });
    const shortLabel = shortCard.getByRole("heading", { name: shortTitle, exact: true }).locator(".job-name-label");
    expect(await shortLabel.evaluate((element) => element.scrollWidth <= element.clientWidth && element.tabIndex === -1)).toBe(true);
    await shortLabel.hover();
    await expect(shortCard.locator(".job-name-tooltip")).toBeHidden();

    const mobile = await browser.newContext({
      viewport: { width: 390, height: 844 },
      hasTouch: true,
      isMobile: true,
      storageState: await context.storageState(),
    });
    try {
      const device = await mobile.newPage();
      await device.goto(member.url());
      const mobileCard = device.getByRole("article", { name: title, exact: true });
      const mobileTooltip = mobileCard.locator(".job-name-tooltip");
      for (const width of [320, 390]) {
        await device.setViewportSize({ width, height: 844 });
        await expectRejectAtTopRight(mobileCard, true);
      }
      await mobileCard.locator(".company-line .job-name-label").tap();
      await expect(mobileTooltip).toBeVisible();
      await expect(mobileTooltip).toHaveText(company);
      await device.getByRole("heading", { name: "Добавленные вручную", exact: true }).tap();
      await expect(mobileTooltip).toBeHidden();
    } finally {
      await mobile.close();
    }
  } finally {
    await context.close();
  }
});

test("a pasted vacancy shows score evidence after the CV is confirmed and supports a search draft", async ({ page, browser }) => {
  await signIn(page);
  const invitation = await invite(page, "cv-evidence-search");
  const context = await browser.newContext({ viewport: { width: 390, height: 844 } });
  try {
    const member = await context.newPage();
    await accept(member, invitation.token);
    await member.getByRole("button", { name: "Добавить вакансию", exact: true }).click();
    const dialog = member.getByRole("dialog", { name: "Добавить вакансию", exact: true });
    await dialog.getByLabel("Ссылка на вакансию", { exact: true }).fill("https://example.com/unavailable");
    await dialog.getByRole("button", { name: "Вставить текст вакансии", exact: true }).click();
    const locations = "Germany, France, Italy, Spain, Portugal, Serbia";
    await dialog.getByLabel("Текст вакансии").fill([
      "Название: Product Designer", "Компания: Evidence Studio", `Локация: ${locations}`,
      "Requirements:", "Figma", "4 years of experience", "English B2", "Nice to have:", "SQL",
    ].join("\n"));
    await dialog.getByRole("button", { name: "Извлечь данные из текста", exact: true }).click();
    await expect(dialog.getByLabel("Компания", { exact: true })).toHaveValue("Evidence Studio");
    await dialog.getByRole("button", { name: "Сохранить вакансию", exact: true }).click();
    const card = member.getByRole("article", { name: "Product Designer", exact: true });
    const countries = card.locator(".job-location-disclosure > summary");
    const fullLocation = card.getByText(locations, { exact: true });
    await expect(countries.getByText("Все страны (6)", { exact: true })).toBeVisible();
    await expect(fullLocation).toBeHidden();
    await countries.press("Enter");
    await expect(fullLocation).toBeVisible();
    await countries.press("Space");
    await expect(fullLocation).toBeHidden();
    await expect(countries).toBeFocused();
    const actions = card.locator(".job-actions > button");
    await expect(actions).toHaveCount(2);
    const [cvAction, coverAction] = await Promise.all([actions.nth(0).boundingBox(), actions.nth(1).boundingBox()]);
    expect(Math.abs(cvAction!.y - coverAction!.y)).toBeLessThanOrEqual(1);
    expect(Math.abs(cvAction!.height - coverAction!.height)).toBeLessThanOrEqual(1);
    const showScore = card.getByRole("button", { name: "Показать оценку по блокам" });
    const hideScore = card.getByRole("button", { name: "Скрыть оценку по блокам" });
    const scorePanel = card.getByRole("region", { name: "Оценка совпадения" });
    await expect(showScore).toHaveAttribute("aria-expanded", "false");
    await expect(scorePanel).toBeHidden();
    await showScore.press("Enter");
    await expect(hideScore).toHaveAttribute("aria-expanded", "true");
    await expect(hideScore).toBeFocused();
    await expect(scorePanel).toBeVisible();
    await expect(scorePanel.getByText("Для оценки загрузите и подтвердите CV в профиле.")).toBeVisible();
    await expect(scorePanel.getByRole("cell", { name: /^Figma\s+Сведений недостаточно$/ })).toBeVisible();
    const withoutCv = await member.request.get("/api/jobs?tab=manual");
    expect(withoutCv.ok()).toBe(true);
    expect((await withoutCv.json()).items[0].match_assessment).toMatchObject({ score: null });
    await expect(scorePanel.getByLabel(/^\d+ из 10/)).toHaveCount(0);
    await hideScore.press("Space");
    await expect(showScore).toBeFocused();
    await expect(scorePanel).toBeHidden();

    await activatePersonalCV(member, "Case Example", [
      "Product Designer",
      "Built design systems with Figma.",
      "5 years of experience.",
      "English: C1",
    ]);
    await openWorkspacePage(member, "Настройки поиска");
    await member.getByText("Заполнить из CV", { exact: true }).click();
    await expect(member.getByRole("checkbox", { name: "Figma", exact: true })).toBeChecked();
    await member.getByText(/^Дополнительные навыки по специальностям/).click();
    await expect(member.getByRole("group", { name: "Продуктовый и UX/UI-дизайн" })).toBeVisible();
    await member.getByRole("button", { name: "Добавить в черновик" }).click();
    await expect(member.getByLabel("Названия ролей и синонимы")).toHaveValue(/product designer/);
    await expect(member.getByLabel("Навыки и инструменты")).toHaveValue(/figma/);
    expect((await (await member.request.get(`${origin}/api/search-profile`)).json()).configured).toBe(false);
    await member.getByRole("button", { name: "Вакансии", exact: true }).click();
    await member.getByRole("button", { name: "Добавленные вручную", exact: true }).click();

    await expect(card.getByText("Очень хорошее совпадение", { exact: true })).toBeVisible();
    await showScore.click();
    await expect(scorePanel.getByText("(10 + 10 + 10 + 10) ÷ 4 → 10 из 10", { exact: true })).toBeVisible();
    const rows = scorePanel.locator(".job-fit-block");
    await expect(rows).toHaveCount(4);
    await expect(scorePanel.locator(".job-fit-values dt").filter({ hasText: /^В вашем CV$/ })).toHaveCount(3);
    await expect(scorePanel.locator(".job-fit-values dt").filter({ hasText: /^В вакансии$/ })).toHaveCount(3);
    await expect(scorePanel.getByRole("columnheader", { name: "В вашем CV" })).toHaveCount(1);
    await expect(scorePanel.getByRole("columnheader", { name: "В вакансии" })).toHaveCount(1);
    const evidence = [
      ["Роль", "Product Designer", "Product Designer"],
      ["Опыт работы", "5 years of experience.", "4 years of experience"],
      ["Навыки", "Built design systems with Figma.", "Figma"],
      ["Языки", "English: C1", "English B2"],
    ];
    for (const [label, cv, vacancy] of evidence) {
      const row = rows.filter({ has: member.getByRole("heading", { name: label, exact: true }) });
      const columns = row.locator(".job-fit-evidence");
      await expect(columns.nth(0)).toContainText(cv);
      await expect(columns.nth(1)).toContainText(vacancy);
      const badge = row.getByRole("img", { name: "10 из 10. Очень хорошее совпадение" });
      await expect(badge).toBeVisible();
      await expect(badge).toHaveAttribute("data-band", "excellent");
      await expect(badge).toHaveCSS("border-top-left-radius", "50%");
    }
    for (const width of [320, 390, 621, 801, 1440]) {
      await member.setViewportSize({ width, height: 900 });
      const role = rows.filter({ has: member.getByRole("heading", { name: "Роль", exact: true }) });
      const [cvBox, vacancyBox, scoreBox] = await Promise.all([
        role.locator(".job-fit-evidence").nth(0).boundingBox(),
        role.locator(".job-fit-evidence").nth(1).boundingBox(),
        role.locator(".job-fit-score").boundingBox(),
      ]);
      expect(scoreBox!.width).toBe(scoreBox!.height);
      const heading = (await role.getByRole("heading").boundingBox())!;
      expect(scoreBox!.x + scoreBox!.width + 8).toBeLessThanOrEqual(heading.x);
      expect(heading.y).toBeLessThan(scoreBox!.y + scoreBox!.height);
      expect(scoreBox!.y + scoreBox!.height + 12).toBeLessThanOrEqual(cvBox!.y);
      const accent = await card.locator(".job-actions .primary").evaluate((button) => getComputedStyle(button).backgroundColor);
      await expect(role.locator(".job-fit-score circle[stroke-dasharray]")).toHaveCSS("stroke", accent);
      const status = (await card.locator(".job-fit-status").boundingBox())!;
      const toggle = (await hideScore.boundingBox())!;
      expect(status.width, `Текст оценки при ширине окна ${width} px`).toBeGreaterThanOrEqual(150);
      if (width === 320) {
        const workspace = member.locator(".workspace");
        await workspace.evaluate((el) => el.style.setProperty("max-width", "calc(100vw - 17px)"));
        expect((await workspace.boundingBox())!.width).toBeLessThanOrEqual(width - 17);
        const narrowStatus = (await card.locator(".job-fit-status").boundingBox())!;
        expect(narrowStatus.width, "Текст оценки с местом для полосы прокрутки").toBeGreaterThanOrEqual(150);
        await workspace.evaluate((el) => el.style.removeProperty("max-width"));
      }
      if (width <= 801) {
        expect(status.y + status.height + 8).toBeLessThanOrEqual(toggle.y);
        expect(cvBox!.x).toBe(vacancyBox!.x);
        expect(cvBox!.width).toBe(vacancyBox!.width);
        expect(cvBox!.y + cvBox!.height).toBeLessThan(vacancyBox!.y);
        expect(scoreBox!.y + scoreBox!.height).toBeLessThanOrEqual(cvBox!.y);
      } else {
        expect(status.x + status.width + 8).toBeLessThanOrEqual(toggle.x);
        expect(cvBox!.x + cvBox!.width).toBeLessThanOrEqual(vacancyBox!.x);
        expect(cvBox!.y).toBe(vacancyBox!.y);
        expect(cvBox!.width).toBeCloseTo(vacancyBox!.width, 0);
      }
      await expectLayoutIntegrity(member);
      await expectReadableColors(member);
    }
    await member.setViewportSize({ width: 390, height: 844 });
    await scorePanel.getByText("Сравнить отдельные требования", { exact: true }).click();
    await expect(scorePanel.getByText("Совпадает", { exact: true })).toBeVisible();
    await expect(scorePanel.getByText("Нет подтверждения", { exact: true })).toBeVisible();
    await card.getByRole("button", { name: "Сделать CV", exact: true }).click();
    const useSaved = card.getByRole("button", { name: "Создать по сохранённому описанию", exact: true });
    await expect(useSaved).toBeVisible();
    await expect(member.locator(".attention-tasks > summary")).toBeVisible();
    await inspectDisclosures(member, member.locator(".workspace-status"), member.locator(".page-heading button, .job-actions .button"));
    const download = card.getByRole("link", { name: "Скачать PDF", exact: true });
    await expect(download).toHaveCount(0);
    await useSaved.click();
    await expect(download).toBeVisible();
    const document = card.locator(".task-ready");
    await expect(document.getByText(/^Эталон:/)).toBeVisible();
    await expect(document.getByText("Сохранённое описание", { exact: true })).toBeVisible();
    const taskActions = card.locator(".task-needs_input button");
    const actionBoxes = await taskActions.evaluateAll((buttons) => buttons.map((button) => {
      const { x, y, height } = button.getBoundingClientRect();
      return { x, y, height };
    }));
    expect(actionBoxes).toHaveLength(3);
    expect(actionBoxes.every((box) => box.x === actionBoxes[0].x && box.height >= 44)).toBe(true);
    expect(actionBoxes[0].y + actionBoxes[0].height + 12).toBeLessThanOrEqual(actionBoxes[1].y);
    await hideScore.click();
    for (const width of [320, 390, 1440]) {
      await member.setViewportSize({ width, height: 900 });
      const [summary, documents, ready, waiting, details] = await Promise.all([
        card.locator(".job-fit-summary").boundingBox(),
        card.getByRole("region", { name: "Документы" }).boundingBox(),
        document.boundingBox(),
        card.locator(".task-needs_input").boundingBox(),
        card.locator(".job-card-details").boundingBox(),
      ]);
      expect(documents!.y - summary!.y - summary!.height).toBeGreaterThanOrEqual(20);
      expect(details!.y - documents!.y - documents!.height).toBeGreaterThanOrEqual(16);
      if (width <= 390) {
        expect(ready!.x).toBe(waiting!.x);
        expect(Math.abs(ready!.y - waiting!.y)).toBeGreaterThanOrEqual(Math.min(ready!.height, waiting!.height) + 12);
      } else {
        expect(ready!.y).toBe(waiting!.y);
        expect(Math.abs(ready!.x - waiting!.x)).toBeGreaterThanOrEqual(ready!.width + 12);
      }
      await expectLayoutIntegrity(member);
      await expectReadableColors(member);
    }
    const preview = document.getByRole("button", { name: "Содержание и подтверждённые факты" });
    const panel = document.getByRole("region", { name: "Проверенное содержание документа" });
    const controls = card.locator(".document-tasks button, .download-link");
    await expectStableControls(controls, async () => {
      await preview.click();
      await expect(panel.locator("details").first()).toBeVisible();
      expect((await panel.boundingBox())!.height).toBeGreaterThan(100);
    }, "Открытие содержания рядом с другим документом");
    await expectStableControls(controls, async () => {
      await preview.click();
      await expect(panel).toBeHidden();
    }, "Закрытие содержания рядом с другим документом");
  } finally {
    await context.close();
  }
});

test("a Himalayas vacancy resolves its Ashby original before CV generation", async ({ page, browser }) => {
  await signIn(page);
  const invitation = await invite(page, "himalayas-cv-original");
  const context = await browser.newContext({ acceptDownloads: true, viewport: { width: 390, height: 844 } });
  try {
    const member = await context.newPage();
    await accept(member, invitation.token);
    const title = "Automation Test Engineer for Quality Platforms";
    const template = await activatePersonalCV(member, "Posting Candidate", [
      "Automation Test Engineer",
      "Maintained browser automation with Playwright and tested APIs with Python.",
    ]);
    const requestHeaders = await headers(member);
    const profile = await member.request.put(`${origin}/api/search-profile`, {
      headers: requestHeaders,
      data: { expected_version: 0, profile: { role_keywords: [title.toLowerCase()], min_score: 0 } },
    });
    expect(profile.ok()).toBeTruthy();
    const source = await member.request.post(`${origin}/api/sources`, {
      headers: requestHeaders,
      data: { kind: "himalayas" },
    });
    expect(source.status()).toBe(201);
    await openWorkspacePage(member, "Вакансии");
    await launchSearch(member);
    const card = member.getByRole("article", { name: title, exact: true });
    await expect(card.getByRole("link", { name: "Перейти на страницу вакансии" })).toHaveAttribute(
      "href", "https://himalayas.app/companies/summitlabs/jobs/quality-platforms",
    );
    const creation = member.waitForResponse((response) =>
      response.request().method() === "POST" && /\/api\/jobs\/[^/]+\/documents$/.test(response.url())
    );
    await card.getByRole("button", { name: "Сделать CV", exact: true }).click();
    const created = await creation;
    expect(created.status()).toBe(202);
    const task = await created.json();
    const download = card.getByRole("link", { name: "Скачать PDF", exact: true });
    await expect(download).toBeVisible();
    const document = card.locator(".task-ready");
    await expect(document.getByText(/^Эталон:/)).toBeVisible();
    await expect(document.getByText("Описание из оригинала", { exact: true })).toBeVisible();
    await expect(card.getByRole("button", { name: "Создать по сохранённому описанию" })).toHaveCount(0);
    const fileReceived = member.waitForEvent("download");
    await download.click();
    const file = await fileReceived;
    expect(await file.failure()).toBeNull();
    expect(readFileSync(await file.path()).subarray(0, 5).toString()).toBe("%PDF-");
    const finished = await member.request.get(`${origin}/api/tasks/${task.id}`);
    expect(finished.ok()).toBeTruthy();
    expect(await finished.json()).toMatchObject({
      status: "ready",
      result: { verified: true },
      input_summary: {
        template_id: template.id,
        document_source: {
          kind: "original",
          url: "https://jobs.ashbyhq.com/summitlabs/70d27be8-bab2-4fab-815d-fc8b686f18ad",
        },
      },
    });
  } finally {
    await context.close();
  }
});

test("a score of ten exposes an unmet mandatory requirement and a title alone gives no total", async ({ page, browser }) => {
  await signIn(page);
  const invitation = await invite(page, "cv-required-evidence");
  const context = await browser.newContext({ viewport: { width: 390, height: 844 } });
  try {
    const member = await context.newPage();
    await accept(member, invitation.token);
    const cvLanguages = "Languages: English (Professional) - Spanish (Native) - German (Elementary)";
    await activatePersonalCV(member, "Synthetic Candidate", [
      "Product Designer", "Used Figma for design systems.", "5 years of experience.", "English B2",
      cvLanguages,
    ]);
    const listings = [
      ["Language Studio", "Requirements:\nFigma\n4 years of experience\nEnglish C1 required"],
      ["Details Studio", "Please use the application page to ask for details about this open position."],
    ];
    const requestHeaders = await headers(member);
    for (const [company, description] of listings) {
      const response = await member.request.post(`${origin}/api/manual-jobs`, {
        headers: requestHeaders,
        data: { title: "Product Designer", company, description, request_id: company },
      });
      expect(response.status()).toBe(201);
    }
    await member.getByRole("button", { name: "Вакансии", exact: true }).click();
    await member.getByRole("button", { name: "Добавленные вручную", exact: true }).click();
    const card = (company: string) => member.getByRole("article", { name: "Product Designer", exact: true })
      .filter({ hasText: company });
    const mismatch = card("Language Studio");
    await expect(mismatch.getByText("Есть невыполненные обязательные требования")).toBeVisible();
    await expect(mismatch.getByText("Очень хорошее совпадение", { exact: true })).toHaveCount(0);
    await expect(mismatch.getByRole("img", { name: "Среднее 10 из 10" })).toBeVisible();
    await mismatch.getByRole("button", { name: "Показать оценку по блокам" }).click();
    const languages = mismatch.getByRole("region", { name: "Языки", exact: true });
    await expect(languages.getByText("Обязательное требование не выполнено")).toBeVisible();
    await expect(languages.getByText("English C1 required")).toBeVisible();
    await expect(languages.getByText("English B2")).toBeVisible();
    const sparse = card("Details Studio");
    await expect(sparse.getByText("Оценена только роль")).toBeVisible();
    await sparse.getByRole("button", { name: "Показать оценку по блокам" }).click();
    await expect(sparse.getByRole("region", { name: "Роль", exact: true })
      .getByRole("img", { name: "10 из 10. Очень хорошее совпадение" })).toBeVisible();
    const sparseLanguages = sparse.getByRole("region", { name: "Языки", exact: true });
    await expect(sparseLanguages.getByText(cvLanguages, { exact: true })).toBeVisible();
    await expect(sparseLanguages.getByText("В описании не указано", { exact: true })).toBeVisible();
    await expect(sparseLanguages.getByRole("img", { name: "Недостаточно данных", exact: true })).toHaveText("—");
  } finally {
    await context.close();
  }
});

test("the same CV score orders new results and marks a weak match without hiding it", async ({ page, browser }) => {
  await signIn(page);
  const invitation = await invite(page, "cv-score-search");
  const context = await browser.newContext();
  try {
    const member = await context.newPage();
    await accept(member, invitation.token);
    const profile = await member.request.put(origin + "/api/search-profile", {
      headers: await headers(member),
      data: { expected_version: 0, profile: { role_keywords: ["backend engineer"], min_cv_score: 8 } },
    });
    expect(profile.ok()).toBeTruthy();
    const source = await member.request.post(origin + "/api/sources", {
      headers: await headers(member),
      data: { kind: "greenhouse", config: { token: "stage-cv-scale" } },
    });
    expect(source.status()).toBe(201);
    await openWorkspacePage(member, "Вакансии");
    await launchSearch(member);
    const list = member.locator(".job-list");
    await expect(list).toHaveAttribute("aria-busy", "false");
    const before = await (await member.request.get(origin + "/api/jobs")).json();
    const ids = (items: { url: string }[]) => items.map((item) => item.url.split("/").at(-1));
    expect(ids(before.items)).toEqual(["7103", "7102", "7101"]);
    expect(before.items.map((item: { match_assessment: { score: number | null } }) =>
      item.match_assessment.score)).toEqual([null, null, null]);
    await expect(list.getByText("Ниже вашего порога")).toHaveCount(0);

    await activatePersonalCV(member, "Synthetic Backend Candidate", ["Backend Engineer", "Skills: Python"]);
    await openWorkspacePage(member, "Вакансии");
    await launchSearch(member);
    await expect(list).toHaveAttribute("aria-busy", "false");
    const ranked = await (await member.request.get(origin + "/api/jobs")).json();
    expect(ids(ranked.items)).toEqual(["7101", "7102", "7103"]);
    expect(ranked.items.map((item: { cv_match_below_threshold: boolean }) =>
      item.cv_match_below_threshold)).toEqual([false, true, false]);
    for (const item of ranked.items) expect(item).not.toHaveProperty("score");
    await expect(list.getByText("Ниже вашего порога")).toHaveCount(1);
    const cards = list.getByRole("article", { name: "Backend Engineer", exact: true });
    await expect(cards).toHaveCount(3);
    await expect(cards.first().getByRole("img", { name: "10 из 10" })).toBeVisible();
    await expect(cards.nth(1).getByText("Ниже вашего порога")).toBeVisible();
    await expect(cards.last().getByText("Оценена только роль")).toBeVisible();

    const previous = await (await member.request.get(origin + "/api/jobs", {
      params: { snapshot_id: before.snapshot_id },
    })).json();
    expect(ids(previous.items)).toEqual(["7103", "7102", "7101"]);
  } finally {
    await context.close();
  }
});

test("the role score follows the saved SDET goal and credits hands-on automation under a QA lead title", async ({ page, browser }) => {
  await signIn(page);
  const invitation = await invite(page, "sdet-role-target");
  const context = await browser.newContext({ viewport: { width: 390, height: 844 } });
  try {
    const member = await context.newPage();
    await accept(member, invitation.token);
    await activatePersonalCV(member, "Synthetic Qualification", [
      "Lead QA Engineer",
      "Designed and developed a test automation framework with Python and Playwright.",
    ]);
    const requestHeaders = await headers(member);
    const profile = await member.request.put(`${origin}/api/search-profile`, {
      headers: requestHeaders,
      data: { expected_version: 0, profile: { role_keywords: ["SDET"] } },
    });
    expect(profile.ok()).toBeTruthy();
    const title = "QA Tech Lead / SDET (Fintech / Payments)";
    const job = await member.request.post(`${origin}/api/manual-jobs`, {
      headers: requestHeaders,
      data: {
        title,
        company: "Automation Studios",
        description: "Visit our official opening for details about this opportunity with the team.",
        request_id: "sdet-role-target",
      },
    });
    expect(job.status()).toBe(201);
    await member.getByRole("button", { name: "Вакансии", exact: true }).click();
    await member.getByRole("button", { name: "Добавленные вручную", exact: true }).click();
    const card = member.getByRole("article", { name: title, exact: true });
    await card.getByRole("button", { name: "Показать оценку по блокам" }).click();
    const role = card.getByRole("region", { name: "Роль", exact: true });
    await expect(role.getByText("Целевая роль: SDET", { exact: true })).toBeVisible();
    await expect(role.getByRole("img", { name: "8 из 10. Хорошее совпадение" })).toBeVisible();
    await expect(role.getByText("Lead QA Engineer", { exact: true })).toBeVisible();
    await expect(role.getByText(/developed a test automation framework/)).toBeVisible();
    await expect(role.getByText(title, { exact: true })).toBeVisible();
  } finally {
    await context.close();
  }
});

test("QA skills use experience, core skills and tool equivalents in the vacancy card", async ({ page, browser }) => {
  await signIn(page);
  const invitation = await invite(page, "qa-contextual-evidence");
  const context = await browser.newContext({ viewport: { width: 390, height: 844 } });
  try {
    const member = await context.newPage();
    await accept(member, invitation.token);
    const processWork = "Built the QA function from the ground up, including test strategy and processes.";
    const coreSkills = "Quality & Leadership: Test planning - Risk-based testing - Regression testing";
    const trackerWork = "Configured Linear and Asana workflows, integrated reporting and built dashboards.";
    const testManagement = "Managed test plans and regression suites in TestLodge.";
    const automationWork = "Designed test automation architecture with Playwright and integrated it into CI/CD.";
    await activatePersonalCV(member, "QA Context Example", [
      "Experience", "Example | Jan 2022 – Jan 2025", "Head of QA",
      processWork, trackerWork, testManagement, automationWork,
      "Example | Jan 2019 – Dec 2021", "Lead QA Engineer", "Performed manual and exploratory testing.",
      "Core Skills", coreSkills,
    ]);
    const title = "QA Lead";
    const process = "Уверенное знание QA-процессов, методологий, техник тест-дизайна и регрессионного тестирования.";
    const trackers = "Умение работать с баг-трекерами и таск-менеджерами на уровне продвинутого пользователя (настройка, интеграции, репортинг): Jira, QASE или аналоги.";
    const automation = "Опыт внедрения/развития QA automation.";
    const testTools = "QASE or equivalent test management tool";
    const unity = "Опыт работы с Unity.";
    const response = await member.request.post(`${origin}/api/manual-jobs`, {
      headers: await headers(member),
      data: {
        title,
        company: "Synthetic QA Studio",
        description: [
          "Требования:", `- ${process}`, `- ${trackers}`, "Будет плюсом:",
          `- ${automation}`, `- ${testTools}`, `- ${unity}`,
        ].join("\n"),
        request_id: "qa-contextual-evidence",
      },
    });
    expect(response.status()).toBe(201);
    await member.getByRole("button", { name: "Вакансии", exact: true }).click();
    await member.getByRole("button", { name: "Добавленные вручную", exact: true }).click();

    const card = member.getByRole("article", { name: title, exact: true });
    await card.getByRole("button", { name: "Показать оценку по блокам" }).press("Enter");
    const skills = card.getByRole("region", { name: "Навыки", exact: true });
    await expect(skills.getByText("Обязательные требования подтверждены", { exact: true })).toBeVisible();
    await expect(skills.getByRole("img", { name: "10 из 10. Очень хорошее совпадение" })).toBeVisible();
    const table = skills.getByRole("table", { name: "Сопоставление навыков" });
    for (const [requirement, facts] of [
      [process, [processWork, coreSkills]],
      [trackers, [trackerWork]],
      [automation, [automationWork]],
      [testTools, [testManagement]],
    ] as const) {
      const row = table.getByRole("row").filter({ hasText: requirement });
      await expect(row.getByText("Подтверждено", { exact: true })).toBeVisible();
      for (const fact of facts) await expect(row.getByText(fact, { exact: true })).toBeVisible();
    }
    const unityRow = table.getByRole("row").filter({ hasText: unity });
    await expect(unityRow.getByRole("cell", { name: /Желательно · Сведений недостаточно$/ })).toBeVisible();
    await expectLayoutIntegrity(member);
  } finally {
    await context.close();
  }
});

test("vacancy cards separate transferable QA experience, required platforms and optional skills", async ({ page, browser }) => {
  await signIn(page);
  const invitation = await invite(page, "qa-vacancy-specific-fit");
  const context = await browser.newContext({ viewport: { width: 390, height: 844 } });
  try {
    const member = await context.newPage();
    await accept(member, invitation.token);
    const dates = "Example Relay | Jan 2019 – Dec 2024";
    const mobileWork = "Performed Web and Mobile testing in browsers and on real devices.";
    const automationWork = "Built test automation with Python and Playwright for browser release checks.";
    const reportingWork = "Created reproducible bug reports with logs and screenshots.";
    await activatePersonalCV(member, "QA Transferable Skills Example", [
      "Experience", dates, "Senior QA Engineer", mobileWork, automationWork, reportingWork,
    ]);

    const corunitTitle = "QA Engineer";
    const wbChatTitle = "Senior QA Automation (Golang) в WB Chat";
    const requestHeaders = await headers(member);
    for (const listing of [
      {
        title: corunitTitle,
        company: "Corunit",
        description: [
          "What you’d actually do", "Verify forms and report defects before releases.",
          "What we need from you", "Attention to detail", "Browser and device testing across real conditions",
          "Write reproducible bug reports", "Helpful, not required",
          "Automated testing Accessibility auditing SEO technical checks",
        ].join("\n"),
        request_id: "corunit-fit-details",
      },
      {
        title: wbChatTitle,
        company: "RWB",
        description: [
          "В шапке вакансии указан стаж от 5 лет, а в требованиях — от 3 лет именно в QA Automation.",
          "Требуются:", "", "— Golang: написание автотестов с testify и go-resty", "",
          "— UI-автоматизация на Selenium и/или Playwright", "", "— Опыт работы с Web и Mobile iOS/Android",
        ].join("\n"),
        request_id: "wb-chat-fit-details",
      },
    ]) {
      const response = await member.request.post(`${origin}/api/manual-jobs`, { headers: requestHeaders, data: listing });
      expect(response.status()).toBe(201);
    }
    await member.getByRole("button", { name: "Вакансии", exact: true }).click();
    await member.getByRole("button", { name: "Добавленные вручную", exact: true }).click();
    const corunit = member.getByRole("article", { name: corunitTitle, exact: true });
    await corunit.getByRole("button", { name: "Показать оценку по блокам" }).press("Enter");
    await expect(corunit.getByRole("region", { name: "Роль", exact: true })
      .getByRole("img", { name: /^10 из 10\./ })).toBeVisible();
    const corunitExperience = corunit.getByRole("region", { name: "Опыт работы", exact: true });
    await expect(corunitExperience.getByText(dates)).toBeVisible();
    await expect(corunitExperience.getByRole("img", { name: "Недостаточно данных", exact: true })).toHaveText("—");
    const corunitSkills = corunit.getByRole("table", { name: "Сопоставление навыков" });
    await expect(corunitSkills.getByRole("row").filter({ hasText: "Browser and device testing" })
      .getByText(mobileWork, { exact: true })).toBeVisible();
    const optionalAutomation = corunitSkills.getByRole("row").filter({ hasText: "Automated testing" });
    await expect(optionalAutomation.getByText(automationWork, { exact: true })).toBeVisible();
    await expect(corunitSkills.getByRole("row").filter({ hasText: "SEO technical checks" })
      .getByRole("cell", { name: /Желательно · (?:Частично подтверждено|Сведений недостаточно)$/ })).toBeVisible();
    await expect(corunit.getByRole("region", { name: "Требования для ручной проверки" })
      .getByText("Attention to detail", { exact: true })).toBeVisible();

    const wbChat = member.getByRole("article", { name: wbChatTitle, exact: true });
    await wbChat.getByRole("button", { name: "Показать оценку по блокам" }).click();
    await expect(wbChat.getByRole("region", { name: "Роль", exact: true })
      .getByRole("img", { name: /^8 из 10\./ })).toBeVisible();
    const wbExperience = wbChat.getByRole("region", { name: "Опыт работы", exact: true });
    await expect(wbExperience.getByText(/5 лет/)).toBeVisible();
    await expect(wbExperience.getByText(/3 лет.*QA Automation/)).toBeVisible();
    await expect(wbExperience.getByText("Обязательное требование не подтверждено")).toBeVisible();
    const wbSkills = wbChat.getByRole("table", { name: "Сопоставление навыков" });
    const mobile = wbSkills.getByRole("row").filter({ hasText: "Web и Mobile iOS/Android" });
    await expect(mobile.getByText("Частично подтверждено", { exact: true })).toBeVisible();
    await expect(mobile.getByText(mobileWork, { exact: true })).toBeVisible();
    const go = wbSkills.getByRole("row").filter({ hasText: "Golang:" });
    await expect(go.getByText("Сведений недостаточно", { exact: true })).toBeVisible();
    const ui = wbSkills.getByRole("row").filter({ hasText: "Selenium" });
    await expect(ui.getByText("Подтверждено", { exact: true })).toBeVisible();
    await expect(ui.getByText(automationWork, { exact: true })).toBeVisible();
    await expectLayoutIntegrity(member);
  } finally {
    await context.close();
  }
});

test("vacancy assessment infers skills from work while keeping Java and JavaScript distinct", async ({ page, browser }) => {
  await signIn(page);
  const invitation = await invite(page, "qa-inferred-competencies");
  const context = await browser.newContext({ viewport: { width: 390, height: 844 } });
  try {
    const member = await context.newPage();
    await accept(member, invitation.token);
    const title = "Senior QA Engineer";
    const postmanWork = "Used Postman to send requests and check status codes and response bodies.";
    const manualWork = "Performed manual, functional and regression testing on checkout flows.";
    const exploratoryWork = "Performed exploratory and integration testing on account flows.";
    const javascriptWork = "Developed a fixture generator in JavaScript.";
    const fundamentals = "Знание теории тестирования и техник тест-дизайна.";
    await activatePersonalCV(member, "QA Competencies Example", [
      "Experience", "Fixture Labs | Jan 2022 – Dec 2025", title, manualWork, javascriptWork,
      "Sample Relay | Jan 2019 – Dec 2021", "QA Engineer", postmanWork, exploratoryWork,
      "Core Skills", "Skills: Postman - JavaScript",
    ]);
    const response = await member.request.post(`${origin}/api/manual-jobs`, {
      headers: await headers(member),
      data: {
        title,
        company: "Fixture Workshop",
        description: ["Требования:", "- API", "- HTTP", `- ${fundamentals}`, "- Java", "- JavaScript"].join("\n"),
        request_id: "qa-inferred-competencies",
      },
    });
    expect(response.status()).toBe(201);
    await member.getByRole("button", { name: "Вакансии", exact: true }).click();
    await member.getByRole("button", { name: "Добавленные вручную", exact: true }).click();
    const card = member.getByRole("article", { name: title, exact: true });
    await expect(card.getByText("Есть обязательные требования без подтверждения")).toBeVisible();
    await card.getByRole("button", { name: "Показать оценку по блокам" }).press("Enter");
    const table = card.getByRole("table", { name: "Сопоставление навыков" });
    for (const [requirement, facts] of [
      [/^API\s/, [postmanWork]],
      [/^HTTP\s/, [postmanWork]],
      [/^Знание теории тестирования/, [manualWork, exploratoryWork]],
    ] as const) {
      const row = table.getByRole("row").filter({ has: member.getByRole("cell", { name: requirement }) });
      await expect(row.getByText("Подтверждено", { exact: true })).toBeVisible();
      await expect(row.locator(".job-fit-skill-explanation")).toHaveText(/\S/);
      for (const fact of facts) await expect(row.getByText(fact, { exact: true })).toBeVisible();
    }
    const java = table.getByRole("row").filter({ has: member.getByRole("cell", { name: /^Java\s/ }) });
    await expect(java.getByText("Сведений недостаточно", { exact: true })).toBeVisible();
    await expect(java.getByText("Подтверждённых сведений нет", { exact: true })).toBeVisible();
    const javascript = table.getByRole("row").filter({ has: member.getByRole("cell", { name: /^JavaScript\s/ }) });
    await expect(javascript.getByText("Подтверждено", { exact: true })).toBeVisible();
    await expect(javascript.getByText(javascriptWork, { exact: true })).toBeVisible();
    await expectLayoutIntegrity(member);
  } finally {
    await context.close();
  }
});

test("product management and custom roles show scored CV evidence and missing required skills", async ({ page, browser }) => {
  await signIn(page);
  const invitation = await invite(page, "profession-neutral-fit");
  const context = await browser.newContext({ viewport: { width: 390, height: 844 } });
  try {
    const member = await context.newPage();
    await accept(member, invitation.token);
    await activatePersonalCV(member, "Synthetic Candidate", [
      "Project Manager",
      "Менеджер продукта",
      "Skills: Product discovery, Figma",
      "Community Archive Coordinator",
      "Skills: IndexPilot",
    ]);
    const productTitle = "Project Manager / Product Manager (B2B SaaS)";
    const listings = [
      {
        title: productTitle,
        company: "Product Studio",
        description: "Requirements:\nSkills: Product discovery, Figma",
        request_id: "product-manager-fit",
      },
      {
        title: "Community Archive Coordinator",
        company: "Community Archive",
        description: "Requirements:\nSkills: IndexPilot, CurationCompass",
        request_id: "custom-role-fit",
      },
    ];
    const requestHeaders = await headers(member);
    const profile = await member.request.put(`${origin}/api/search-profile`, {
      headers: requestHeaders,
      data: { expected_version: 0, profile: { role_keywords: ["Менеджер продукта"] } },
    });
    expect(profile.ok()).toBe(true);
    for (const listing of listings) {
      const response = await member.request.post(`${origin}/api/manual-jobs`, {
        headers: requestHeaders,
        data: listing,
      });
      expect(response.status()).toBe(201);
    }
    await member.getByRole("button", { name: "Вакансии", exact: true }).click();
    await member.getByRole("button", { name: "Добавленные вручную", exact: true }).click();

    const product = member.getByRole("article", { name: productTitle, exact: true });
    await expect(product.getByRole("img", { name: "10 из 10", exact: true })).toBeVisible();
    await product.getByRole("button", { name: "Показать оценку по блокам" }).click();
    const productRole = product.getByRole("region", { name: "Роль", exact: true });
    await expect(productRole.getByText("Целевая роль: Product Manager", { exact: true })).toBeVisible();
    await expect(productRole.getByText("Менеджер продукта", { exact: true })).toBeVisible();
    await expect(productRole.getByText("Project Manager", { exact: true })).toHaveCount(0);
    await expect(productRole.getByText(productTitle, { exact: true })).toBeVisible();
    await expect(productRole.getByRole("img", { name: "10 из 10. Очень хорошее совпадение" })).toBeVisible();
    const productSkills = product.getByRole("region", { name: "Навыки", exact: true });
    await expect(productSkills.getByText("Обязательные требования подтверждены")).toBeVisible();
    await expect(productSkills.getByRole("img", { name: "10 из 10. Очень хорошее совпадение" })).toBeVisible();

    const archive = member.getByRole("article", { name: "Community Archive Coordinator", exact: true });
    await expect(archive.getByText("Есть обязательные требования без подтверждения")).toBeVisible();
    await expect(archive.getByRole("img", { name: "Среднее 8 из 10" })).toBeVisible();
    await archive.getByRole("button", { name: "Показать оценку по блокам" }).click();
    await expect(archive.getByText("(10 + 5) ÷ 2 → 8 из 10", { exact: true })).toBeVisible();
    const archiveRole = archive.getByRole("region", { name: "Роль", exact: true });
    await expect(archiveRole.getByRole("img", { name: "10 из 10. Очень хорошее совпадение" })).toBeVisible();
    const archiveSkills = archive.getByRole("region", { name: "Навыки", exact: true });
    await expect(archiveSkills.getByText("Обязательное требование не подтверждено")).toBeVisible();
    const columns = archiveSkills.locator(".job-fit-evidence");
    await expect(columns.nth(0)).toContainText("Skills: IndexPilot");
    await expect(columns.nth(0)).not.toContainText("CurationCompass");
    await expect(columns.nth(1)).toContainText("Skills: IndexPilot, CurationCompass");
    await expect(archiveSkills.getByRole("img", { name: "5 из 10. Среднее совпадение" })).toHaveAttribute("data-band", "average");
    for (const name of ["Опыт работы", "Языки"]) {
      const block = archive.getByRole("region", { name, exact: true });
      await expect(block.getByRole("img", { name: "Недостаточно данных", exact: true })).toHaveText("—");
    }
  } finally {
    await context.close();
  }
});

test("the interface language and translated job highlights follow the account", async ({ page, browser }) => {
  await signIn(page);
  const invitation = await invite(page, "english-interface");
  const context = await browser.newContext();
  const secondDevice = await browser.newContext();
  try {
    const member = await context.newPage();
    await member.goto(`${origin}/#invite=${encodeURIComponent(invitation.token)}`);
    await expect(member.getByRole("heading", { name: "Accept invitation" })).toBeVisible();
    expect(new URL(member.url()).hash).toBe("");
    await member.getByLabel("Password", { exact: true }).fill(password);
    const accepted = member.waitForResponse((response) =>
      response.request().method() === "POST" && response.url() === `${origin}/api/invitations/accept`,
    );
    await member.getByRole("button", { name: "Accept invitation", exact: true }).click();
    const session = await accepted;
    expect(session.ok()).toBeTruthy();
    expect(await session.json()).toMatchObject({ locale: "en" });
    await skipWorkspaceTour(member, "en");
    const english = member.getByRole("banner").getByRole("button", { name: "Interface language (EN)" });
    await expect(english).toHaveText("EN");
    await english.press("ArrowDown");
    const choices = member.getByRole("menu", { name: "Interface language" });
    await expect(choices.getByRole("menuitemradio")).toHaveText(["English", "Русский"]);
    await expect(choices.getByRole("menuitemradio", { name: "English", checked: true })).toBeFocused();
    await member.keyboard.press("ArrowDown");
    await expect(choices.getByRole("menuitemradio", { name: "Русский" })).toBeFocused();
    await member.keyboard.press("Escape");
    await expect(choices).toBeHidden();
    await expect(english).toBeFocused();
    await expect(member.locator("html")).toHaveAttribute("lang", "en");
    await expect(member).toHaveTitle("getCareer · Job search");
    await expect(page.getByRole("button", { name: "Язык интерфейса (RU)" })).toHaveText("RU");
    await member.getByRole("button", { name: "Add a job" }).click();
    const editor = member.getByRole("dialog", { name: "Add a job" });
    await editor.getByRole("button", { name: "Paste job description", exact: true }).click();
    await editor.getByRole("button", { name: "Enter details manually", exact: true }).click();
    await editor.getByRole("button", { name: "Save job" }).click();
    await expect(editor.getByLabel("Job title")).toHaveAccessibleDescription("Enter the job title.");
    await expect(editor.getByLabel("Job title")).toBeFocused();
    await editor.getByLabel("Job title").fill("Localization Engineer");
    await editor.getByLabel("Company", { exact: true }).fill("Synthetic Company");
    const original = "О компании: Создаём инструменты для тестирования сложных продуктов.";
    await editor.getByLabel("Job description").fill(original);
    await editor.getByRole("button", { name: "Save job" }).click();
    const card = member.getByRole("article", { name: "Localization Engineer" });
    await card.getByText("Job details", { exact: true }).click();
    await expect(card.getByRole("list", { name: "Job at a glance" })).toContainText("We build tools for testing complex products.");
    await card.getByText("Full description", { exact: false }).click();
    await expect(card.getByText(original, { exact: true })).toBeVisible();
    await member.reload();
    await expect(english).toHaveText("EN");
    const rightInset = () => english.evaluate((element) =>
      Math.round(element.closest("header")!.getBoundingClientRect().right - element.getBoundingClientRect().right),
    );
    for (const width of [1920, 1440, 320]) {
      await member.setViewportSize({ width, height: 844 });
      await expect.poll(rightInset).toBe(16);
      await expect(english).toBeInViewport({ ratio: 1 });
    }
    const brand = await member.getByRole("link", { name: "getCareer", exact: true }).boundingBox();
    const language = await english.boundingBox();
    expect(language!.x).toBeGreaterThan(brand!.x + brand!.width);
    await english.click();
    const menu = member.getByRole("menu", { name: "Interface language" });
    await expect(menu).toBeInViewport({ ratio: 1 });
    await expect(menu.getByRole("menuitemradio", { name: "English", checked: true })).toBeFocused();
    await member.getByLabel(/^Account menu ·/).click();
    await expect(menu).toBeHidden();
    const accountMenu = member.getByRole("navigation", { name: "Account menu" });
    await expect(accountMenu).toBeInViewport({ ratio: 1 });
    await member.keyboard.press("Escape");
    await expect(accountMenu).toBeHidden();

    const login = await secondDevice.request.post(`${origin}/api/login`, {
      headers: { origin },
      data: { login: "english-interface", password },
    });
    expect(login.status()).toBe(200);
    const restored = await secondDevice.newPage();
    await restored.goto(origin);
    await expect(restored.getByRole("navigation", { name: "Main navigation" })).toBeVisible();
    await restored.getByRole("button", { name: "Interface language (EN)" }).click();
    await restored.getByRole("menuitemradio", { name: "Русский" }).click();
    await expect(restored.locator("html")).toHaveAttribute("lang", "ru");
    const russian = restored.getByRole("button", { name: "Язык интерфейса (RU)" });
    await russian.click();
    await expect(restored.getByRole("menuitemradio")).toHaveText(["English", "Русский"]);
    await expect(restored.getByRole("menuitemradio", { name: "Русский", checked: true })).toBeFocused();
    await restored.keyboard.press("Escape");
    await member.reload();
    await expect(member.getByRole("button", { name: "Язык интерфейса (RU)" })).toHaveText("RU");
    await card.getByText("Подробнее о вакансии", { exact: true }).click();
    await expect(card.getByRole("list", { name: "Кратко о вакансии" })).toContainText("Создаём инструменты для тестирования сложных продуктов.");
    await card.getByText("Полное описание", { exact: false }).click();
    await expect(card.getByText(original, { exact: true })).toBeVisible();
  } finally {
    await Promise.all([context.close(), secondDevice.close()]);
  }
});

test("location suggestions and saved selections follow the interface language", async ({ page, browser }) => {
  await signIn(page);
  const invitation = await invite(page, "localized-places");
  const context = await browser.newContext();
  try {
    const member = await context.newPage();
    await accept(member, invitation.token);
    await openWorkspacePage(member, "Настройки поиска");
    await member.getByLabel("Названия ролей и синонимы").fill("backend engineer");
    await choosePlace(member, "Предпочтения по локации вакансии", "Serbia", /^Сербия$/);
    await choosePlace(member, "Откуда могу работать удалённо", "Tbilisi", /^Тбилиси, Грузия$/);
    await expect(member.getByRole("button", { name: "Убрать Тбилиси, Грузия", exact: true })).toBeVisible();
    await member.getByRole("button", { name: "Сохранить", exact: true }).click();
    await expect(member.getByRole("status").filter({ hasText: /^Сохранено ·/ })).toBeVisible();

    await member.getByRole("button", { name: "Язык интерфейса (RU)" }).click();
    await member.getByRole("menuitemradio", { name: "English" }).click();
    await expect(member.locator("html")).toHaveAttribute("lang", "en");
    const selectedPlace = member.getByRole("button", { name: "Remove Tbilisi, Georgia", exact: true });
    const preferredPlace = member.getByRole("button", { name: "Remove Serbia", exact: true });
    await expect(selectedPlace).toBeVisible();
    await expect(preferredPlace).toBeVisible();
    const excluded = member.getByRole("combobox", { name: "Excluded job locations", exact: true });
    await excluded.fill("берлин");
    await expect(member.getByRole("option", { name: "Berlin, Germany", exact: true })).toBeVisible();
    await expect(member.getByRole("option", { name: "Berlin (New Hampshire), United States", exact: true })).toBeVisible();
    await excluded.clear();

    await member.reload();
    await member.getByLabel(/^Account menu ·/).click();
    await member.getByRole("navigation", { name: "Account menu" })
      .getByRole("button", { name: "Search settings", exact: true }).click();
    await expect(selectedPlace).toBeVisible();
    await expect(preferredPlace).toBeVisible();
    const saved = await member.request.get(`${origin}/api/search-profile`);
    expect(await saved.json()).toMatchObject({
      profile: { preferred_place_ids: ["country:RS"], remote_place_ids: ["city:ge-tbilisi"] },
    });
  } finally {
    await context.close();
  }
});

test("English is the guest default and sign-in validation stays attached to the password field", async ({ page, browser }) => {
  await signIn(page);
  const context = await browser.newContext();
  try {
    const guest = await context.newPage();
    await guest.goto(origin);
    await guest.setViewportSize({ width: 320, height: 844 });
    await expect(guest.getByRole("heading", { name: "Sign in to getCareer" })).toBeVisible();
    await expect(guest.locator("html")).toHaveAttribute("lang", "en");
    await expect(guest).toHaveTitle("getCareer · Job search");
    const language = guest.getByRole("button", { name: "Interface language (EN)" });
    await expect.poll(() => language.evaluate((element) =>
      Math.round(document.documentElement.clientWidth - element.getBoundingClientRect().right),
    )).toBe(16);
    await language.click();
    const menu = guest.getByRole("menu", { name: "Interface language" });
    await expect(menu).toBeInViewport({ ratio: 1 });
    await expect(menu.getByRole("menuitemradio")).toHaveText(["English", "Русский"]);
    await menu.getByRole("menuitemradio", { name: "Русский" }).click();
    await guest.reload();
    await expect(guest.locator("html")).toHaveAttribute("lang", "ru");
    await guest.getByRole("button", { name: "Язык интерфейса (RU)" }).click();
    await guest.getByRole("menuitemradio", { name: "English" }).click();
    await guest.reload();
    await guest.getByLabel("Username", { exact: true }).fill("admin");
    await guest.getByLabel("Password", { exact: true }).fill("incorrect-e2e-password");
    await guest.getByRole("button", { name: "Sign in", exact: true }).click();
    await expect(guest.getByLabel("Password", { exact: true })).toHaveAccessibleDescription("Incorrect username or password.");
    await expect(guest.getByLabel("Password", { exact: true })).toBeFocused();
  } finally {
    await context.close();
  }
});
