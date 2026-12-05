import { expect, type Page } from "@playwright/test";

export async function skipWorkspaceTour(page: Page) {
  const tour = page.getByRole("dialog", { name: "Настройте поиск" });
  await expect(tour).toBeVisible();
  const completion = page.waitForResponse((response) =>
    response.url().endsWith("/api/account/onboarding") && response.request().method() === "DELETE");
  await tour.getByRole("button", { name: "Пропустить" }).click();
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
