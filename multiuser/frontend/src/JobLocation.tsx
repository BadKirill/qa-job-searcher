import countryCatalog from "../../src/qa_job_bot/country_names.json";
import { useLocale } from "./locale";
import "./job-location.css";

const minimumCollapsedCountries = 5;
const alternateNames = [
  "Congo", "Congo, The Democratic Republic of the", "Czech Republic", "Ivory Coast", "Kosovo",
  "Heard Island and McDonald Islands", "Holy See (Vatican City State)", "Palestine, State of",
  "Saint Helena, Ascension and Tristan da Cunha",
  "Saint Martin (French part)", "Sint Maarten (Dutch part)", "Syrian Arab Republic", "Turkey",
  "UK", "USA", "США", "Соединённые Штаты Америки",
];

function normalizeCountry(name: string) {
  return name.toLowerCase().normalize("NFKD").replace(/\p{M}/gu, "")
    .replace(/[‘’]/gu, "'").replace(/\bst\.\s+/gu, "saint ")
    .replace(/\s+&\s+/gu, " and ").replace(/\s+/gu, " ");
}

const countryNames = new Set([...Object.values(countryCatalog).flat(), ...alternateNames].map(normalizeCountry));

function parseCountryList(location: string) {
  const hasSemicolons = location.includes(";");
  const parts = location.split(hasSemicolons ? ";" : ",").map((part) => part.trim());
  if (parts.length < minimumCollapsedCountries) return [];

  const countries: string[] = [];
  for (let index = 0; index < parts.length; index += 1) {
    const part = parts[index];
    const next = parts[index + 1];
    const combined = `${part}, ${next}`;
    if (!hasSemicolons && next && countryNames.has(normalizeCountry(combined))) {
      countries.push(combined);
      index += 1;
    } else if (countryNames.has(normalizeCountry(part)) || Object.hasOwn(countryCatalog, part)) {
      countries.push(part);
    } else {
      return [];
    }
  }
  return countries;
}

export function JobLocation({ location, restrictions }: { location: string; restrictions?: string[] }) {
  const { t } = useLocale();
  const countries = restrictions?.join(", ") === location ? restrictions : parseCountryList(location);
  if (countries.length < minimumCollapsedCountries) return <span className="job-location">{location}</span>;

  return (
    <details className="job-location job-location-disclosure">
      <summary>
        <span className="job-location-preview">{countries.slice(0, 2).join(", ")}</span>
        <span className="job-location-toggle">{t("Все страны ({0})", countries.length)}</span>
      </summary>
      <p className="job-location-full">{location}</p>
    </details>
  );
}
