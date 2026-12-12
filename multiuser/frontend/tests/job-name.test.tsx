import { act, render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { JobName } from "../src/JobName";

const name = "Senior Staff Software Engineer for Global Reliability and Distributed Payments";

it("shows the full label and dismisses its tooltip with keyboard, pointer or touch", async () => {
  vi.spyOn(HTMLElement.prototype, "clientWidth", "get").mockReturnValue(120);
  vi.spyOn(HTMLElement.prototype, "scrollWidth", "get").mockReturnValue(360);
  const user = userEvent.setup();
  const { container } = render(<><h2><JobName name={name} /></h2><button>Outside</button></>);
  const label = screen.getByText(name);
  const tooltip = () => container.querySelector(".job-name-tooltip");

  await user.tab();
  expect(label).toHaveFocus();
  expect(tooltip()).toHaveTextContent(name);
  expect(tooltip()).toHaveAttribute("aria-hidden", "true");
  expect(screen.getByRole("heading", { name })).toBeVisible();
  await user.keyboard("{Escape}");
  expect(tooltip()).not.toBeInTheDocument();

  await user.hover(label);
  expect(tooltip()).toHaveTextContent(name);
  await user.unhover(label);
  expect(tooltip()).not.toBeInTheDocument();

  await user.pointer([{ keys: "[TouchA>]", target: label }, { keys: "[/TouchA]", target: label }]);
  expect(tooltip()).toHaveTextContent(name);
  await user.click(screen.getByRole("button", { name: "Outside" }));
  expect(tooltip()).not.toBeInTheDocument();
});

it("skips names that fit and updates the tooltip after a resize", async () => {
  const width = vi.spyOn(HTMLElement.prototype, "clientWidth", "get").mockReturnValue(400);
  vi.spyOn(HTMLElement.prototype, "scrollWidth", "get").mockReturnValue(360);
  let measure: () => void;
  const disconnect = vi.fn();
  vi.stubGlobal("ResizeObserver", class {
    constructor(callback: () => void) { measure = callback; }
    observe() {}
    disconnect() { disconnect(); }
  });
  const user = userEvent.setup();
  const { container, unmount } = render(<JobName name={name} />);
  const label = screen.getByText(name);
  expect(label).not.toHaveAttribute("tabindex");
  await user.hover(label);
  expect(container.querySelector(".job-name-tooltip")).not.toBeInTheDocument();

  width.mockReturnValue(120);
  act(() => measure());
  expect(label).toHaveAttribute("tabindex", "0");
  await user.click(label);
  expect(container.querySelector(".job-name-tooltip")).toHaveTextContent(name);

  width.mockReturnValue(400);
  act(() => measure());
  expect(label).not.toHaveAttribute("tabindex");
  expect(container.querySelector(".job-name-tooltip")).not.toBeInTheDocument();
  unmount();
  expect(disconnect).toHaveBeenCalledOnce();
});
