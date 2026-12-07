import { useLayoutEffect, useRef, useState } from "react";
import { ApiError, errorMessage, request } from "./api";
import { useLocale } from "./locale";
import { collect, httpsIssue, invalidBoard, invalidTelegram, textIssue, useIssues } from "./formValidation";
import { formatCreatedAt, Notice } from "./components";
import { revealElement, useRevealOn, useRevealTarget } from "./revealElement";
import type { Preferences, Source } from "./SearchSettings";

export type SourceType = {
  kind: string;
  name: string;
  limitations: string;
  builtin?: boolean;
  recommended?: boolean;
  description?: string;
};
type Spec = { kind: string; config: Record<string, unknown>; enabled: boolean };
type ImportRow = { row: number; status: string; message: string; name?: string; spec?: Spec };
type SourceCheck = { status: string; items: number; reason: string | null; stale: boolean; checked_at: string; snapshot_date?: string };
type SourceMessage = { message: string; loading?: boolean; error?: boolean };

function SourceFeedback({ result }: { result?: SourceMessage }) {
  const { t } = useLocale();
  const target = useRevealOn<HTMLParagraphElement>(!result?.loading && (result?.message ?? ""));
  return <p ref={target} role={result?.error ? "alert" : "status"}>{result?.message && t(result.message)}</p>;
}
const aggregateKinds = ["remotive", "himalayas", "weworkremotely", "remote_com", "hirify", "design_feed"];
const designBoards = [
  ["UI/UX Jobs Board", "https://uiuxjobsboard.com/"],
  ["Design Jobs Board", "https://www.designjobsboard.com/"],
  ["Design Engineer Jobs", "https://designengineer.io/"],
  ["Dribbble Jobs", "https://dribbble.com/jobs"],
  ["DesignerJobs", "https://designerjobs.co/"],
  ["DesignX Jobs", "https://designx.community/jobs"],
  ["Uxcel Jobs", "https://app.uxcel.com/jobs"],
  ["UX Jobs Board", "https://www.uxjobsboard.com/"],
  ["Design Code Jobs", "https://designcodejobs.com/"],
  ["Woody Jobs", "https://www.woodyjobs.com/"],
  ["Authentic Jobs", "https://authenticjobs.com/"],
  ["WeLoveProduct", "https://weloveproduct.co/"],
  ["Wellfound", "https://wellfound.com/jobs"],
  ["EU Remote Jobs", "https://euremotejobs.com/"],
  ["Get on Board", "https://getonbrd.com/"],
  ["NoDesk", "https://nodesk.co/remote-jobs/"],
  ["Startup Jobs", "https://startup.jobs/"],
  ["TopStartups", "https://topstartups.io/jobs/"],
  ["JobFluent", "https://www.jobfluent.com/"],
  ["Work in Startups", "https://workinstartups.com/"],
  ["Working Nomads", "https://www.workingnomads.com/jobs"],
  ["Y Combinator Jobs", "https://www.ycombinator.com/jobs/"],
  ["Accel Job Board", "https://jobs.accel.com/jobs"],
  ["Khosla Ventures Job Board", "https://jobs.khoslaventures.com/jobs"],
];

export function SearchSources({
  sources,
  types,
  onChange,
}: {
  sources: Preferences["sources"];
  types: SourceType[];
  onChange: (sources: Preferences["sources"]) => void;
}) {
  const { t, locale } = useLocale();
  const [link, setLink] = useState("");
  const [preview, setPreview] = useState<Spec | null>(null);
  const [linkHint, setLinkHint] = useState("");
  const [sheet, setSheet] = useState("");
  const [csvFile, setCsvFile] = useState<File | null>(null);
  const [rows, setRows] = useState<ImportRow[] | null>(null);
  const [selection, setSelection] = useState<number[]>([]);
  const [message, setMessage] = useState("");
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  const [checks, setChecks] = useState<Record<string, SourceMessage>>({});
  const [action, setAction] = useState<"recommend" | "delete" | "edit" | "new" | null>(null);
  const [editing, setEditing] = useState<Source | null>(null);
  const [kind, setKind] = useState("greenhouse");
  const [token, setToken] = useState("");
  const [name, setName] = useState("");
  const [region, setRegion] = useState("global");
  const [tags, setTags] = useState("");
  const dialog = useRef<HTMLDialogElement>(null);
  const [connectButton, revealConnect] = useRevealTarget<HTMLButtonElement>(true);
  const [importStart, revealImport] = useRevealTarget<HTMLElement>();
  const messageTarget = useRevealOn<HTMLParagraphElement>(message);
  const linkIssues = useIssues();
  const importIssues = useIssues();
  const sourceIssues = useIssues();
  const isTelegram = kind === "telegram";
  const isDirectory = kind === "directory";
  const tokenKey = isTelegram ? "config.handle" : isDirectory ? "config.url" : "config.token";
  const tokenLabel = isTelegram ? t("Канал Telegram") : isDirectory ? t("Ссылка на каталог") : t("Идентификатор доски");
  const nameLabel = isDirectory ? t("Название каталога") : t("Название компании");
  useLayoutEffect(() => {
    if (action) dialog.current?.showModal();
    else dialog.current?.close();
  }, [action]);

  const builtins = types.filter((type) => type.builtin ?? aggregateKinds.includes(type.kind));
  const ownTypes = types.filter((type) => !(type.builtin ?? aggregateKinds.includes(type.kind)));
  const connected = (type: SourceType) => sources.items.find((source) => source.kind === type.kind);
  const recommended = builtins.filter((type) => type.recommended !== false && !connected(type));
  const specLabel = (spec: Spec) => t(types.find((type) => type.kind === spec.kind)?.name ?? spec.kind);
  async function perform(operation: () => Promise<void>, id?: string, fieldError?: (failure: unknown) => boolean) {
    if (busy) return;
    setBusy(true);
    setError("");
    setMessage("");
    try {
      await operation();
    } catch (failure) {
      const text = errorMessage(failure);
      if (id) setChecks((current) => ({ ...current, [id]: { message: text, error: true } }));
      else if (!fieldError?.(failure)) setError(text);
    } finally {
      setBusy(false);
    }
  }
  async function reload() {
    onChange(await request<Preferences["sources"]>("/sources"));
  }
  async function check(source: Source) {
    if (checks[source.id]?.loading) return;
    setChecks((current) => ({ ...current, [source.id]: { message: t("Проверяем…"), loading: true } }));
    let result: SourceMessage;
    try {
      const data = await request<SourceCheck>(`/sources/${source.id}/check`, {
        method: "POST", body: { expected_version: source.version },
      });
      const feedback = data.stale
        ? t("Настройки изменились во время проверки. Проверьте снова.")
        : data.snapshot_date ? t("Снимок ленты от {0}. Записей во всём снимке: {1}.", data.snapshot_date, data.items)
        : data.status === "ok" ? (source.kind === "directory"
          ? t("Каталог доступен. Карьерных ссылок: {0}.", data.items)
          : t("Источник доступен. Объявлений в пробном ответе: {0}.", data.items))
        : data.status === "empty" ? t("Источник ответил. Пробная выборка пуста.")
        : data.reason === "rate_limited" ? t("Источник ограничил запросы. Повторите позже.")
        : data.reason === "design_feed_stale" ? t("Лента не обновлялась больше трёх дней.")
        : data.reason === "redirect" ? t("Источник перенаправляет запрос. Автоматический переход запрещён.")
        : t("Не удалось проверить источник. Повторите позже.");
      result = { message: `${feedback} ${data.checked_at ? formatCreatedAt(data.checked_at, locale) : ""}`, error: !["ok", "empty"].includes(data.status) };
    } catch (failure) {
      result = { message: errorMessage(failure), error: true };
    }
    setChecks((current) => ({ ...current, [source.id]: result }));
  }
  function toggle(source: Source) {
    void perform(async () => {
      await request(`/sources/${source.id}`, {
        method: "PATCH", body: { expected_version: source.version, enabled: !source.enabled },
      });
      await reload();
    }, source.id);
  }
  function edit(source?: Source) {
    setError("");
    sourceIssues.show({});
    setEditing(source ?? null);
    setKind(source?.kind ?? ownTypes[0]?.kind ?? "greenhouse");
    setToken(String(source?.config.token ?? source?.config.handle ?? source?.config.url ?? ""));
    setName(String(source?.config.name ?? ""));
    setRegion(String(source?.config.region ?? "global"));
    setTags(Array.isArray(source?.config.tags) ? source.config.tags.join(", ") : "");
    setAction(source ? "edit" : "new");
  }
  async function changeSource() {
    const extra = tags.split(",").map((value) => value.trim()).filter(Boolean);
    const normalized = token.normalize("NFKC").trim();
    if (action === "new" || action === "edit") {
      const validToken = isTelegram ? /^@?[A-Za-z0-9_]{5,32}$/.test(normalized) : /^[A-Za-z0-9_-]{1,80}$/.test(normalized);
      const local = collect({
        kind: ownTypes.some((type) => type.kind === kind) ? "" : "Выберите поддерживаемый тип источника.",
        [tokenKey]: isDirectory ? httpsIssue(token.trim())
          : !normalized ? (isTelegram ? "Введите имя канала Telegram." : "Введите идентификатор доски.")
          : validToken ? "" : isTelegram ? invalidTelegram : invalidBoard,
        "config.name": !isTelegram && ([...name.normalize("NFKC").trim()].length > 120 || /[\u0000-\u001f]/u.test(name.trim()))
          ? t("{0}: максимум 120 символов без управляющих знаков.", nameLabel) : "",
        "config.tags": extra.length > 12 ? "Укажите не более 12 тегов."
          : extra.some((tag) => [...tag.normalize("NFKC")].length > 120 || /[\u0000-\u001f]/u.test(tag))
            ? "Каждый тег: от 1 до 120 символов без управляющих знаков." : "",
        "config.region": kind === "lever" && !["global", "eu"].includes(region) ? "Выберите регион источника из списка." : "",
      });
      setError("");
      if (sourceIssues.show(local, dialog.current)) return;
    }
    await perform(async () => {
      if (action === "recommend") {
        const result = await request<{ items: Source[] }>("/sources/recommended", { method: "POST" });
        setMessage(t("Подключено источников · {0}", result.items.length));
      } else if (action === "delete" && editing) {
        await request(`/sources/${editing.id}`, { method: "DELETE", body: { expected_version: editing.version } });
      } else {
        const config = isTelegram ? { handle: token, ...(extra.length ? { tags: extra } : {}) }
          : isDirectory ? { url: token.trim(), ...(name.trim() ? { name: name.trim() } : {}), tags: extra }
          : { token, name: name.trim() || token, region, tags: extra };
        if (editing) await request(`/sources/${editing.id}`, { method: "PATCH", body: { expected_version: editing.version, config } });
        else await request("/sources", { method: "POST", body: { kind, config } });
      }
      await reload();
      if (action === "new" || action === "edit") setMessage(t("Источник сохранён."));
      if (action === "delete") setMessage(t("Источник удалён."));
      setAction(null);
    }, undefined, (failure) => sourceIssues.capture(
      failure, ["kind", tokenKey, "config.name", "config.region", "config.tags"], dialog.current,
    ));
  }
  const renderCheck = (source: Source) => (
    <>
      <button className="button secondary" type="button" disabled={!source.valid || checks[source.id]?.loading}
        aria-label={t("Проверить {0}", source.name)} onClick={() => void check(source)}>
        {checks[source.id]?.loading ? t("Проверяем…") : t("Проверить")}
      </button>
      <SourceFeedback result={checks[source.id]} />
    </>
  );
  function revealBuiltin(kind: string) {
    revealElement(document.getElementById(`source-${kind}`), true);
  }
  const personalSources = sources.items.filter((source) => !(source.builtin ?? aggregateKinds.includes(source.kind)));
  return (
    <section className="source-workspace" aria-label={t("Источники")}>
      <p>{t("Источник — сайт вакансий, карьерная доска компании или публичный канал, откуда сервис берёт объявления.")}</p>
      <a className="source-jump" href="#personal-sources">{t("К моим источникам")}</a>
      <h2>{t("Встроенные")}</h2>
      {recommended.length > 0 && (
        <button type="button" className="button secondary" onClick={() => setAction("recommend")}>{t("Подключить рекомендованный набор")}</button>
      )}
      <ul className="source-list">
        {builtins.map((type) => {
          const source = connected(type);
          return (
            <li id={`source-${type.kind}`} key={type.kind} tabIndex={-1}>
              <h3>{t(type.name)}</h3>
              <p>{t(type.description ?? type.limitations)}</p>
              <p className="status-badge" data-state={source?.enabled ? "active" : "disabled"}>
                {source ? source.enabled ? t("Включён") : t("Выключен") : t("Ещё не подключён")}
              </p>
              <div className="source-actions">
                <button type="button" className="button secondary" disabled={busy}
                  aria-label={`${source?.enabled ? t("Выключить") : t("Включить")} ${t(type.name)}`}
                  onClick={() => source ? toggle(source) : void perform(async () => {
                    await request("/sources", { method: "POST", body: { kind: type.kind } });
                    await reload();
                  }, type.kind)}>
                  {source?.enabled ? t("Выключить") : t("Включить")}
                </button>
                {source ? renderCheck(source) : <SourceFeedback result={checks[type.kind]} />}
              </div>
            </li>
          );
        })}
      </ul>
      <h2 id="personal-sources" tabIndex={-1}>{t("Мои источники")}</h2>
      {!personalSources.length && <p>{t("Источники пока не добавлены.")}</p>}
      <p>{t("Кнопка «Проверить» запрашивает пробный ответ и показывает доступность площадки.")}</p>
      <ul className="source-list">
        {personalSources.map((source) => (
          <li key={source.id}>
            <h3>{source.name}</h3>
            <p>{t(source.limitations)}</p>
            {!source.valid && <Notice>{t("Исправьте параметры подключения.")}</Notice>}
            <div className="source-actions">
              <button className="button secondary" type="button" disabled={busy} onClick={() => toggle(source)}
                aria-label={`${source.enabled ? t("Выключить") : t("Включить")} ${source.name}`}>{source.enabled ? t("Выключить") : t("Включить")}</button>
              <button className="button secondary" type="button" onClick={() => edit(source)} aria-label={t("Изменить {0}", source.name)}>{t("Изменить")}</button>
              {renderCheck(source)}
              <button className="button secondary" type="button" onClick={() => { setEditing(source); setAction("delete"); }}
                aria-label={t("Удалить {0}", source.name)}>{t("Удалить")}</button>
            </div>
          </li>
        ))}
      </ul>
      <div className="source-connect">
        <p>{t("Поддерживаются публичные каталоги Google Sheets, Airtable и Buildin.")}</p>
        <form noValidate className="inline-form-fields" onSubmit={(event) => {
          event.preventDefault();
          const form = event.currentTarget;
          const url = link.trim();
          setError("");
          setLinkHint("");
          const issue = url.startsWith("@") ? textIssue(url, 2048) : httpsIssue(url);
          if (linkIssues.show(collect({ url: issue }), form)) return;
          void perform(async () => {
            let data;
            try {
              data = await request<{ spec: Spec; existing: Source | null }>("/sources/resolve", {
              method: "POST", body: { url: link.trim() },
            });
            } catch (failure) {
              if (!(failure instanceof ApiError) || failure.status !== 422) throw failure;
              const hasFieldIssue = linkIssues.capture(failure, ["url"], form);
              const hint = t("Проверьте, что ссылка открывается без входа. Для списка компаний можно загрузить CSV ниже.");
              if (hasFieldIssue) setLinkHint(hint);
              else setError(`${t(errorMessage(failure))} ${hint}`);
              return;
            }
            if (aggregateKinds.includes(data.spec.kind)) {
              setPreview(null);
              revealBuiltin(data.spec.kind);
            } else if (data.existing) {
              setPreview(null);
              setMessage(t("Уже подключён · {0}", data.existing.name));
            } else {
              setPreview(data.spec);
              revealConnect();
            }
          }, undefined, (failure) => linkIssues.capture(failure, ["url"], form));
        }}>
          <label>{t("Добавить по ссылке")}<input aria-label={t("Добавить по ссылке")} required value={link} {...linkIssues.props("url")}
            onChange={(event) => { setLink(event.target.value); setPreview(null); linkIssues.clear("url"); }} />
            {linkIssues.message("url")}</label>
          <button type="submit" className="button secondary" disabled={busy}>{t("Определить источник")}</button>
        </form>
        {linkHint && <p role="status">{linkHint}</p>}
        {preview && (
          <div>
            <p className="source-link-preview">{[
              specLabel(preview), preview.config.token ?? preview.config.handle ?? preview.config.url,
            ].filter(Boolean).join(" · ")}</p>
            <button ref={connectButton} type="button" className="button primary" disabled={busy} onClick={() => void perform(async () => {
              await request("/sources", { method: "POST", body: preview });
              await reload();
              setPreview(null);
              setLink("");
              setMessage(t("Источник подключён."));
            })}>{t("Подключить источник")}</button>
          </div>
        )}
        <button type="button" className="text-button" onClick={() => edit()}>{t("Указать параметры вручную")}</button>
      </div>
      <details className="source-import">
        <summary>{t("Импортировать компании и источники")}</summary>
        <p>{t("CSV до 256 КБ и 100 строк. Колонки «Компания», «Ссылка» и необязательные «Теги».")}</p>
        <form noValidate onSubmit={(event) => {
          event.preventDefault();
          const form = event.currentTarget;
          setError("");
          setRows(null);
          const file = csvFile;
          const url = sheet.trim();
          const local = file ? collect({ file: !/\.csv$/i.test(file.name) ? "Выберите файл CSV."
            : !file.size ? "Файл CSV пуст."
            : file.size > 256 * 1024 ? "Максимальный размер CSV — 256 КБ." : "" })
            : collect(url ? { url: httpsIssue(url) } : { file: "Выберите файл CSV или вставьте ссылку на каталог." });
          if (importIssues.show(local, form)) return;
          void perform(async () => {
            let data: { items: ImportRow[] };
            if (csvFile) {
              const body = new FormData();
              body.append("file", csvFile);
              data = await request("/sources/import/file", { method: "POST", body });
            } else {
              data = await request("/sources/import/link", { method: "POST", body: { url: sheet.trim() } });
            }
            setRows(data.items);
            setSelection(data.items.filter((row) => row.status === "new").map((row) => row.row));
            revealImport();
          }, undefined, (failure) => importIssues.capture(failure, ["file", "url"], form));
        }}>
          <label>{t("Файл CSV")}<input aria-label={t("Файл CSV")} type="file" accept=".csv,text/csv" {...importIssues.props("file")}
            onChange={(event) => { setCsvFile(event.target.files?.[0] ?? null); importIssues.show({}); setRows(null); }} />
            {importIssues.message("file")}</label>
          <label>{t("Или публичная ссылка на таблицу или каталог")}<input aria-label={t("Или публичная ссылка на таблицу или каталог")} type="url" value={sheet} {...importIssues.props("url")}
            onChange={(event) => { setSheet(event.target.value); importIssues.show({}); setRows(null); }} disabled={!!csvFile} />
            {importIssues.message("url")}</label>
          <button type="submit" className="button secondary" disabled={busy}>{t("Предпросмотр импорта")}</button>
        </form>
        {rows && (
          <>
            {rows.length ? (
              <ul aria-label={t("Строки импорта")}>
                {rows.map((row, index) => (
                  <li key={row.row} ref={index === 0 ? (element) => { importStart.current = element; } : undefined}>
                    <label className="checkbox-row">
                      <input type="checkbox" disabled={row.status !== "new"}
                        checked={selection.includes(row.row)}
                        onChange={(event) => {
                          importIssues.clear("items");
                          setSelection(event.target.checked ? [...selection, row.row] : selection.filter((item) => item !== row.row));
                        }} />
                      {t("Строка")} {row.row} · {row.name ? `${row.name} · ` : ""}{row.message && t(row.message)}
                    </label>
                  </li>
                ))}
              </ul>
            ) : <p ref={(element) => { importStart.current = element; }}>{t("В CSV нет строк для импорта.")}</p>}
            {importIssues.message("items")}
            <button type="button" className="button primary" disabled={busy} {...importIssues.props("items")}
              onClick={(event) => {
                const panel = event.currentTarget.closest("details");
                if (importIssues.show(collect({ items: selection.length ? "" : "Выберите хотя бы одну строку для импорта." }), panel)) return;
                void perform(async () => {
                const result = await request<{ items: Source[] }>("/sources/import", {
                  method: "POST",
                  body: { items: rows.filter((row) => selection.includes(row.row)).map((row) => row.spec) },
                });
                await reload();
                setRows(null);
                setMessage(t("Добавлено источников · {0}", result.items.length));
                }, undefined, (failure) => importIssues.capture(failure, ["items"], panel));
              }}>{t("Добавить выбранные")}</button>
          </>
        )}
      </details>
      <details>
        <summary>{t("Площадки для ручного поиска")}</summary>
        <p>{t("Доски из справочника Job Finder. Некоторые площадки могут попросить войти в аккаунт.")}</p>
        <ul>{designBoards.map(([label, url]) => (
          <li key={url}><a href={url} target="_blank" rel="noreferrer">{label}</a></li>
        ))}</ul>
      </details>
      <p ref={messageTarget} role="status">{message}</p>
      {error && !action && <Notice reveal={error}>{t(error)}</Notice>}
      <dialog ref={dialog} className="workspace-dialog" aria-labelledby="source-dialog-title" onCancel={(event) => { event.preventDefault(); setAction(null); }}>
        <form noValidate onSubmit={(event) => { event.preventDefault(); void changeSource(); }}>
          <h2 id="source-dialog-title">{action === "recommend" ? t("Рекомендованные источники")
            : action === "delete" ? t("Удалить {0}?", editing?.name) : action === "new" ? t("Добавить подключение") : t("Изменить подключение")}</h2>
          {action === "recommend" && <ul>{recommended.map((type) => <li key={type.kind}>{t(type.name)}</li>)}</ul>}
          {(action === "new" || action === "edit") && (
            <>
              <label>{t("Тип источника")}<select aria-label={t("Тип источника")} value={kind} {...sourceIssues.props("kind")} disabled={action === "edit"}
                onChange={(event) => { setKind(event.target.value); setRegion("global"); sourceIssues.show({}); }}>
                {ownTypes.map((type) => <option key={type.kind} value={type.kind}>{t(type.name)}</option>)}
              </select>{sourceIssues.message("kind")}</label>
              <label>{tokenLabel}
                <input aria-label={tokenLabel} required value={token} {...sourceIssues.props(tokenKey)}
                  onChange={(event) => { setToken(event.target.value); sourceIssues.clear(tokenKey); }} />
                {sourceIssues.message(tokenKey)}</label>
              {!isTelegram && <label>{nameLabel}<input aria-label={nameLabel} value={name} {...sourceIssues.props("config.name")}
                onChange={(event) => { setName(event.target.value); sourceIssues.clear("config.name"); }} />
                {sourceIssues.message("config.name")}</label>}
              {kind === "lever" && <label>{t("Регион")}<select aria-label={t("Регион")} value={region} {...sourceIssues.props("config.region")}
                onChange={(event) => { setRegion(event.target.value); sourceIssues.clear("config.region"); }}>
                <option value="global">{t("Глобальный")}</option><option value="eu">{t("Европейский")}</option>
              </select>{sourceIssues.message("config.region")}</label>}
              <label>{t("Теги через запятую")}<input aria-label={t("Теги через запятую")} value={tags} {...sourceIssues.props("config.tags")}
                onChange={(event) => { setTags(event.target.value); sourceIssues.clear("config.tags"); }} />
                {sourceIssues.message("config.tags")}</label>
            </>
          )}
          {error && <Notice reveal={error}>{t(error)}</Notice>}
          <div className="source-actions">
            <button className="button secondary" type="button" onClick={() => { setError(""); setAction(null); }}>{t("Отмена")}</button>
            <button className="button primary" type="submit" disabled={busy}>{action === "delete" ? t("Удалить") : action === "recommend" ? t("Подключить") : t("Сохранить")}</button>
          </div>
        </form>
      </dialog>
    </section>
  );
}
