import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { JobCard } from "../src/Jobs";
import { LocaleContext, translate, type Locale } from "../src/locale";
import { makeJob } from "./fixtures";

function renderLocation(location: string, restrictions?: string[], locale: Locale = "ru") {
  const job = makeJob("location", { location, location_restrictions: restrictions });
  render(
    <LocaleContext.Provider value={{ locale, t: translate.bind(null, locale) }}>
      <JobCard job={job} tasks={[]} hasTemplate={false}
        onProfile={vi.fn()} onState={vi.fn()} onTask={vi.fn()} revision={0} />
    </LocaleContext.Provider>,
  );
}

it("shows a preview and reveals the original text for a structured list", async () => {
  const countries = ["Germany", "France", "Congo, The Democratic Republic of the", "Cape Verde (Cabo Verde)", "Portugal", "Serbia"];
  const location = countries.join(", ");
  renderLocation(location, countries);
  const summary = screen.getByText("Все страны (6)").closest("summary")!;
  expect(summary).toHaveTextContent("Germany, France");
  const original = screen.getByText(location);
  expect(original).not.toBeVisible();
  await userEvent.click(summary);
  expect(original).toBeVisible();
  await userEvent.click(summary);
  expect(original).not.toBeVisible();
});

it("recognizes legacy country lists containing names with commas", () => {
  renderLocation("Finland, Åland Islands, Congo, The Democratic Republic of the, Côte d’Ivoire, Palestine, State of");
  expect(screen.getByText("Все страны (5)")).toBeVisible();
  expect(screen.getByText("Finland, Åland Islands")).toBeVisible();
});

it("recognizes semicolon-separated country names and codes", () => {
  renderLocation("Сербия; Чехия; Великобритания; США; DE");
  expect(screen.getByText("Все страны (5)")).toBeVisible();
  expect(screen.getByText("Сербия, Чехия")).toBeVisible();
});

it("localizes the control while preserving the source text", async () => {
  const location = "Сербия, Чехия, Германия, Франция, Италия";
  renderLocation(location, undefined, "en");
  await userEvent.click(screen.getByText("All countries (5)"));
  expect(screen.getByText(location)).toBeVisible();
});

it.each([
  "Belgrade, Serbia",
  "Germany, France, Italy, Portugal",
  "Congo, The Democratic Republic of the, Germany, France, Italy",
  "Remote from Germany, France, the UK, or elsewhere, with occasional travel",
])("keeps short or free-form geography visible (%s)", (location) => {
  renderLocation(location, ["Germany", "France", "Italy", "Spain", "Portugal"]);
  expect(screen.getByText(location)).toBeVisible();
  expect(screen.queryByText(/Все страны/)).not.toBeInTheDocument();
});
