import { useLocale } from "./locale";
import { useEffect, useRef, useState } from "react";
import { errorMessage, forgetOperation, operationKey, request } from "./api";
import { collect, httpsIssue, textIssue, useIssues } from "./formValidation";
import { Notice } from "./components";
import { useRevealTarget } from "./revealElement";
import type { Job, PostingStatus } from "./types";

const empty = { title: "", company: "", location: "", url: "", description: "" };
type ManualContent = typeof empty;

export function ManualJob({
  job,
  onSave,
  onClose,
}: {
  job?: Job;
  onSave: (id: string, existing: boolean) => void;
  onClose: () => void;
}) {
  const { t } = useLocale();
  const dialog = useRef<HTMLDialogElement>(null);
  const operations = useRef(new Map<string, string>());
  const previewedUrl = useRef(job?.url ?? "");
  const [data, setData] = useState<ManualContent>(() => job ? {
    title: job.title, company: job.company, location: job.location,
    url: job.url, description: job.description,
  } : empty);
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");
  const issues = useIssues();
  const [titleInput, revealTitle] = useRevealTarget<HTMLInputElement>(true);
  const [pastedInput, revealPaste] = useRevealTarget<HTMLTextAreaElement>(true);
  const [showFields, setShowFields] = useState(!!job);
  const [pasting, setPasting] = useState(false);
  const [pasted, setPasted] = useState("");
  const [busy, setBusy] = useState<"preview" | "save" | null>(null);
  useEffect(() => {
    dialog.current?.showModal();
  }, []);
  function change(field: keyof ManualContent, value: string) {
    setData({ ...data, [field]: value });
    issues.clear(field);
    if (field === "url") setNotice("");
  }
  async function preview(text?: string) {
    if (busy) return;
    setError("");
    setNotice("");
    const requestedUrl = data.url.trim();
    const urlIssue = text && !requestedUrl ? "" : httpsIssue(requestedUrl);
    if (issues.show(collect({ url: urlIssue }), dialog.current)) return;
    setBusy("preview");
    try {
      const result = await request<{ posting: PostingStatus | null; job: ManualContent | null }>("/manual-jobs/preview", {
        method: "POST", body: { url: requestedUrl, ...(text ? { text } : {}) },
      });
      if (result.job) {
        const { title, company, location, url, description } = result.job;
        const replaced = !text && previewedUrl.current && requestedUrl !== previewedUrl.current;
        setData(replaced ? { title, company, location, url, description } : {
          title: data.title || title, company: data.company || company,
          location: data.location || location, url: url || data.url,
          description: text ? description : data.description || description,
        });
        if (!text) previewedUrl.current = url || requestedUrl;
        setShowFields(true);
        setPasting(false);
        setNotice(description ? t("Проверьте данные объявления перед сохранением.") : t("Добавьте недостающее описание."));
        revealTitle();
      } else {
        setNotice(t("{0} Вставьте текст вакансии.", t(result.posting?.evidence ?? "Объявление недоступно.")));
        setPasting(true);
        revealPaste();
      }
    } catch (failure) {
      if (!issues.capture(failure, ["url"], dialog.current)) setError(errorMessage(failure));
    } finally {
      setBusy(null);
    }
  }
  async function save() {
    if (busy) return;
    setError("");
    const local = collect({
      url: textIssue(data.url, 2048) || (data.url.trim() ? httpsIssue(data.url.trim()) : ""),
      title: textIssue(data.title, 240) || textIssue(data.title.trim(), 240, "Введите название вакансии."),
      company: textIssue(data.company, 240) || textIssue(data.company.trim(), 240, "Введите название компании."),
      location: textIssue(data.location, 240),
      description: textIssue(data.description, 60000) || textIssue(data.description.trim(), 60000, "Введите описание вакансии.", 40),
    });
    if (issues.show(local, dialog.current)) return;
    setBusy("save");
    const key = JSON.stringify(data);
    try {
      if (job?.manual_version) {
        await request(`/manual-jobs/${encodeURIComponent(job.id)}`, {
          method: "PATCH", body: { ...data, expected_version: job.manual_version },
        });
        onSave(job.id, false);
      } else {
        const result = await request<{ id: string; existing: boolean }>("/manual-jobs", {
          method: "POST", body: { ...data, request_id: operationKey(operations.current, key) },
        });
        forgetOperation(operations.current, key);
        onSave(result.id, result.existing);
      }
    } catch (failure) {
      forgetOperation(operations.current, key, failure);
      if (!issues.capture(failure, Object.keys(data), dialog.current)) setError(errorMessage(failure));
    } finally {
      setBusy(null);
    }
  }
  return (
    <dialog ref={dialog} className="workspace-dialog manual-job-dialog" aria-labelledby="manual-job-title"
      onCancel={(event) => { event.preventDefault(); if (!busy) onClose(); }}>
      <form noValidate onSubmit={(event) => { event.preventDefault(); void (showFields ? save() : preview()); }}>
        <h2 id="manual-job-title">{job ? t("Изменить вакансию") : t("Добавить вакансию")}</h2>
        <div className="inline-form-fields">
          <label>{t("Ссылка на вакансию")}<input type="url" aria-label={t("Ссылка на вакансию")} {...issues.props("url")} value={data.url}
            onChange={(event) => change("url", event.target.value)} />{issues.message("url")}</label>
          <button type="button" className="button secondary" disabled={!!busy}
            onClick={() => void preview()}>{busy === "preview" ? t("Получаем объявление…") : t("Получить предпросмотр")}</button>
        </div>
        <p role="status">{notice}</p>
        {!showFields && !pasting && <button type="button" className="text-button" onClick={() => {
          setPasting(true);
          revealPaste();
        }}>
          {t("Вставить текст вакансии")}
        </button>}
        {pasting && <div>
          <label>{t("Текст вакансии")}<textarea ref={pastedInput} maxLength={60000} rows={7} value={pasted}
            onChange={(event) => setPasted(event.target.value)} /></label>
          <button type="button" className="button secondary" disabled={!!busy || !pasted.trim()}
            onClick={() => void preview(pasted)}>{t("Извлечь данные из текста")}</button>
          <button type="button" className="text-button" onClick={() => {
            setShowFields(true);
            setPasting(false);
            setData({ ...data, description: pasted || data.description });
            revealTitle();
          }}>{t("Заполнить вручную")}</button>
        </div>}
        {showFields && <>
        <label>{t("Название вакансии")}<input ref={titleInput} required aria-label={t("Название вакансии")} {...issues.props("title")} value={data.title}
          onChange={(event) => change("title", event.target.value)} />{issues.message("title")}</label>
        <div className="manual-job-fields">
          <label>{t("Компания")}<input required aria-label={t("Компания")} {...issues.props("company")} value={data.company}
            onChange={(event) => change("company", event.target.value)} />{issues.message("company")}</label>
          <label>{t("Локация")}<input aria-label={t("Локация")} {...issues.props("location")} value={data.location}
            onChange={(event) => change("location", event.target.value)} />{issues.message("location")}</label>
        </div>
        <label>{t("Описание вакансии")}<textarea required minLength={40} rows={7}
          aria-label={t("Описание вакансии")} {...issues.props("description")} value={data.description} onChange={(event) => change("description", event.target.value)} />{issues.message("description")}</label>
        </>}
        {error && <Notice reveal={error}>{t(error)}</Notice>}
        <div className="source-actions">
          <button type="button" className="button secondary" disabled={!!busy} onClick={onClose}>{t("Отмена")}</button>
          {showFields && <button type="submit" className="button primary" disabled={!!busy}>{t("Сохранить вакансию")}</button>}
        </div>
      </form>
    </dialog>
  );
}
