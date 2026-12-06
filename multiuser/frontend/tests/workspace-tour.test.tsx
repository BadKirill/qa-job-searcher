import { fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { App } from "../src/App";
import { tourPlacement } from "../src/WorkspaceTour";
import { server } from "./fixtures";

function personalWorkspace(pending: boolean) {
  const backend = server();
  backend.state.session.user = { id: "member", login: "member", display_name: "Member", role: "user" };
  backend.state.onboardingPending = pending;
  vi.stubGlobal("ResizeObserver", class {
    observe() {}
    disconnect() {}
  });
  render(<App />);
  return backend;
}

it("opens the highlighted menu, returns to previous steps, and opens search settings on completion", async () => {
  const backend = personalWorkspace(true);
  const dialog = await screen.findByRole("dialog", { name: "Настройте поиск" });
  const tour = within(dialog);
  expect(tour.getByRole("heading")).toHaveFocus();
  expect(tour.getByText("Шаг 1 из 4")).toBeVisible();
  const next = tour.getByRole("button", { name: "Далее" });
  const skip = tour.getByRole("button", { name: "Пропустить" });
  next.focus();
  fireEvent.keyDown(next, { key: "Tab" });
  expect(skip).toHaveFocus();
  fireEvent.keyDown(skip, { key: "Tab", shiftKey: true });
  expect(next).toHaveFocus();
  fireEvent.keyDown(next, { key: "ArrowRight" });
  expect(next).toHaveFocus();
  await userEvent.click(next);
  expect(tour.getByRole("heading", { name: "Получите вакансии" })).toHaveFocus();
  await userEvent.click(tour.getByRole("button", { name: "Назад" }));
  expect(tour.getByText("Шаг 1 из 4")).toBeVisible();
  for (let step = 1; step <= 3; step += 1) await userEvent.click(tour.getByRole("button", { name: "Далее" }));
  expect(tour.getByRole("heading", { name: "Отслеживайте отклики" })).toHaveFocus();
  await userEvent.click(tour.getByRole("button", { name: "Открыть настройки поиска" }));
  expect(dialog).not.toBeInTheDocument();
  expect(window.location.search).toBe("?view=search_settings");
  await waitFor(() => expect(backend.state.onboardingPending).toBe(false));
  expect(backend.calls.some((call) => call.path === "/search")).toBe(false);
});

it("closes on Escape and lets the user retry a failed completion without reopening the tour", async () => {
  const backend = personalWorkspace(true);
  const dialog = await screen.findByRole("dialog", { name: "Настройте поиск" });
  backend.failures.push({ path: "/account/onboarding", status: 500, detail: "Synthetic failure" });
  fireEvent(dialog, new Event("cancel", { bubbles: true, cancelable: true }));
  expect(dialog).not.toBeInTheDocument();
  expect(await screen.findByText("Не удалось сохранить прохождение тура.")).toBeVisible();
  expect(window.location.search).toBe("");
  await userEvent.click(screen.getByRole("button", { name: "Повторить" }));
  await waitFor(() => expect(backend.state.onboardingPending).toBe(false));
  expect(screen.queryByRole("dialog")).not.toBeInTheDocument();
});

it("leaves the workspace usable when onboarding is absent", async () => {
  const backend = personalWorkspace(false);
  await screen.findByRole("article", { name: "Senior QA Engineer job-1" });
  expect(backend.calls.some((call) => call.path === "/account/onboarding" && call.method === "GET")).toBe(true);
  expect(screen.queryByRole("dialog")).not.toBeInTheDocument();
});

it.each([
  ["below", { left: 88, top: 35, width: 100, height: 40 }, { left: 28, top: 94 }],
  ["above", { left: 88, top: 315, width: 100, height: 40 }, { left: 28, top: 86 }],
  ["right", { left: 20, top: 169, width: 60, height: 58 }, { left: 99, top: 93 }],
  ["left", { left: 424, top: 169, width: 50, height: 58 }, { left: 185, top: 93 }],
  ["constrained below", { left: 164, top: 176, width: 160, height: 65 }, { left: 134, top: 260, maxHeight: 148 }],
  ["constrained above", { left: 164, top: 185, width: 160, height: 65 }, { left: 134, top: 12, maxHeight: 154 }],
])("places the tour panel %s without exceeding the viewport", (_, target, expected) => {
  const result = tourPlacement(target, { width: 220, height: 210 }, { width: 500, height: 420 });
  expect(result.panel).toEqual(expected);
  expect(result.spot).toMatchObject({ left: target.left - 5, top: target.top - 5 });
});

it("prioritizes accessible controls on a very short viewport", () => {
  const target = { left: 90, top: 68, width: 110, height: 32 };
  expect(tourPlacement(target, { width: 280, height: 212 }, { width: 320, height: 164 })).toEqual({
    spot: null,
    panel: { left: 20, top: 12 },
  });
});

it("centers the panel when an element is missing or fully off-screen", () => {
  const panel = { width: 280, height: 212 };
  const viewport = { width: 320, height: 640 };
  for (const target of [null, { left: 0, top: 652, width: 40, height: 20 }]) {
    expect(tourPlacement(target, panel, viewport)).toEqual({ spot: null, panel: { left: 20, top: 214 } });
  }
});
