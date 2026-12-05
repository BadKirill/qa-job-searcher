import { expect, test, type Page } from "@playwright/test";
import { openWorkspacePage, skipWorkspaceTour } from "./workspace-navigation";

const origin = "http://127.0.0.1:8016";
const password = "shared-sources-synthetic-password";

async function headers(page: Page) {
  const session = await (await page.request.get(`${origin}/api/session`)).json();
  return { origin, "x-csrf-token": session.csrf_token };
}

test("shared QA sources are connected for existing and invited accounts", async ({ page, browser }) => {
  await page.goto(origin);
  const session = await (await page.request.get(`${origin}/api/session`)).json();
  if (session.setup_required) {
    await page.getByLabel("Код первоначальной настройки").fill("e2e-setup-token-for-tests");
  } else {
    await page.getByLabel("Логин", { exact: true }).fill("admin");
  }
  await page.getByLabel("Пароль", { exact: false }).fill("accounts-synthetic-password");
  await page.getByRole("button", {
    name: session.setup_required ? "Создать рабочее пространство" : "Войти", exact: true,
  }).click();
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
    await member.goto(`${origin}/#invite=${encodeURIComponent(token)}`);
    await member.getByLabel("Пароль", { exact: true }).fill(password);
    await member.getByRole("button", { name: "Принять приглашение", exact: true }).click();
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
        profile: { role_keywords: ["manual qa"], remote_place_ids: ["city:rs-belgrade"], min_score: 100 },
      },
    });
    expect(profile.status()).toBe(200);
    await openWorkspacePage(member, "Вакансии");
    const response = member.waitForResponse((r) => r.url().endsWith("/api/search-runs") && r.request().method() === "POST");
    await member.getByRole("button", { name: "Обновить поиск", exact: true }).click();
    const task = await (await response).json();
    await expect.poll(async () => (
      await (await member.request.get(`${origin}/api/tasks/${task.id}`)).json()
    ).status).toBe("ready");
    await member.getByRole("button", { name: /Показать свежую выдачу/ }).click();
    await expect(member.getByRole("article", { name: "Test Analyst", exact: true })).toContainText("Географию нужно проверить");
    await expect(member.getByRole("article", { name: "Test Analyst · USA only", exact: true })).toHaveCount(0);
  } finally {
    await context.close();
  }
});
