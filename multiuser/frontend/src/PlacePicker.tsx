import { useLocale } from "./locale";
import { useEffect, useId, useState } from "react";
import { errorMessage, request } from "./api";
import { FieldIssue, textIssue } from "./formValidation";

type Place = { id: string; label: string };

export function PlacePicker({
  label, kinds, values, field, issue, onChange, onQueryChange,
}: {
  label: string;
  kinds: string;
  values: string[];
  field?: string;
  issue?: string;
  onQueryChange?: (query: string) => void;
  onChange: (values: string[]) => void;
}) {
  const { t } = useLocale();
  const id = useId();
  const [query, setQuery] = useState("");
  const [items, setItems] = useState<Place[]>([]);
  const [known, setKnown] = useState<Record<string, string>>({});
  const [active, setActive] = useState(-1);
  const [open, setOpen] = useState(false);
  const [feedback, setFeedback] = useState("");
  const limit = textIssue(query, 120);
  const problem = limit || issue;
  const lookup = new URLSearchParams(values.map((value) => ["value", value])).toString();
  useEffect(() => {
    if (!lookup) return;
    const controller = new AbortController();
    void request<Record<string, Place[]>>(`/places/legacy?${lookup}`, { signal: controller.signal })
      .then((data) => {
        if (!controller.signal.aborted) {
          setKnown(Object.fromEntries(Object.values(data).flat().map((item) => [item.id, item.label])));
        }
      }).catch(() => undefined);
    return () => controller.abort();
  }, [lookup]);
  useEffect(() => {
    if (!open || !query.trim() || limit) return;
    const controller = new AbortController();
    const timer = window.setTimeout(() => {
      const params = new URLSearchParams({ q: query, kind: kinds });
      void request<{ items: Place[]; corrected: boolean }>(`/places?${params}`, { signal: controller.signal })
        .then((data) => {
          if (controller.signal.aborted) return;
          setItems(data.items);
          setFeedback(data.corrected ? "Возможно, вы имели в виду" : data.items.length ? "" : "Локация не найдена");
        }).catch((failure) => {
          if (!controller.signal.aborted) setFeedback(errorMessage(failure));
        });
    }, 180);
    return () => { controller.abort(); window.clearTimeout(timer); };
  }, [query, open, kinds, limit]);
  const choices = items.filter((item) => !values.includes(item.id));
  function select(item: Place) {
    setKnown({ ...known, [item.id]: item.label });
    onChange([...values, item.id]);
    setItems([]);
    setQuery("");
    onQueryChange?.("");
    setActive(-1);
    setOpen(false);
  }
  return (
    <div className="place-picker">
      <label htmlFor={id}>{t(label)}</label>
      <ul className="place-chips" aria-label={t("Выбрано · {0}", t(label))}>
        {values.map((value) => (
          <li key={value}>
            <button type="button" className="button secondary"
              aria-label={t("Убрать {0}", known[value] ?? value)}
              onClick={() => onChange(values.filter((item) => item !== value))}>
              {known[value] ?? value} ×
            </button>
          </li>
        ))}
      </ul>
      <input id={id} type="text" role="combobox" aria-autocomplete="list"
        aria-expanded={open && choices.length > 0} aria-controls={`${id}-options`}
        aria-activedescendant={open && active >= 0 && choices[active] ? `${id}-${active}` : undefined}
        data-field={field} aria-invalid={problem ? true : undefined}
        aria-describedby={problem ? `${id}-issue` : `${id}-feedback`}
        value={query} autoComplete="off"
        onFocus={() => setOpen(true)}
        onBlur={() => setOpen(false)}
        onChange={(event) => {
          setQuery(event.target.value); onQueryChange?.(event.target.value); setOpen(true); setActive(-1); setItems([]); setFeedback("");
        }}
        onKeyDown={(event) => {
          if (event.key === "Escape" && open) {
            event.preventDefault(); setOpen(false);
          } else if (choices.length && ["ArrowDown", "ArrowUp"].includes(event.key)) {
            event.preventDefault(); setOpen(true);
            setActive(event.key === "ArrowDown" ? Math.min(active + 1, choices.length - 1) : Math.max(active - 1, 0));
          } else if (event.key === "Enter" && query && open) {
            event.preventDefault();
            const item = choices[active];
            if (item) select(item);
          }
        }}
      />
      <FieldIssue id={`${id}-issue`} message={problem} />
      <div className="place-suggestions" hidden={!open || (!choices.length && !feedback)}>
        {!problem && feedback && <p id={`${id}-feedback`} role="status">{t(feedback)}</p>}
        <ul id={`${id}-options`} role="listbox" aria-label={t(label)} hidden={!choices.length}>
        {choices.map((item, index) => (
          <li key={item.id} id={`${id}-${index}`} role="option" aria-selected={active === index}
            onMouseDown={(event) => event.preventDefault()} onClick={() => select(item)}>
            {item.label}
          </li>
        ))}
      </ul>
    </div>
    </div>
  );
}
