import { useLocale, type Locale } from "./locale";

export function LanguageSwitch({ busy, onChange }: {
  busy: boolean;
  onChange: (locale: Locale) => void;
}) {
  const { locale, t } = useLocale();
  return (
    <div className="interface-language" role="group" aria-label={t("Язык интерфейса")}>
      {(["ru", "en"] as const).map((choice) => (
        <button
          key={choice}
          type="button"
          lang={choice}
          aria-pressed={choice === locale}
          disabled={busy}
          onClick={() => onChange(choice)}
        >
          {choice.toUpperCase()}
        </button>
      ))}
    </div>
  );
}
