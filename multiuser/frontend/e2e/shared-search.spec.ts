import { expect, test, type Page } from "@playwright/test";
import { chooseRussianGuestLocale, clickWithRussianAccountLocale, openWorkspacePage, skipWorkspaceTour } from "./workspace-navigation";

const origin = "http://127.0.0.1:8016";
const password = "shared-sources-synthetic-password";

async function headers(page: Page) {
  const session = await (await page.request.get(`${origin}/api/session`)).json();
  return { origin, "x-csrf-token": session.csrf_token };
}

async function refreshSearch(member: Page, priorTitle?: string) {
  await openWorkspacePage(member, "Вакансии");
  const url = `${origin}/api/search-runs`;
  let releaseSearch = () => {};
  let priorCardHeight = 0;
  if (priorTitle) {
    const oldCard = member.getByRole("article", { name: priorTitle, exact: true });
    await expect(oldCard).toBeVisible();
    priorCardHeight = (await oldCard.boundingBox())!.height;
    await expect(oldCard.locator(".job-freshness")).toHaveCSS("margin-bottom", "12px");
    const allow = new Promise<void>((resolve) => { releaseSearch = resolve; });
    await member.route(url, async (route) => {
      await allow;
      await route.continue();
    });
  }
  const response = member.waitForResponse((r) =>
    r.url().endsWith("/api/search-runs") && r.request().method() === "POST");
  try {
    await member.getByRole("button", { name: "Обновить поиск", exact: true }).click();
    if (priorTitle) {
      await expect(member.getByRole("status").filter({ hasText: "Запускаем поиск вакансий" })).toBeVisible();
      await expect(member.locator(".job-skeleton")).toHaveCount(3);
      const skeleton = (await member.locator(".job-skeleton").first().boundingBox())!;
      expect(skeleton.height).toBeGreaterThan(priorCardHeight * 0.75);
      expect(skeleton.height).toBeLessThan(priorCardHeight * 1.25);
      await expect(member.getByRole("article")).toHaveCount(0);
    }
  } finally {
    releaseSearch();
  }
  const task = await (await response).json();
  if (priorTitle) await member.unroute(url);
  await expect.poll(async () => (
    await (await member.request.get(`${origin}/api/tasks/${task.id}`)).json()
  ).status).toBe("ready");
  await expect(member.locator(".job-list")).toHaveAttribute("aria-busy", "false");
}

async function editCriterion(member: Page, label: string, value: string) {
  await openWorkspacePage(member, "Настройки поиска");
  await member.getByLabel(label, { exact: true }).fill(value);
  await member.getByRole("button", { name: "Сохранить", exact: true }).click();
  await expect(member.getByText(/^Сохранено ·/)).toBeVisible();
}

test("shared QA sources are available to both accounts and adding criteria widens the job list", async ({ page, browser }) => {
  await chooseRussianGuestLocale(page);
  await page.goto(origin);
  const session = await (await page.request.get(`${origin}/api/session`)).json();
  if (session.setup_required) {
    await page.getByLabel("Код первоначальной настройки").fill("e2e-setup-token-for-tests");
  } else {
    await page.getByLabel("Логин", { exact: true }).fill("admin");
  }
  await page.getByLabel("Пароль", { exact: false }).fill("accounts-synthetic-password");
  await clickWithRussianAccountLocale(page, page.getByRole("button", {
    name: session.setup_required ? "Создать рабочее пространство" : "Войти", exact: true,
  }));
  if (session.setup_required) await skipWorkspaceTour(page);
  await expect(page.getByLabel(/^Меню аккаунта ·/)).toBeVisible();
  const invitation = await page.request.post(`${origin}/api/admin/invitations`, {
    headers: await headers(page),
    data: { login: "qa-shared-member", display_name: "QA shared member" },
  });
  expect(invitation.status()).toBe(201);
  const { token } = await invitation.json();
  const context = await browser.newContext();
  try {
    const member = await context.newPage();
    await chooseRussianGuestLocale(member);
    await member.goto(`${origin}/#invite=${encodeURIComponent(token)}`);
    await member.getByLabel("Пароль", { exact: true }).fill(password);
    await clickWithRussianAccountLocale(member, member.getByRole("button", {
      name: "Принять приглашение", exact: true,
    }));
    await skipWorkspaceTour(member);
    await expect(member.getByLabel(/^Меню аккаунта ·/)).toBeVisible();
    for (const owner of [page, member]) {
      const { items } = await (await owner.request.get(`${origin}/api/sources`)).json();
      expect(items).toEqual(expect.arrayContaining([
        expect.objectContaining({ enabled: true, kind: "remote_ok" }),
        expect.objectContaining({ enabled: true, kind: "design_feed" }),
        expect.objectContaining({ enabled: true, kind: "telegram", config: { handle: "forallqa" } }),
      ]));
    }
    const profile = await member.request.put(`${origin}/api/search-profile`, {
      headers: await headers(member),
      data: {
        expected_version: 0,
        profile: { role_keywords: ["manual qa"], remote_place_ids: ["city:rs-belgrade"], min_cv_score: 10 },
      },
    });
    expect(profile.status()).toBe(200);
    const old = member.getByRole("article", { name: "Test Analyst", exact: true });
    const bySkill = member.getByRole("article", { name: "Release Specialist", exact: true });
    const bySkillQuery = member.getByRole("article", { name: "Delivery Coordinator", exact: true });
    const deniedSkill = member.getByRole("article", { name: "Release Assistant", exact: true });
    const byTitle = member.getByRole("article", { name: "Data Analyst", exact: true });
    const byProductSkill = member.getByRole("article", { name: "Growth Operations Specialist", exact: true });
    const deniedProductSkill = member.getByRole("article", { name: "Procurement Specialist", exact: true });
    await refreshSearch(member);
    await expect(old).toContainText("Географию нужно проверить");
    await expect(member.getByRole("article", { name: "Junior QA Engineer", exact: true })).toContainText("Telegram · @forallqa");
    await expect(member.getByRole("article", { name: /БОЛЬШЕ ВСЕГО|оффер|QA-митап/ })).toHaveCount(0);
    await expect(member.getByRole("article", { name: "Test Analyst · USA only", exact: true })).toHaveCount(0);
    await expect(bySkill).toHaveCount(0);
    await expect(bySkillQuery).toHaveCount(0);
    await expect(byTitle).toHaveCount(0);

    await editCriterion(member, "Навыки и инструменты", "playwright, регрессионное тестирование");
    await refreshSearch(member, "Test Analyst");
    await expect(old).toBeVisible();
    await expect(bySkill).toBeVisible();
    await expect(bySkillQuery).toBeVisible();
    await expect(deniedSkill).toHaveCount(0);
    await bySkillQuery.getByText("Подробнее о вакансии", { exact: true }).click();
    const heading = bySkillQuery.locator("summary").filter({ hasText: /^Обязанности и требования$/ });
    await heading.click();
    const details = heading.locator("..");
    await expect(details.getByText("Run smoke and regression tests.", { exact: true })).toBeVisible();
    await expect(details.getByText("Swagger UI.", { exact: true })).toBeVisible();
    await expect(byTitle).toHaveCount(0);
    await expect(member.getByRole("article", { name: "Release Specialist · USA only", exact: true })).toHaveCount(0);

    await editCriterion(member, "Названия ролей и синонимы", "manual qa, data analyst");
    await refreshSearch(member);
    await expect(old).toBeVisible();
    await expect(bySkill).toBeVisible();
    await expect(byTitle).toBeVisible();
    await expect(byProductSkill).toHaveCount(0);

    await editCriterion(member, "Названия ролей и синонимы", "product manager");
    await editCriterion(member, "Навыки и инструменты", "дослідження продукту");
    await refreshSearch(member);
    await expect(byProductSkill).toBeVisible();
    await expect(byProductSkill).toContainText("Himalayas");
    await expect(deniedProductSkill).toHaveCount(0);
    await expect(old).toHaveCount(0);
  } finally {
    await context.close();
  }
});
