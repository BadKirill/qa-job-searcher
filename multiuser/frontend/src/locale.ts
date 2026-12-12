import { createContext, useContext } from "react";
import { english } from "./english";

export type Locale = "ru" | "en";
export const defaultLocale: Locale = "en";
export type Translate = (message: string, ...values: unknown[]) => string;

const messagePatterns = [
  [/^Минимум (\d+) символов\.$/, "Минимум {0} символов."],
  [/^Максимум (\d+) символов\.$/, "Максимум {0} символов."],
  [/^Максимум (\d+) значений\.$/, "Максимум {0} значений."],
  [/^Введите целое число от (\d+) до (\d+)\.$/, "Введите целое число от {0} до {1}."],
  [/^роль: (.+)$/, "роль: {0}"],
  [/^уровень: (.+)$/, "уровень: {0}"],
  [/^фокус: (.+)$/, "фокус: {0}"],
  [/^домен: (.+)$/, "домен: {0}"],
  [/^навыки: (.+)$/, "навыки: {0}"],
  [/^формат: (.+)$/, "формат: {0}"],
] as const;

export function translate(locale: Locale, message: string, ...values: unknown[]) {
  let template = message;
  if (locale === "en") {
    if (Object.hasOwn(english, message)) {
      template = english[message];
    } else {
      for (const [pattern, key] of messagePatterns) {
        const match = pattern.exec(message);
        if (match) {
          template = english[key];
          values = match.slice(1);
          break;
        }
      }
    }
  }
  return values.length ? template.replace(/\{(\d+)\}/g, (_, index: string) => String(values[Number(index)])) : template;
}

export const russian: Translate = translate.bind(null, "ru");
export const LocaleContext = createContext<{ locale: Locale; t: Translate }>({
  locale: "ru",
  t: russian,
});

export function useLocale() {
  return useContext(LocaleContext);
}

const guestLocaleKey = "getcareer.interface-locale";

export function readGuestLocale(): Locale {
  try {
    const saved = localStorage.getItem(guestLocaleKey);
    return saved === "en" || saved === "ru" ? saved : defaultLocale;
  } catch {
    return defaultLocale;
  }
}

export function writeGuestLocale(locale: Locale) {
  try {
    localStorage.setItem(guestLocaleKey, locale);
  } catch {
    return;
  }
}
