import { useEffect, useId, useLayoutEffect, useRef, useState, type KeyboardEvent } from "react";
import { useLocale, type Locale } from "./locale";

const languages = { en: "English", ru: "Русский" } as const;
const choices = ["en", "ru"] as const;
const [firstChoice, lastChoice] = choices;

export function LanguageSwitch({ busy, onChange }: {
  busy: boolean;
  onChange: (locale: Locale) => void;
}) {
  const { locale, t } = useLocale();
  const [open, setOpen] = useState(false);
  const control = useRef<HTMLDivElement>(null);
  const trigger = useRef<HTMLButtonElement>(null);
  const menu = useRef<HTMLDivElement>(null);
  const firstFocus = useRef<Locale>(locale);
  const menuId = useId();
  const label = t("Язык интерфейса");
  const code = locale.toUpperCase();

  function showMenu(choice: Locale) {
    if (busy) return;
    firstFocus.current = choice;
    setOpen(true);
  }

  function closeAndFocusTrigger() {
    trigger.current?.focus();
    setOpen(false);
  }

  useLayoutEffect(() => {
    if (open) menu.current?.querySelector<HTMLButtonElement>(`[lang="${firstFocus.current}"]`)?.focus();
  }, [open]);

  useEffect(() => {
    if (!open) return;
    function dismissOutside(event: PointerEvent) {
      if (!control.current?.contains(event.target as Node)) setOpen(false);
    }
    document.addEventListener("pointerdown", dismissOutside);
    return () => document.removeEventListener("pointerdown", dismissOutside);
  }, [open]);

  function handleKeys(event: KeyboardEvent<HTMLDivElement>) {
    const { key } = event;
    if (!open) {
      if (key === "ArrowDown" || key === "ArrowUp") {
        event.preventDefault();
        showMenu(key === "ArrowDown" ? firstChoice : lastChoice);
      }
      return;
    }

    if (key === "Escape" || key === "Tab") {
      if (key === "Escape") event.preventDefault();
      closeAndFocusTrigger();
      return;
    }

    if (key !== "Home" && key !== "End" && key !== "ArrowDown" && key !== "ArrowUp") return;
    const active = event.target as HTMLElement;
    const adjacent = active.lang === firstChoice ? lastChoice : firstChoice;
    const next = { Home: firstChoice, End: lastChoice, ArrowDown: adjacent, ArrowUp: adjacent }[key];
    event.preventDefault();
    menu.current?.querySelector<HTMLButtonElement>(`[lang="${next}"]`)?.focus();
  }

  return (
    <div
      className="interface-language"
      ref={control}
      onKeyDown={handleKeys}
      onBlur={(event) => {
        if (!event.currentTarget.contains(event.relatedTarget)) setOpen(false);
      }}
    >
      <button
        type="button"
        className="language-trigger"
        ref={trigger}
        aria-label={`${label} (${code})`}
        aria-haspopup="menu"
        aria-expanded={open}
        aria-controls={open ? menuId : undefined}
        aria-disabled={busy || undefined}
        onClick={() => {
          if (open) closeAndFocusTrigger();
          else showMenu(locale);
        }}
      >
        <span className={`language-flag language-flag-${locale}`} aria-hidden="true" />
        {code}
        <span className="language-chevron" aria-hidden="true" />
      </button>
      {open && (
        <div className="language-menu" id={menuId} role="menu" aria-label={label} ref={menu}>
          {choices.map((choice) => (
            <button
              key={choice}
              type="button"
              role="menuitemradio"
              lang={choice}
              tabIndex={-1}
              aria-checked={choice === locale}
              onClick={() => {
                closeAndFocusTrigger();
                onChange(choice);
              }}
            >
              <span className={`language-flag language-flag-${choice}`} aria-hidden="true" />
              {languages[choice]}
            </button>
          ))}
        </div>
      )}
    </div>
  );
}
