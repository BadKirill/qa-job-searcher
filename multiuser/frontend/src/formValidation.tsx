import { useId, useState } from "react";
import { ApiError } from "./api";
import { revealElement } from "./revealElement";
import { useLocale } from "./locale";

export type Issues = Record<string, string>;

export function FieldIssue({ id, message }: { id: string; message?: string }) {
  const { t } = useLocale();
  return message ? <small id={id} className="field-error" role="alert">{t(message)}</small> : null;
}

export function useIssues() {
  const id = useId();
  const [fields, setFields] = useState<Issues>({});
  const issueId = (field: string) => id + "-" + field;
  function show(issues: Issues, form?: HTMLElement | null) {
    setFields(issues);
    const names = Object.keys(issues);
    if (names.length && form) {
      const control = Array.from(form.querySelectorAll<HTMLElement>("[data-field]"))
        .find((item) => names.includes(item.dataset.field ?? ""));
      if (control) {
        let details = control.closest<HTMLDetailsElement>("details:not([open])");
        while (details) {
          details.open = true;
          details = details.parentElement?.closest<HTMLDetailsElement>("details:not([open])") ?? null;
        }
        requestAnimationFrame(() => {
          if (!control.isConnected) return;
          control.focus({ preventScroll: true });
          const label = control.closest("label");
          const groupIssue = control.querySelector<HTMLElement>(":scope > .field-error");
          revealElement(groupIssue ?? (label?.querySelector(".field-error") ? label : control));
        });
      }
    }
    return names.length > 0;
  }
  return {
    fields,
    clear(field: string) {
      setFields((current) => {
        if (!(field in current)) return current;
        const next = { ...current };
        delete next[field];
        return next;
      });
    },
    show,
    capture(error: unknown, names: string[], form?: HTMLElement | null) {
      return error instanceof ApiError && show(
        Object.fromEntries(names.filter((name) => error.fields[name]).map((name) => [name, error.fields[name]])),
        form,
      );
    },
    props(field: string, hint?: string) {
      return {
        "data-field": field,
        "aria-invalid": fields[field] ? true as const : undefined,
        "aria-describedby": [hint, fields[field] ? issueId(field) : undefined].filter(Boolean).join(" ") || undefined,
      };
    },
    message(field: string) {
      return <FieldIssue id={issueId(field)} message={fields[field]} />;
    },
  };
}

export function textIssue(value: string, max: number, required = "", min = 1) {
  const length = [...value].length;
  if (!length) return required;
  if (length < min) return `Минимум ${min} символов.`;
  if (length > max) return `Максимум ${max} символов.`;
  return "";
}

export function displayNameIssue(value: string) {
  const name = value.normalize("NFKC").trim();
  return textIssue(value, 120) || textIssue(name, 120, "Введите имя.")
    || (/\p{C}/u.test(name) ? "Уберите управляющие символы из имени." : "");
}

export function collect(rules: Issues) {
  return Object.fromEntries(Object.entries(rules).filter(([, message]) => message));
}

export function numberIssue(value: string, min: number, max: number) {
  return /^-?\d+$/.test(value) && Number(value) >= min && Number(value) <= max
    ? "" : `Введите целое число от ${min} до ${max}.`;
}

export function zoneIssue(value: string) {
  const basic = textIssue(value, 60, "Укажите часовой пояс.");
  if (basic) return basic;
  try {
    new Intl.DateTimeFormat(undefined, { timeZone: value });
    return "";
  } catch {
    return "Укажите часовой пояс, например Europe/Belgrade.";
  }
}

export function httpsIssue(value: string) {
  if (!value) return "Введите ссылку.";
  const length = textIssue(value, 2048);
  if (length) return length;
  const syntax = "Укажите корректную публичную ссылку HTTPS.";
  const scheme = "Укажите публичную ссылку HTTPS без данных входа.";
  if (/[\s\\]/.test(value)) return syntax;
  if (!/^https:\/\//i.test(value)) return scheme;
  try {
    const url = new URL(value);
    return url.username || url.password || url.port ? scheme : "";
  } catch {
    return syntax;
  }
}

export const unreadableAccessLink = "Одноразовая ссылка неполная. Попросите администратора выдать новую.";
export const invalidBoard = "До 80 латинских букв, цифр, дефисов или подчёркиваний.";
export const invalidTelegram = "Имя канала: 5–32 латинских букв, цифр или подчёркиваний.";
