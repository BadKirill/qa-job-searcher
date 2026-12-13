import { expect, type Locator, type Page } from "@playwright/test";

export async function chooseRussianGuestLocale(page: Page) {
  await page.addInitScript(() => {
    if (location.hostname === "127.0.0.1") localStorage.setItem("getcareer.interface-locale", "ru");
  });
}

export async function clickWithRussianAccountLocale(page: Page, submit: Locator) {
  const signedIn = page.waitForResponse((response) =>
    response.request().method() === "POST" && /\/api\/(login|setup|invitations\/accept|password-resets\/accept)$/.test(response.url()),
  );
  await submit.click();
  const session = await signedIn;
  expect(session.ok()).toBeTruthy();
  const { csrf_token, locale } = await session.json();
  if (locale === "ru") return;
  const origin = new URL(session.url()).origin;
  const saved = await page.request.put(`${origin}/api/account/locale`, {
    headers: { origin, "x-csrf-token": csrf_token },
    data: { locale: "ru" },
  });
  expect(saved.ok()).toBeTruthy();
  await page.reload();
}

export async function skipWorkspaceTour(page: Page, locale: "en" | "ru" = "ru") {
  const tour = page.getByRole("dialog", { name: locale === "en" ? "Set up your search" : "Настройте поиск" });
  await expect(tour).toBeVisible();
  const completion = page.waitForResponse((response) =>
    response.url().endsWith("/api/account/onboarding") && response.request().method() === "DELETE");
  await tour.getByRole("button", { name: locale === "en" ? "Skip" : "Пропустить" }).click();
  expect((await completion).status()).toBe(204);
}

export async function openWorkspacePage(page: Page, name: string) {
  const menu = page.locator(".account-menu > summary");
  const label = name === "Выйти из аккаунта" ? "Выйти" : name;
  const button = page.getByRole("button", { name: label, exact: true });
  if (["Настройки поиска", "Эталон CV", "Аккаунт и доступ", "Выйти из аккаунта"].includes(name)) {
    await expect(menu.or(button).first()).toBeVisible();
    if (await menu.isVisible()) {
      if (await page.locator(".account-menu").getAttribute("open") === null) await menu.click();
      await page.getByRole("navigation", { name: "Меню аккаунта" })
        .getByRole("button", { name: label, exact: true }).click();
      return;
    }
  }
  await button.click();
}
