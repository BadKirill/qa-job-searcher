import { useLocale } from "./locale";
import {
  useEffect,
  useCallback,
  useId,
  useLayoutEffect,
  useMemo,
  useRef,
  useState,
  type ComponentPropsWithRef,
  type SelectHTMLAttributes,
} from "react";
import { ApiError, errorMessage, request } from "./api";
import { formatCreatedAt, Loading, Notice } from "./components";
import { PlacePicker, placeOptionLabel, type PlaceOption } from "./PlacePicker";
import { useRevealOn, useRevealTarget } from "./revealElement";
import { collect, numberIssue, textIssue, useIssues, zoneIssue } from "./formValidation";
import { SearchSources, type SourceType } from "./SearchSources";
import type { Fact } from "./types";
import { criteriaFromCv } from "./cvEvidence";
import "./search-settings.css";

export type SearchSpec = {
  remote_place_ids?: string[] | null;
  hybrid_place_ids?: string[] | null;
  office_place_ids?: string[] | null;
  preferred_place_ids?: string[];
  excluded_place_ids?: string[];
  availability?: { zone: string; start: string; end: string } | null;
  role_keywords: string[];
  source_queries: string[];
  excluded_title_keywords: string[];
  preferred_seniority: string[];
  focus_qa_keywords: string[];
  domain_keywords: string[];
  skill_keywords: string[];
  allowed_locations: string[];
  blocked_locations: string[];
  candidate_locations: string[];
  hybrid_locations: string[];
  workplace_types: string[];
  working_languages: ("ru" | "en" | "uk")[];
  exclude_entry_level: boolean;
  qa_title_fallback: boolean;
  allow_unknown_remote_location: boolean;
  min_cv_score: number;
  matching_mode: "universal";
};
export type Source = {
  id: string;
  kind: string;
  enabled: boolean;
  version: number;
  config: Record<string, unknown>;
  name: string;
  valid: boolean;
  limitations: string;
  builtin?: boolean;
};
export type Preferences = {
  search_profile: {
    version: number;
    editor_version?: number;
    generation?: number;
    name?: string;
    variant_id?: string;
    saved_version?: number;
    saved_variant_id?: string;
    saved_name?: string;
    preset_id?: string | null;
    configured: boolean;
    profile: SearchSpec | null;
  };
  sources: { version: number; items: Source[] };
};
const fields = [
  ["role_keywords", "Названия ролей и синонимы", "через запятую. Достаточно совпадения с одной ролью, её синонимом или обязанностями"],
  ["source_queries", "Запросы для сайтов вакансий", "до восьми фраз. Отправляем их по отдельности и добавляем варианты названий ролей"],
  ["excluded_title_keywords", "Исключения в названиях", "вакансии с этими словами в названии пропускаются, например lead, intern"],
  ["preferred_seniority", "Предпочтительные уровни", "предпочтения для поиска, например middle, senior"],
  ["focus_qa_keywords", "Приоритетные направления", "приоритеты для поиска, например design systems, ux research"],
  ["domain_keywords", "Отрасли", "предпочтения для поиска, например fintech, education"],
  ["skill_keywords", "Навыки и инструменты", "через запятую. Совпадение с любым навыком может добавить вакансию, даже если её роль отличается"],
  ["allowed_locations", "Предпочтения по локации вакансии", "если пусто, география не ограничена этим списком"],
  ["blocked_locations", "Исключения по локации вакансии", "оставьте пустым, если исключений нет"],
  ["candidate_locations", "Откуда могу работать", "ваши страны и города для проверки ограничений работодателя"],
  ["hybrid_locations", "Города для гибридной работы", "укажите города, где готовы приезжать в офис, например berlin"],
] as const;
const workplace = [
  ["remote", "Удалённо", "работа вне офиса", "remote_place_ids", "Откуда могу работать удалённо", "country,city,region,state"],
  ["hybrid", "Гибрид", "часть времени в офисе", "hybrid_place_ids", "Где готов ездить в офис при гибриде", "country,city"],
  ["on-site", "В офисе", "работа на месте", "office_place_ids", "Где готов работать в офисе", "country,city"],
] as const;
const termLimits = { source_queries: 8, skill_keywords: 200 } as const;
const workingLanguages = [
  ["ru", "Русскоязычные"],
  ["en", "Англоязычные"],
  ["uk", "Украиноязычные"],
] as const;
const flags = [
  ["exclude_entry_level", "Исключать Junior и стажировки", "пропускать вакансии начального уровня"],
  ["qa_title_fallback", "Учитывать дополнительные QA-названия", "искать также по встроенному списку QA-ролей"],
] as const;
export const emptySearch: SearchSpec = {
  role_keywords: [],
  source_queries: [],
  excluded_title_keywords: [],
  preferred_seniority: [],
  focus_qa_keywords: [],
  domain_keywords: [],
  skill_keywords: [],
  allowed_locations: [],
  blocked_locations: [],
  candidate_locations: [],
  hybrid_locations: [],
  workplace_types: ["remote"],
  working_languages: [],
  exclude_entry_level: false,
  qa_title_fallback: false,
  allow_unknown_remote_location: false,
  min_cv_score: 4,
  matching_mode: "universal",
};
type SearchTemplates = { items: Record<string, SearchSpec>; labels?: Record<string, string> };
function FieldHint({ id, children }: { id: string; children: string }) {
  return <small className="field-hint" id={id}>({children})</small>;
}

function CriteriaInput({
  label,
  hint,
  issue,
  ...input
}: ComponentPropsWithRef<"input"> & { label: string; hint: string; issue?: string }) {
  const { t } = useLocale();
  const id = useId();
  const control = (
    <input
      {...input}
      data-field={input.name}
      aria-labelledby={id}
      aria-describedby={`${id}-hint${issue ? ` ${id}-issue` : ""}`}
      aria-invalid={issue ? true : undefined}
      autoComplete="off"
      data-1p-ignore
    />
  );
  return (
    <label className={input.type === "checkbox" ? "checkbox-row" : undefined}>
      {input.type === "checkbox" && control}
      <span>
        <span id={id}>{t(label)}</span>
        <FieldHint id={`${id}-hint`}>{t(hint ?? "")}</FieldHint>
      </span>
      {input.type !== "checkbox" && control}
      {issue && <small id={`${id}-issue`} className="field-error" role="alert">{t(issue)}</small>}
    </label>
  );
}

function SettingsSelect({
  label,
  hint,
  ...select
}: SelectHTMLAttributes<HTMLSelectElement> & { label: string; hint: string }) {
  const { t } = useLocale();
  const id = useId();
  return (
    <label>
      <span>
        <span id={id}>{t(label)}</span>
        <FieldHint id={`${id}-hint`}>{t(hint ?? "")}</FieldHint>
      </span>
      <span className="settings-select">
        <select {...select} aria-labelledby={id} aria-describedby={[`${id}-hint`, select["aria-describedby"]].filter(Boolean).join(" ")} />
      </span>
    </label>
  );
}

function CriteriaNotice({ message, onDismiss }: {
  message: string;
  onDismiss: () => void;
}) {
  const { t } = useLocale();
  const target = useRevealOn<HTMLDivElement>(message);
  return (
    <div ref={target} className={message ? "criteria-notice" : "sr-only"}>
      <span role="status">{message}</span>
      {message && (
        <button type="button" className="text-button" onClick={onDismiss}>
          {t("Закрыть уведомление")}
        </button>
      )}
    </div>
  );
}

type ProfileVersion = {
  version: number;
  variant_id?: string;
  name?: string;
  active: boolean;
  deleted?: boolean;
  created_at?: string;
  preset_id?: string | null;
  profile: Partial<SearchSpec> & { require_remote?: boolean };
  editable_profile?: SearchSpec;
};

type VariantAction = "activate" | "rename" | "delete";

const geographicFields = [
  ["preferred_place_ids", "Предпочтения по локации вакансии", "country,city,region,state"],
  ["excluded_place_ids", "Исключения по локации вакансии", "country,city,region,state"],
] as const;

function ProfileHistory({ onLoad, onAction }: {
  onLoad: (item: ProfileVersion) => void;
  onAction: (item: ProfileVersion, action: VariantAction) => void;
}) {
  const { t, locale } = useLocale();
  const [items, setItems] = useState<ProfileVersion[] | null>(null);
  const [error, setError] = useState("");
  const [retry, setRetry] = useState(0);
  useEffect(() => {
    const controller = new AbortController();
    request<{ items: ProfileVersion[] }>("/search-profile/versions", {
      signal: controller.signal,
    })
      .then((data) => {
        if (!controller.signal.aborted) {
          setItems(data.items);
          setError("");
        }
      })
      .catch((failure) => {
        if (!controller.signal.aborted) setError(errorMessage(failure));
      });
    return () => controller.abort();
  }, [retry]);
  if (error) {
    return (
      <Notice>
        {t(error)}
        <button
          type="button"
          className="text-button"
          onClick={() => {
            setError("");
            setRetry((value) => value + 1);
          }}
        >
          {t("Повторить загрузку версий")}
        </button>
      </Notice>
    );
  }
  if (!items) return <Loading text={t("Загружаем версии профиля…")} />;
  if (!items.length) return <p>{t("Сохранённых версий пока нет.")}</p>;
  return (
    <ol className="profile-versions" role="list">
      {[...items].reverse().filter((item) => !item.deleted).map((item) => {
        const { version, active, profile, name, created_at } = item;
        return (
        <li key={version} data-active={active} data-version={version}>
          <details>
            <summary>
              {name ?? t("Версия {0}", version)}{active ? t(" · используется в поиске") : ""}
              {created_at && <small> · {formatCreatedAt(created_at, locale)}</small>}
            </summary>
            <p className="version-hint">{t("Откройте критерии этой версии для правок или переключите поиск на неё.")}</p>
            <div className="source-actions">
              <button type="button" className="button secondary" onClick={() => onLoad(item)}>{t("Редактировать эту версию")}</button>
              <button type="button" className="button secondary" disabled={active}
                onClick={() => onAction(item, "activate")}>{t("Использовать в поиске")}</button>
              <button type="button" className="button secondary"
                onClick={() => onAction(item, "rename")}>{t("Переименовать")}</button>
              <button type="button" className="button secondary"
                disabled={active && items.length > 1}
                onClick={() => onAction(item, "delete")}>{t("Удалить вариант")}</button>
            </div>
            <dl>
              {fields.filter(([field]) => profile[field]?.length).map(([field, label]) => (
                <div key={field}>
                  <dt>{t(label)}</dt>
                  <dd>{profile[field]?.join(", ")}</dd>
                </div>
              ))}
              <div>
                <dt>{t("Формат работы")}</dt>
                <dd>
                  {workplace
                    .filter(([mode]) => profile.workplace_types?.includes(mode))
                    .map(([, label]) => t(label))
                    .join(", ") ||
                    (profile.require_remote ? t("Удалённо или допустимый гибрид") : t("Любой"))}
                </dd>
              </div>
              <div>
                <dt>{t("Рабочий язык")}</dt>
                <dd>
                  {workingLanguages
                    .filter(([language]) => profile.working_languages?.includes(language))
                    .map(([, label]) => t(label))
                    .join(", ") || t("Любой")}
                </dd>
              </div>
              {flags.map(([field, label]) => (
                <div key={field}>
                  <dt>{t(label)}</dt>
                  <dd>{profile[field] ? t("Да") : t("Нет")}</dd>
                </div>
              ))}
              <div>
                <dt>{t("Порог слабого совпадения с CV")}</dt>
                <dd>{typeof profile.min_cv_score === "number" ? t("{0} из 10", profile.min_cv_score) : "—"}</dd>
              </div>
            </dl>
          </details>
        </li>
        );
      })}
    </ol>
  );
}

function CvCriteriaPreview({ facts, templates, draftSkills, onProfile, onApply }: {
  facts?: Fact[];
  templates: SearchTemplates;
  draftSkills: string;
  onProfile?: () => void;
  onApply: (values: Record<string, string>) => void;
}) {
  const { t } = useLocale();
  const { relatedSkills, ...choices } = useMemo(() => criteriaFromCv(facts ?? [], Object.values(templates.items)), [facts, templates]);
  const [checked, setChecked] = useState<Record<string, boolean>>({});
  if (!facts) return <p>{t("Сначала загрузите и подтвердите эталон CV.")} {onProfile && (
    <button type="button" className="text-button" onClick={onProfile}>{t("Открыть эталон CV")}</button>
  )}</p>;
  const groups = fields.filter(([field]) => field in choices).map(([field, label]) => ({
    field, label, values: choices[field as keyof typeof choices], byDefault: true,
  })).filter(({ values }) => values.length);
  const extraGroups = relatedSkills.map(({ label, skills }) => ({
    label, field: "skill_keywords", values: skills, byDefault: false,
  }));
  if (!groups.length && !extraGroups.length) return <p>{t("Подтверждённых формулировок для подстановки пока нет.")}</p>;
  const isChecked = (field: string, value: string, byDefault: boolean) => checked[`${field}:${value}`] ?? byDefault;
  const extras = extraGroups.flatMap(({ values }) => values);
  const allExtrasChecked = extras.every((value) => isChecked("skill_keywords", value, false));
  const selected: Record<string, string[]> = {};
  for (const { field, values, byDefault } of [...groups, ...extraGroups]) {
    const chosen = values.filter((value) => isChecked(field, value, byDefault));
    if (chosen.length) (selected[field] ??= []).push(...chosen);
  }
  const existing = draftSkills.split(",").map((value) => value.trim().toLowerCase()).filter(Boolean);
  const selectedSkills = selected.skill_keywords ?? [];
  const skillsOverflow = new Set([...existing, ...selectedSkills.map((value) => value.toLowerCase())]).size > termLimits.skill_keywords;
  const extrasSet = new Set(extras);
  const bulkSkills = new Set([...existing, ...selectedSkills.filter((value) => !extrasSet.has(value)).map((value) => value.toLowerCase())]);
  const bulkOptions = new Set<string>();
  for (const value of [...selectedSkills.filter((skill) => extrasSet.has(skill)), ...extras]) {
    const key = value.toLowerCase();
    if (bulkSkills.has(key) || bulkSkills.size < termLimits.skill_keywords) {
      bulkSkills.add(key);
      bulkOptions.add(value);
    }
  }
  const limitedBulk = bulkOptions.size < extras.length;
  function renderGroup({ field, label, values, byDefault }: typeof extraGroups[number]) {
    return (
      <fieldset key={label} className="cv-criteria-group">
        <legend>{t(label)}</legend>
        {values.map((value) => (
          <label key={value} className="checkbox-row"><input type="checkbox" checked={isChecked(field, value, byDefault)}
            onChange={(event) => {
              const valueChecked = event.target.checked;
              setChecked((current) => ({ ...current, [`${field}:${value}`]: valueChecked }));
            }} /> {value}</label>
        ))}
      </fieldset>
    );
  }
  return (
    <div className="cv-criteria-preview">
      <p>{t("Выбранные предложения добавятся к вашим критериям в черновике.")}</p>
      {groups.map(renderGroup)}
      {extraGroups.length > 0 && <details className="cv-related-skills">
        <summary>{t("Дополнительные навыки по специальностям · {0}", extras.length)}</summary>
        <p>{t("Отметьте навыки, которые хотите добавить в поиск.")}</p>
        <button type="button" className="button secondary" onClick={() => setChecked((current) => ({
          ...current, ...Object.fromEntries(extras.map((value) => [`skill_keywords:${value}`, !allExtrasChecked && bulkOptions.has(value)])),
        }))}>{allExtrasChecked ? t("Снять выбор со всех дополнительных навыков") : limitedBulk ? t("Выбрать навыки до лимита") : t("Выбрать все дополнительные навыки")}</button>
        {limitedBulk && <p>{t("В профиле можно сохранить до {0} навыков.", termLimits.skill_keywords)}</p>}
        {extraGroups.map(renderGroup)}
      </details>}
      {skillsOverflow && <p role="status">{t("Снимите часть отметок, чтобы в черновике было до {0} навыков.", termLimits.skill_keywords)}</p>}
      <button type="button" className="button secondary" disabled={!Object.keys(selected).length || skillsOverflow} onClick={() =>
        onApply(Object.fromEntries(Object.entries(selected).map(([field, values]) => [field, values.join(", ")]))) }>
        {t("Добавить в черновик")}
      </button>
    </div>
  );
}

export function SearchSettings({
  section = "all",
  landing = false,
  visible = true,
  onSection,
  onChange,
  cvFacts,
  onProfile,
}: {
  section?: "all" | "criteria" | "sources";
  landing?: boolean;
  visible?: boolean;
  onSection?: (page: "search_settings" | "criteria" | "sources") => void;
  onChange?: () => void;
  cvFacts?: Fact[];
  onProfile?: () => void;
}) {
  const { locale, t } = useLocale();
  const [localPage, setLocalPage] = useState(section);
  const page = onSection ? section : localPage;
  const choosePage = (value: "all" | "criteria" | "sources") => {
    if (onSection) onSection(value === "all" ? "search_settings" : value);
    else setLocalPage(value);
  };
  const [state, setState] = useState<Preferences | null>(null);
  const [types, setTypes] = useState<SourceType[]>([]);
  const [presets, setPresets] = useState<SearchTemplates>({ items: {} });
  const [form, setForm] = useState<SearchSpec>(emptySearch);
  const [terms, setTerms] = useState<Record<string, string>>({});
  const [revision, setRevision] = useState(0);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [presetChoice, setPresetChoice] = useState<string | null>(null);
  const [appliedPreset, setAppliedPreset] = useState<string | null>(null);
  const [cvPreview, setCvPreview] = useState(false);
  const [historyOpen, setHistoryOpen] = useState(false);
  const historyId = useId();
  const [edited, setEdited] = useState<{ id: string; name: string } | null>(null);
  const [baseline, setBaseline] = useState("");
  const [saveName, setSaveName] = useState("");
  const [showNew, setShowNew] = useState(false);
  const [rename, setRename] = useState<ProfileVersion | null>(null);
  const [replaceDraft, setReplaceDraft] = useState<(() => void) | null>(null);
  const [removing, setRemoving] = useState<ProfileVersion | null>(null);
  const [criteriaNotice, setCriteriaNotice] = useState<{ area: "preset" | "cv" | "save"; message: string } | null>(null);
  const [legacyChoices, setLegacyChoices] = useState<Record<string, PlaceOption[]> | null>(null);
  const [accountConflict, setAccountConflict] = useState(false);
  const issues = useIssues();
  const nameIssues = useIssues();
  const fieldErrors = issues.fields;
  const [threshold, setThreshold] = useState(String(emptySearch.min_cv_score));
  const placeQueries = useRef<Record<string, string>>({});
  const [placeRevision, setPlaceRevision] = useState(0);
  useEffect(() => {
    if (page === "sources") placeQueries.current = {};
  }, [page]);
  const criteriaForm = useRef<HTMLFormElement>(null);
  const [roleInput, revealRoles] = useRevealTarget<HTMLInputElement>(true);
  const dialog = useRef<HTMLDialogElement>(null);
  const preset = presetChoice ?? appliedPreset ?? "";
  const activePreset = appliedPreset ? presets.items[appliedPreset] : undefined;
  const presetFields = ["role_keywords", "source_queries", "focus_qa_keywords", "skill_keywords"] as const;
  const presetEdited = activePreset && (
    presetFields.some((field) => terms[field]?.toLowerCase() !== activePreset[field].join(", ").toLowerCase())
    || form.qa_title_fallback !== activePreset.qa_title_fallback
  );
  const draft = JSON.stringify([form, terms, threshold, appliedPreset]);
  const usePreferredForRemote = form.workplace_types.includes("remote")
    && !form.remote_place_ids && !terms.candidate_locations?.trim()
    && !!form.preferred_place_ids?.length && form.preferred_place_ids.every((id) => !id.startsWith("region:"));
  const dirty = !!baseline && baseline !== draft;
  useEffect(() => {
    if (!dirty) return;
    const warn = (event: BeforeUnloadEvent) => event.preventDefault();
    window.addEventListener("beforeunload", warn);
    return () => window.removeEventListener("beforeunload", warn);
  }, [dirty]);
  const loadDraft = useCallback((profile: SearchSpec, presetId: string | null = null) => {
    const updatedTerms = Object.fromEntries(fields.map(([field]) => [field, profile[field]?.join(", ") ?? ""]));
    setForm(profile);
    setTerms(updatedTerms);
    setCriteriaNotice((notice) => notice?.area === "preset" ? null : notice);
    issues.show({});
    placeQueries.current = {};
    setPlaceRevision((value) => value + 1);
    const profileThreshold = String(profile.min_cv_score);
    setThreshold(profileThreshold);
    setAppliedPreset(presetId);
    setPresetChoice(null);
    setBaseline(JSON.stringify([profile, updatedTerms, profileThreshold, presetId]));
  }, []);
  function clearCriteriaNotice() {
    setCriteriaNotice(null);
  }
  function receive(data: Preferences) {
    setState(data);
    const active = data.search_profile;
    setEdited(active.variant_id ? { id: active.variant_id, name: active.name ?? "" } : null);
    loadDraft(active.profile ?? emptySearch, active.preset_id);
  }
  useLayoutEffect(() => {
    if (visible && (showNew || rename || replaceDraft || removing)) dialog.current?.showModal();
    else dialog.current?.close();
  }, [visible, showNew, rename, replaceDraft, removing]);
  function closeDialog() {
    setShowNew(false); setRename(null); setReplaceDraft(null); setRemoving(null); setSaveName("");
    nameIssues.show({});
  }
  function replaceIfConfirmed(operation: () => void) {
    if (dirty) setReplaceDraft(() => operation);
    else operation();
  }
  useEffect(() => {
    const controller = new AbortController();
    Promise.all([
      request<Preferences>("/search-settings", { signal: controller.signal }),
      request<{ items: SourceType[] }>("/source-types", {
        signal: controller.signal,
      }),
      request<SearchTemplates>("/search-presets", {
        signal: controller.signal,
      }),
    ])
      .then(([data, catalog, examples]) => {
        if (controller.signal.aborted) return;
        receive(data);
        setTypes(catalog.items);
        setPresets(examples);
        setError("");
      })
      .catch((failure) => {
        if (!controller.signal.aborted) setError(errorMessage(failure));
      });
    return () => controller.abort();
  }, [revision, loadDraft]);
  async function act(operation: () => Promise<void>) {
    if (busy) return;
    setBusy(true);
    setError("");
    setAccountConflict(false);
    issues.show({});
    nameIssues.show({});
    try {
      await operation();
    } catch (failure) {
      setAccountConflict(failure instanceof ApiError && failure.status === 409);
      if (nameIssues.capture(failure, ["name"], dialog.current)) return;
      const controls = Array.from(criteriaForm.current?.querySelectorAll<HTMLElement>("[data-field]") ?? []);
      if (issues.capture(failure, controls.map((item) => item.dataset.field ?? ""), criteriaForm.current)) {
        if (showNew) closeDialog();
      } else setError(errorMessage(failure));
    } finally {
      setBusy(false);
    }
  }
  function buildProfile() {
    const entries = fields.map(([field]) => [
      field, (terms[field] ?? "").split(",").map((value) => value.trim()).filter(Boolean),
    ] as const);
    const termIssues = entries.map(([key, values]) => {
      const max = key === "source_queries" || key === "skill_keywords" ? termLimits[key] : 40;
      const invalid = values.some((value) => [...value.normalize("NFKC")].length > 120 || /[\u0000-\u001f]/u.test(value));
      return [key, values.length > max ? `Максимум ${max} значений.`
        : invalid ? "Каждое значение: от 1 до 120 символов без управляющих знаков."
        : key === "role_keywords" && !values.length ? "Укажите хотя бы одну роль." : ""];
    });
    const availability = form.availability;
    const rejected = collect({
      ...Object.fromEntries(termIssues),
      ...Object.fromEntries(Object.entries(placeQueries.current).map(([key, value]) =>
        [key, value.trim() ? "Выберите локацию из подсказок." : ""])),
      workplace_types: form.workplace_types.length ? "" : "Выберите хотя бы один формат работы.",
      "availability.zone": availability ? zoneIssue(availability.zone) : "",
      "availability.start": availability && !availability.start ? "Укажите время в формате ЧЧ:ММ." : "",
      "availability.end": availability && !availability.end ? "Укажите время в формате ЧЧ:ММ."
        : availability?.start && availability.start === availability.end ? "Начало и конец доступности должны различаться." : "",
      min_cv_score: numberIssue(threshold, 1, 10),
    });
    setError("");
    clearCriteriaNotice();
    if (issues.show(rejected, criteriaForm.current)) return null;
    return { ...form, min_cv_score: Number(threshold), ...Object.fromEntries(entries) };
  }
  async function saveProfile(create = false) {
    if (!state) return;
    const profile = buildProfile();
    if (!profile) {
      if (create) closeDialog();
      return;
    }
    await act(async () => {
      const saved = await request<Preferences["search_profile"]>("/search-profile", {
        method: "PUT",
        body: {
          expected_version: state.search_profile.version,
          expected_editor_version: state.search_profile.editor_version ?? 0,
          variant_id: create ? null : edited?.id,
          name: create ? saveName.trim() || undefined : undefined,
          create,
          preset_id: appliedPreset,
          profile,
        },
      });
      setState({ ...state, search_profile: saved });
      if (saved.saved_variant_id) {
        setEdited({ id: saved.saved_variant_id, name: saved.saved_name ?? "" });
      }
      setBaseline(draft);
      setCriteriaNotice({ area: "save", message: t("Сохранено · {0}", saved.saved_name ?? edited?.name ?? saved.name ?? t("Профиль поиска")) });
      closeDialog();
      onChange?.();
    });
  }
  function editRevision(item: ProfileVersion) {
    replaceIfConfirmed(() => {
      const { require_remote: formerMode, ...rawProfile } = item.profile;
      const profile = item.editable_profile ?? rawProfile;
      loadDraft({
        ...emptySearch,
        ...profile,
        workplace_types: profile.workplace_types ?? (formerMode ? ["remote", "hybrid"] : ["remote", "hybrid", "on-site"]),
      }, item.preset_id);
      setEdited({ id: item.variant_id ?? String(item.version), name: item.name ?? t("Версия {0}", item.version) });
      clearCriteriaNotice();
      revealRoles();
    });
  }
  async function versionAction(item: ProfileVersion, action: VariantAction) {
    if (!state) return;
    await act(async () => {
      const saved = await request<Preferences["search_profile"]>(`/search-profile/history/${item.version}`, {
        method: "POST",
        body: {
          expected_editor_version: state.search_profile.editor_version ?? 0,
          action,
          name: action === "rename" ? saveName.trim() : undefined,
        },
      });
      const itemId = item.variant_id ?? String(item.version);
      if (edited?.id === itemId && action === "rename") setEdited({ id: itemId, name: saveName.trim() });
      if (edited?.id === itemId && action === "delete") {
        setEdited(saved.variant_id ? { id: saved.variant_id, name: saved.name ?? "" } : null);
        loadDraft(saved.profile ?? emptySearch, saved.preset_id);
      }
      setState({ ...state, search_profile: saved });
      setCriteriaNotice({ area: "save", message: action === "activate"
        ? t("Используется в поиске · {0}", item.name ?? t("Версия {0}", item.version))
        : t("Список версий обновлён.") });
      closeDialog();
      onChange?.();
    });
  }
  async function suggestLegacyPlaces() {
    const values = fields.slice(-4).flatMap(([field]) =>
      (terms[field] ?? "").split(",").map((value) => value.trim()).filter(Boolean),
    );
    await act(async () => {
      const query = new URLSearchParams([...new Set(values)].map((value) => ["value", value]));
      setLegacyChoices(await request(`/places/legacy?${query}`));
    });
  }
  function adoptLegacyPlaces() {
    if (!legacyChoices) return;
    const idsFor = (field: string, filter: (id: string) => boolean) =>
      (terms[field] ?? "").split(",").map((value) => legacyChoices[value.trim()])
        .filter((matches) => matches?.length === 1 && filter(matches[0].id))
        .map((matches) => matches[0].id);
    const office = (id: string) => id.startsWith("city:") || id.startsWith("country:");
    setForm({
      ...form,
      remote_place_ids: form.remote_place_ids ?? (form.workplace_types.includes("remote")
        ? idsFor("candidate_locations", (id) => id !== "region:world") : []),
      hybrid_place_ids: form.hybrid_place_ids ?? (form.workplace_types.includes("hybrid")
        ? idsFor("hybrid_locations", office) : []),
      office_place_ids: form.office_place_ids ?? [],
      preferred_place_ids: form.preferred_place_ids?.length ? form.preferred_place_ids : idsFor("allowed_locations", () => true),
      excluded_place_ids: form.excluded_place_ids?.length ? form.excluded_place_ids : idsFor("blocked_locations", () => true),
    });
    setCriteriaNotice({ area: "save", message: t("Проверьте подставленные локации перед сохранением. Место офиса выберите отдельно.") });
  }
  return (
    <section className="search-settings">
      <header className="page-heading">
        <div>
          <h1>
            {landing ? t("Настройки поиска") : page === "criteria"
              ? t("Критерии")
              : page === "sources"
                ? t("Источники")
                : t("Настройки поиска")}
          </h1>
          <p className="muted">{t("Ваши критерии и подключения. Значения в списках разделяйте запятыми.")}</p>
        </div>
      </header>
      <nav className="settings-sections" aria-label={t("Разделы поиска")}>
        <button
          className="button secondary"
          aria-pressed={page === "criteria"}
          onClick={() => choosePage("criteria")}
        >
          {t("Критерии")}
        </button>
        <button
          className="button secondary"
          aria-pressed={page === "sources"}
          onClick={() => choosePage("sources")}
        >
          {t("Источники")}
        </button>
        {!onSection && <button
          className="button secondary"
          aria-pressed={page === "all"}
          onClick={() => choosePage("all")}
        >
          {t("Все настройки поиска")}
        </button>}
      </nav>
      {error && !(showNew || rename || replaceDraft || removing) && (
        <Notice reveal={!!state && error}>
          {t(error)}
          {(!state || accountConflict) && <button
            className="text-button"
            onClick={() => {
              if (!accountConflict || !state) {
                replaceIfConfirmed(() => setRevision((value) => value + 1));
              } else {
                void act(async () => {
                  const latest = await request<Preferences>("/search-settings");
                  setState(latest);
                  setCriteriaNotice({ area: "save", message: t("Актуальный вариант загружен в историю. Черновик сохранён в форме.") });
                });
              }
            }}
          >
            {t("Загрузить актуальные настройки")}
          </button>}
        </Notice>
      )}
      <dialog ref={dialog} className="workspace-dialog" aria-labelledby={`${historyId}-confirmation`}
        onCancel={(event) => { event.preventDefault(); closeDialog(); }}>
        <form noValidate onSubmit={(event) => {
          event.preventDefault();
          if ((showNew || rename) && nameIssues.show(collect({
            name: textIssue(saveName, 120) || textIssue(saveName.trim(), 120, "Введите имя варианта."),
          }), dialog.current)) return;
          if (replaceDraft) { replaceDraft(); closeDialog(); }
          else if (rename) void versionAction(rename, "rename");
          else if (removing) void versionAction(removing, "delete");
          else void saveProfile(true);
        }}>
          <h2 id={`${historyId}-confirmation`}>{replaceDraft ? t("Заменить несохранённые поля?") : removing
            ? t("Удалить версию?") : rename ? t("Переименовать версию") : t("Новая версия поиска")}</h2>
          {removing && <p>{t("Критерии этой версии будут удалены. Завершённые запуски останутся в истории.")}</p>}
          {showNew && <p>{t("Создадим копию показанных критериев. Её можно отдельно выбрать для поиска.")}</p>}
          {(showNew || rename) && (
            <label>{t("Название версии")}<input aria-label={t("Название версии")} required value={saveName} {...nameIssues.props("name")}
              onChange={(event) => { setSaveName(event.target.value); nameIssues.clear("name"); }} />
              {nameIssues.message("name")}</label>
          )}
          {error && (showNew || rename || replaceDraft || removing) && <Notice reveal={error}>{t(error)}</Notice>}
          <div className="source-actions">
            <button className="button secondary" type="button" onClick={closeDialog}>{replaceDraft ? t("Оставить черновик") : t("Отмена")}</button>
            <button className="button primary" type="submit" disabled={busy}>{replaceDraft ? t("Заменить") : removing ? t("Удалить") : showNew ? t("Создать") : t("Сохранить")}</button>
          </div>
        </form>
      </dialog>
      {!state ? (
        <Loading text={t("Загружаем настройки поиска…")} />
      ) : (
        <>
          {!state.search_profile.configured && (
            <Notice tone="info">
              {t("Профиль поиска ещё не настроен. Заполните критерии вручную или примените шаблон, затем сохраните критерии и подключите источники.")}
            </Notice>
          )}
          {page !== "sources" && (
            <>
              <div className="version-heading">
                <div>
                  <h2>{edited?.name || state.search_profile.name || t("Версия {0}", 1)}</h2>
                  <p className="muted">{t("Версия — сохранённый набор критериев поиска.")}</p>
                  {state.search_profile.configured && <p id={`${historyId}-status`}>
                    {edited?.id === state.search_profile.variant_id
                      ? t("Эта версия используется в поиске")
                      : t("В поиске используется {0}", state.search_profile.name ?? t("другая версия"))}
                  </p>}
                </div>
                {state.search_profile.configured && (
                  <button className="button secondary" type="button" onClick={() => {
                    if (buildProfile()) setShowNew(true);
                  }}>{t("Создать версию")}</button>
                )}
              </div>
              <details
                className="profile-history"
                open={historyOpen}
                onToggle={(event) => setHistoryOpen(event.currentTarget.open)}
              >
                <summary aria-labelledby={historyId}>
                  <span className="profile-history-heading">
                    <strong id={historyId}>{t("Другие версии")}</strong>
                  </span>
                </summary>
                <div className="profile-history-content">
                  {historyOpen && (
                    <ProfileHistory key={state.search_profile.editor_version ?? state.search_profile.version}
                      onLoad={editRevision} onAction={(item, action) => {
                        if (action === "activate") void versionAction(item, action);
                        if (action === "rename") {
                          setSaveName(item.name ?? t("Версия {0}", item.version));
                          setRename(item);
                        }
                        if (action === "delete") setRemoving(item);
                      }}
                    />
                  )}
                </div>
              </details>
              <details className="settings-presets cv-criteria-disclosure" open={cvPreview} onToggle={(event) => setCvPreview(event.currentTarget.open)}>
                <summary>{t("Заполнить из CV")}</summary>
                <CvCriteriaPreview facts={cvFacts} templates={presets} draftSkills={terms.skill_keywords ?? ""} onProfile={onProfile}
                  onApply={(values) => {
                    setTerms((current) => ({ ...current, ...Object.fromEntries(
                      Object.entries(values).map(([field, value]) => [
                        field, [...new Set([current[field] ?? "", value].join(", ").split(",")
                          .map((term) => term.trim().toLowerCase()).filter(Boolean))].join(", "),
                      ]),
                    ) }));
                    setCvPreview(false);
                    setCriteriaNotice({ area: "cv", message: t("Критерии из CV добавлены в черновик. Проверьте их и сохраните.") });
                    revealRoles();
                  }} />
              </details>
              <fieldset className="settings-presets" aria-labelledby={`${historyId}-presets`} disabled={busy}>
                <h2 className="criteria-section-title" id={`${historyId}-presets`}>{t("Шаблоны поиска")}</h2>
                <p>{t("Шаблон подставляет названия ролей, запросы, направления, навыки и инструменты в текущий черновик. Чтобы записать изменения, нажмите «Сохранить» внизу.")}</p>
                <SettingsSelect label={t("Шаблон поиска")} hint={t("выберите профессию или направление")}
                  {...issues.props("preset")} value={preset} onChange={(event) => { setPresetChoice(event.target.value); issues.clear("preset"); }}>
                  <option value="">{t("Выберите шаблон")}</option>
                  {Object.keys(presets.items).map((id) => <option key={id} value={id}>{t(presets.labels?.[id] ?? id)}</option>)}
                </SettingsSelect>
                {issues.message("preset")}
                <button type="button" className="button secondary"
                  onClick={(event) => {
                    const example = presets.items[preset];
                    if (!example) {
                      issues.show({ preset: "Выберите шаблон поиска." }, event.currentTarget.closest("fieldset"));
                      return;
                    }
                    replaceIfConfirmed(() => {
                      setAppliedPreset(preset);
                      setPresetChoice(null);
                      setForm((current) => ({ ...current, qa_title_fallback: example.qa_title_fallback }));
                      setTerms((current) => ({
                        ...current,
                        role_keywords: example.role_keywords.join(", "),
                        source_queries: example.source_queries.join(", "),
                        focus_qa_keywords: example.focus_qa_keywords.join(", "),
                        skill_keywords: example.skill_keywords.join(", "),
                      }));
                      issues.show({});
                      setCriteriaNotice({ area: "preset", message: t("Шаблон применён к черновику · {0}", t(presets.labels?.[preset] ?? preset)) });
                    });
                  }}>
                  {t("Применить шаблон")}
                </button>
                {appliedPreset && activePreset && <p>{t("На основе шаблона «{0}»", t(presets.labels?.[appliedPreset] ?? appliedPreset))}{presetEdited ? t(" · изменён") : ""}</p>}
                <CriteriaNotice
                  message={criteriaNotice?.area === "preset" ? criteriaNotice.message : ""}
                  onDismiss={clearCriteriaNotice}
                />
              </fieldset>
              <form ref={criteriaForm} noValidate
                onKeyDown={(event) => {
                  if (event.key === "Enter" && !event.nativeEvent.isComposing && event.target instanceof HTMLInputElement
                    && ["text", "number", "time"].includes(event.target.type)) event.preventDefault();
                }}
                onSubmit={(event) => { event.preventDefault(); void saveProfile(); }}>
                <fieldset className="criteria-fields" aria-labelledby={`${historyId}-fields`} disabled={busy}>
                  <h2 className="criteria-section-title" id={`${historyId}-fields`}>{t("Критерии поиска")}</h2>
                  <p>{t("В редакторе ·")} {edited?.name ?? t("Новый вариант")}</p>
                  {criteriaNotice?.area === "cv" && <p role="status">{criteriaNotice.message}</p>}
                  {fields.filter(([field]) =>
                    !["source_queries", "candidate_locations", "hybrid_locations", "allowed_locations", "blocked_locations"].includes(field)
                  ).map(([field, label, hint]) => (
                    <CriteriaInput key={field} ref={field === "role_keywords" ? roleInput : undefined}
                      label={label} hint={hint} name={field} issue={fieldErrors[field]}
                      required={field === "role_keywords"} value={terms[field] ?? ""}
                      onChange={(event) => { setTerms({ ...terms, [field]: event.target.value }); issues.clear(field); }} />
                  ))}
                  <div className="criteria-geography">
                    <details>
                      <summary>{t("Дополнительные настройки")}</summary>
                      <CriteriaInput label={fields[1][1]} hint={fields[1][2]} name="source_queries" issue={fieldErrors.source_queries}
                        value={terms.source_queries ?? ""}
                        onChange={(event) => { setTerms({ ...terms, source_queries: event.target.value }); issues.clear("source_queries"); }} />
                    </details>
                    <fieldset className="criteria-location-group" aria-labelledby={`${historyId}-geography`}>
                      <h3 className="criteria-section-title" id={`${historyId}-geography`}>{t("География вакансии и рабочие часы")}</h3>
                      {geographicFields.map(([field, label, kinds]) => (
                        <PlacePicker key={`${field}-${placeRevision}`} label={label} kinds={kinds} values={form[field] ?? []}
                          field={field} issue={fieldErrors[field]}
                          onQueryChange={(query) => { placeQueries.current[field] = query; issues.clear(field); }}
                          onChange={(values) => {
                            issues.clear(field); issues.clear("excluded_place_ids");
                            setForm({ ...form, [field]: values });
                          }} />
                      ))}
                      {fields.slice(-4).some(([field]) => terms[field]) && (
                        <details>
                          <summary>{t("География из прежнего профиля · проверьте перед заменой")}</summary>
                          {fields.slice(-4).filter(([field]) => terms[field]).map(([field, label]) => (
                            <p key={field}>{t(label)} · {terms[field]}</p>
                          ))}
                          <button type="button" className="button secondary" onClick={() => void suggestLegacyPlaces()}>{t("Сверить прежние локации")}</button>
                          {legacyChoices && (
                            <>
                              <ul>{Object.entries(legacyChoices).map(([value, matches]) => (
                                <li key={value}>{value} · {matches.length === 1 ? placeOptionLabel(matches[0], locale) : t("Требует уточнения")}</li>
                              ))}</ul>
                              <button type="button" className="button secondary" onClick={adoptLegacyPlaces}>{t("Подставить распознанные локации")}</button>
                            </>
                          )}
                          <button type="button" className="button secondary" onClick={() => replaceIfConfirmed(() => {
                            setTerms({ ...terms, candidate_locations: "", hybrid_locations: "", allowed_locations: "", blocked_locations: "" });
                          })}>{t("Убрать прежние значения")}</button>
                        </details>
                      )}
                      <details open={form.availability ? true : undefined}>
                        <summary>{t("Часы доступности")}</summary>
                        <CriteriaInput label="Учитывать часы доступности" type="checkbox"
                          hint="сравниваем с обязательными часами работодателя" checked={!!form.availability}
                          onChange={(event) => setForm({ ...form, availability: event.target.checked
                            ? { zone: Intl.DateTimeFormat().resolvedOptions().timeZone, start: "09:00", end: "18:00" } : null })} />
                        {form.availability && (
                          <>
                            <CriteriaInput label="Часовой пояс" hint="например, Europe/Belgrade"
                              value={form.availability.zone} required name="availability.zone" issue={fieldErrors["availability.zone"]}
                              onChange={(event) => {
                                issues.clear("availability.zone");
                                if (form.availability) setForm({ ...form, availability: { ...form.availability, zone: event.target.value } });
                              }} />
                            <CriteriaInput label="Доступен с" hint="местное время" type="time" required
                              value={form.availability.start} name="availability.start" issue={fieldErrors["availability.start"]}
                              onChange={(event) => {
                                issues.clear("availability.start");
                                if (form.availability) setForm({ ...form, availability: { ...form.availability, start: event.target.value } });
                              }} />
                            <CriteriaInput label="Доступен до" hint="местное время" type="time" required
                              value={form.availability.end} name="availability.end" issue={fieldErrors["availability.end"]}
                              onChange={(event) => {
                                issues.clear("availability.end");
                                if (form.availability) setForm({ ...form, availability: { ...form.availability, end: event.target.value } });
                              }} />
                          </>
                        )}
                      </details>
                    </fieldset>
                  </div>
                  <fieldset className="criteria-workplace criteria-location-group" aria-labelledby={`${historyId}-workplace`} {...issues.props("workplace_types")} tabIndex={-1}>
                    <h3 className="criteria-section-title" id={`${historyId}-workplace`}>{t("Формат работы по локациям")}</h3>
                    {issues.message("workplace_types")}
                    <p className="muted">{t("Укажите места для нужных форматов. Выбор места включает формат. Например, удалённо из ЕС, а в офисе в Тбилиси.")}</p>
                    {usePreferredForRemote && (
                      <p className="muted" role="status">{t("Для удалённой работы проверяем страны найма по вашим предпочтениям. Если вы можете работать из других мест, укажите их ниже.")}</p>
                    )}
                    <div className="workplace-options">
                      {workplace.map(([mode, label, hint, field, placeLabel, kinds]) => {
                        const places = form[field] ?? [];
                        const enabled = form.workplace_types.includes(mode) || places.length > 0;
                        return (
                          <div className="workplace-option" key={mode}>
                            <CriteriaInput label={label} hint={hint} type="checkbox" checked={enabled}
                              onChange={(event) => {
                                const checked = event.target.checked;
                                issues.clear("workplace_types");
                                setForm({
                                  ...form,
                                  workplace_types: checked
                                    ? [...form.workplace_types, mode]
                                    : form.workplace_types.filter((value) => value !== mode),
                                  [field]: checked && mode === "remote" ? null : [],
                                });
                              }} />
                            <PlacePicker key={placeRevision} label={placeLabel} kinds={kinds} values={places}
                              field={field} issue={fieldErrors[field]}
                              onQueryChange={(query) => { placeQueries.current[field] = query; issues.clear(field); }}
                              onChange={(values) => {
                                issues.clear(field); issues.clear("workplace_types");
                                setForm({
                                  ...form,
                                  [field]: mode === "remote" && !values.length ? null : values,
                                  workplace_types: values.length && !form.workplace_types.includes(mode)
                                    ? [...form.workplace_types, mode] : form.workplace_types,
                                });
                              }} />
                          </div>
                        );
                      })}
                    </div>
                  </fieldset>
                  <p className="muted" id={`${historyId}-language`}>
                    {t("Рабочий язык")} <small className="field-hint">{t("(отметьте рабочие языки, которыми владеете. Без выбора язык не ограничивает поиск)")}</small>
                  </p>
                  <div className="working-language-choices" role="group" aria-labelledby={`${historyId}-language`}>
                    {workingLanguages.map(([language, label]) => (
                      <label className="checkbox-row" key={language}>
                        <input
                          type="checkbox"
                          checked={form.working_languages.includes(language)}
                          onChange={(event) =>
                            setForm({
                              ...form,
                              working_languages: event.target.checked
                                ? [...form.working_languages, language]
                                : form.working_languages.filter((value) => value !== language),
                            })
                          }
                        />
                        {t(label)}
                      </label>
                    ))}
                  </div>
                  {flags
                    .filter(
                      ([field]) =>
                        field !== "qa_title_fallback" ||
                        form.qa_title_fallback ||
                        preset === "qa" ||
                        /\bqa\b|тестиров/i.test(terms.role_keywords ?? ""),
                    )
                    .map(([field, label, hint]) => (
                      <CriteriaInput
                        key={field}
                        label={label}
                        hint={hint}
                        type="checkbox"
                        checked={form[field]}
                        onChange={(event) =>
                          setForm({ ...form, [field]: event.target.checked })
                        }
                      />
                    ))}
                  <CriteriaInput
                    label="Порог слабого совпадения с CV"
                    hint="от 1 до 10. Вакансии ниже порога остаются в выдаче с пометкой"
                    name="min_cv_score"
                    issue={fieldErrors.min_cv_score}
                    type="number"
                    min="1"
                    max="10"
                    required
                    value={threshold}
                    onChange={(event) => { setThreshold(event.target.value); issues.clear("min_cv_score"); }}
                  />
                  <div className="criteria-save-bar">
                    <CriteriaNotice
                      message={criteriaNotice?.area === "save" ? criteriaNotice.message : ""}
                      onDismiss={clearCriteriaNotice}
                    />
                    {dirty && <span className="criteria-dirty" role="status">{t("Есть несохранённые изменения")}</span>}
                    <div className="criteria-save-actions">
                      <button className="button primary" type="submit">{t("Сохранить")}</button>
                    </div>
                  </div>
                </fieldset>
              </form>
            </>
          )}
          {visible && page !== "criteria" && (
            <SearchSources sources={state.sources} types={types}
              onChange={(sources) => {
                setState((previous) => previous && { ...previous, sources });
                onChange?.();
              }} />
          )}
        </>
      )}
    </section>
  );
}
