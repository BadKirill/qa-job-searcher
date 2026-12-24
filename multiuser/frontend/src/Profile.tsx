import { useLocale } from "./locale";
import { collect, textIssue, useIssues } from "./formValidation";
import { useRef, useState } from "react";
import { ApiError, errorMessage, request, requestId } from "./api";
import { Chat } from "./Chat";
import { Icon, Notice } from "./components";
import { revealElement, useRevealOn, useRevealTarget } from "./revealElement";
import {
  editedFactSource,
  PdfFactSource,
  PdfReference,
  type PdfSelection,
} from "./PdfReference";
import type { Profile as ProfileData, Template } from "./types";

export function Profile({
  profile,
  revision,
  onChange,
}: {
  profile: ProfileData;
  revision: number;
  onChange: () => void;
}) {
  const { t } = useLocale();
  const input = useRef<HTMLInputElement>(null);
  const sidePanel = useRef<HTMLDivElement>(null);
  const [draft, setDraft] = useState<Template | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const issues = useIssues();
  const uploadButton = useRevealOn<HTMLButtonElement>(issues.fields.file ?? "", true);
  const [editorHeading, revealEditor] = useRevealTarget<HTMLHeadingElement>(true);
  const [newFact, revealFact] = useRevealTarget<HTMLTextAreaElement>(true);
  const [saveFeedback, revealSave] = useRevealTarget<HTMLDivElement>();
  const editor = useRef<HTMLElement>(null);
  const [notice, setNotice] = useState("");
  const [confirmed, setConfirmed] = useState(false);
  const [expectedVersion, setExpectedVersion] = useState<string | null>(null);
  const [selectedSource, setSelectedSource] = useState<PdfSelection | null>(
    null,
  );

  function openDraft(value: Template) {
    setDraft(structuredClone(value));
    setExpectedVersion(profile.active?.version ?? null);
    setConfirmed(false);
    setError("");
    setNotice("");
    setSelectedSource(null);
    issues.show({});
    revealEditor();
  }
  async function upload(file?: File) {
    if (!file) return;
    if (input.current) input.current.value = "";
    setError("");
    setNotice("");
    const problem = !/\.(pdf|docx)$/i.test(file.name) ? "Выберите файл PDF или DOCX."
      : !file.size ? "Файл пуст. Выберите PDF или DOCX с текстом."
      : file.size > 10 * 1024 * 1024 ? "Максимальный размер шаблона — 10 МБ." : "";
    if (issues.show(collect({ file: problem }))) return;
    const body = new FormData();
    body.append("file", file);
    setBusy(true);
    try {
      openDraft(
        await request<Template>("/template-drafts", { method: "POST", body }),
      );
      onChange();
    } catch (failure) {
      if (!issues.capture(failure, ["file"])) {
        if (failure instanceof ApiError && failure.status === 413) issues.show({ file: errorMessage(failure) });
        else setError(errorMessage(failure));
      }
    } finally {
      setBusy(false);
      if (input.current) input.current.value = "";
    }
  }
  async function save(activate: boolean) {
    if (!draft || busy) return;
    setError("");
    setNotice("");
    const factFields = draft.facts.map((_, index) => `facts.${index}.text`);
    const local = collect({
      facts: draft.facts.length === 0 ? "Добавьте хотя бы один факт." : "",
      ...Object.fromEntries(draft.facts.map((fact, index) =>
        [factFields[index], textIssue(fact.text, 6000) || textIssue(fact.text.trim(), 6000, "Введите факт или удалите строку.")])),
      instructions: textIssue(draft.instructions, 6000),
      confirmed: activate && !confirmed ? "Подтвердите достоверность фактов." : "",
    });
    if (issues.show(local, editor.current)) return;
    setBusy(true);
    try {
      const saved = await request<Template>(
        `/template-drafts/${encodeURIComponent(draft.id)}`,
        {
          method: "PATCH",
          body: { facts: draft.facts, instructions: draft.instructions },
        },
      );
      setDraft(saved);
      if (activate) {
        await request(
          `/template-drafts/${encodeURIComponent(draft.id)}/activate`,
          {
            method: "POST",
            body: { expected_version: expectedVersion, confirmed: true },
          },
        );
        setDraft(null);
        setNotice(
          t("Эталон сохранён. Он будет использоваться для новых документов."),
        );
      } else {
        setNotice(
          t("Черновик сохранён. Подтвердите факты, чтобы сделать его эталоном."),
        );
      }
      revealSave();
      onChange();
    } catch (failure) {
      if (!issues.capture(failure, [...factFields, "facts", "instructions", "confirmed"], editor.current))
        setError(errorMessage(failure));
    } finally {
      setBusy(false);
    }
  }
  async function reparse(template: Template) {
    if (busy) return;
    setBusy(true);
    setError("");
    setNotice("");
    try {
      const fresh = await request<Template>(
        `/templates/${encodeURIComponent(template.id)}/reparse`,
        { method: "POST", body: {} },
      );
      openDraft(fresh);
      setNotice(
        t("PDF прочитан заново. Сверьте факты с оригиналом и подтвердите их повторно. Активный эталон не изменён."),
      );
      onChange();
    } catch (failure) {
      setError(errorMessage(failure));
    } finally {
      setBusy(false);
    }
  }
  function changeFact(index: number, text: string) {
    issues.clear(`facts.${index}.text`);
    setDraft(
      (current) =>
        current && {
          ...current,
          facts: current.facts.map((fact, position) =>
            position === index
              ? { ...fact, text, source: editedFactSource(fact.source) }
              : fact,
          ),
        },
    );
    setConfirmed(false);
  }
  function selectFactSource(page: number, block: number) {
    setSelectedSource((current) => ({
      page,
      block,
      sequence: (current?.sequence ?? 0) + 1,
    }));
    if (sidePanel.current) {
      sidePanel.current.scrollTop = 0;
      revealElement(sidePanel.current);
    }
  }

  return (
    <div className="profile-page">
      <div className="page-heading">
        <div>
          <h1>{t("Эталон CV")}</h1>
          <p className="muted">
            {t("Проверьте факты из резюме и задайте правила для откликов.")}
          </p>
        </div>
      </div>
      {error && <Notice reveal={error}>{t(error)}</Notice>}
      {notice && (
        <div ref={saveFeedback}>
          <Notice tone="success" onClose={() => setNotice("")}>{t(notice)}</Notice>
        </div>
      )}
      <input
        ref={input}
        type="file"
        accept=".pdf,.docx"
        className="sr-only"
        aria-label={t("Файл эталонного CV")}
        {...issues.props("file")}
        onChange={(event) => void upload(event.target.files?.[0])}
      />
      <section className="template-summary">
        <div className="template-symbol">
          <Icon name="file" size={32} />
        </div>
        <div className="template-summary-text">
          <h2>
            {profile.active
              ? profile.active.filename
              : t("Загрузите резюме")}
          </h2>
          <p className="muted">
            {profile.active
              ? t("{0} подтверждённых фактов", profile.active.facts.length)
              : t("Загрузите CV и проверьте извлечённые факты. Мы сохраним их как основу для ваших документов.")}
          </p>
          {profile.active && (
            <span className="badge badge-active">
              <Icon name="check" size={13} />
              {t("Активный эталон")}
            </span>
          )}
          <details className="template-format-note muted">
            <summary>{t("Как переносится оформление CV")}</summary>
            <p>{t("Приложение переносит шрифт, поля и размер страницы одноколоночного CV. Страницы исходного PDF доступны для визуального сравнения. Сложные таблицы, колонки и фотографии могут отличаться в готовом документе.")}</p>
          </details>
          <p className="muted">{t("CV всегда на английском. Сопроводительное письмо — на языке вакансии.")}</p>
        </div>
        <div className="template-actions">
        <button
          ref={uploadButton}
          className="button primary"
          onClick={() => input.current?.click()}
          {...issues.props("file")}
          disabled={busy}
        >
          <Icon name={profile.active ? "refresh" : "plus"} />
          {busy
            ? t("Обрабатываем файл…")
            : profile.active
              ? t("Изменить эталонный шаблон")
              : t("Задать эталонный шаблон")}
        </button>
        <small>{t("PDF или DOCX, до 10 МБ")}</small>
        {issues.message("file")}
      </div>
      </section>
      {!draft && profile.active && /\.pdf$/i.test(profile.active.filename) && (
        <PdfReference
          key={profile.active.id}
          template={profile.active}
          busy={busy}
          onReparse={() => void reparse(profile.active!)}
        />
      )}
      {!draft && profile.drafts.length > 0 && (
        <section className="draft-list">
          <h3>{t("Незавершённые черновики")}</h3>
          {profile.drafts.map((item) => (
            <button
              className="draft-item"
              key={item.id}
              onClick={() => openDraft(item)}
            >
              <Icon name="file" />
              <span>{item.filename}</span>
              <span className="muted">
                {t("Продолжить")} <span aria-hidden="true">→</span>
              </span>
            </button>
          ))}
        </section>
      )}
      {draft ? (
        <div className="profile-editor">
          <section className="facts-editor" ref={editor}>
            <header>
              <div>
                <h2 ref={editorHeading} tabIndex={-1}>{t("Факты из вашего CV")}</h2>
              </div>
              <button
                className="icon-button"
                aria-label={t("Закрыть черновик")}
                onClick={() => {
                  setDraft(null);
                  setError("");
                  setNotice("");
                }}
                disabled={busy}
              >
                <Icon name="close" />
              </button>
            </header>
            <p className="muted">
              {draft.ocr
                ? t("Текст распознан с изображений страниц. Сверьте с оригиналом имена, контакты, даты и навыки. Исправьте ошибки перед подтверждением.")
                : t("Исправьте неточности и удалите лишнее. Только подтверждённые вами сведения попадут в документы.")}
            </p>
            <p className="file-caption">
              <Icon name="file" size={16} />
              {draft.filename}
            </p>
            <div className="fact-list">
              {draft.facts.map((fact, index) => (
                <div className="fact-row" key={fact.id}>
                  <span className="fact-number">
                    {String(index + 1).padStart(2, "0")}
                  </span>
                  <div className="fact-field">
                    <label>
                      <span className="sr-only">{t("Факт")} {index + 1}</span>
                      <textarea
                        ref={index === draft.facts.length - 1 ? newFact : undefined}
                        aria-label={t("Факт {0}", index + 1)}
                        rows={2}
                        value={fact.text}
                        onChange={(event) =>
                          changeFact(index, event.target.value)
                        }
                        {...issues.props(`facts.${index}.text`)}
                      />
                      {issues.message(`facts.${index}.text`)}
                    </label>
                    <PdfFactSource
                      source={fact.source}
                      pageCount={draft.reference?.page_count ?? 0}
                      onSelect={selectFactSource}
                    />
                  </div>
                  <button
                    className="icon-button"
                    aria-label={t("Удалить факт {0}", index + 1)}
                    onClick={() => {
                      setDraft({
                        ...draft,
                        facts: draft.facts.filter(
                          (item) => item.id !== fact.id,
                        ),
                      });
                      setConfirmed(false);
                      issues.show({});
                    }}
                  >
                    <Icon name="close" size={16} />
                  </button>
                </div>
              ))}
            </div>
            <button
              className="text-button"
              {...issues.props("facts")}
              onClick={() => {
                issues.clear("facts");
                setDraft({
                  ...draft,
                  facts: [
                    ...draft.facts,
                    { id: requestId(), text: "", source: "user_confirmed" },
                  ],
                });
                setConfirmed(false);
                revealFact();
              }}
            >
              <Icon name="plus" size={16} />
              {t("Добавить факт")}
            </button>
            {issues.message("facts")}
            <label className="instructions-field">
              {t("Пожелания к документам")}
              <textarea
                rows={4}
                aria-label={t("Пожелания к документам")}
                {...issues.props("instructions")}
                value={draft.instructions}
                onChange={(event) => {
                  issues.clear("instructions");
                  setDraft({ ...draft, instructions: event.target.value });
                }}
                placeholder={t("Стиль, порядок разделов, акценты…")}
              />
              {issues.message("instructions")}
            </label>
            <label className="confirm-checkbox">
              <input
                type="checkbox"
                checked={confirmed}
                {...issues.props("confirmed")}
                onChange={(event) => { setConfirmed(event.target.checked); issues.clear("confirmed"); }}
              />
              <span>{t("Подтверждаю достоверность указанных фактов.")}</span>
            </label>
            {issues.message("confirmed")}
            <div className="editor-actions">
              <button
                className="button secondary"
                disabled={busy}
                onClick={() => void save(false)}
              >
                {t("Сохранить черновик")}
              </button>
              <button
                className="button primary"
                disabled={busy}
                onClick={() => void save(true)}
              >
                {busy ? t("Сохраняем…") : t("Сохранить эталон")}
                <Icon name="check" size={16} />
              </button>
            </div>
            {profile.active && (
              <p className="muted small">
                {t("До сохранения нового эталона используется текущая версия.")}
              </p>
            )}
            <details className="source-preview">
              <summary>{t("Исходный текст CV")}</summary>
              <pre>{draft.extracted_text}</pre>
            </details>
          </section>
          <div className="profile-side-panel" ref={sidePanel}>
            {/\.pdf$/i.test(draft.filename) && (
              <PdfReference
                key={draft.id}
                template={draft}
                selected={selectedSource}
                initiallyOpen
                busy={busy}
                onReparse={() => void reparse(draft)}
              />
            )}
            <Chat
              key={`chat-${draft.id}`}
              templateId={draft.id}
              revision={revision}
            />
          </div>
        </div>
      ) : !profile.active && (
        <section className="profile-help">
          <span>{t("Как это работает")}</span>
          <div>
            <article>
              <span>01</span>
              <h3>{t("Загрузите свой CV")}</h3>
              <p>
                {t("PDF или DOCX, до 10 МБ. Шаблон и факты сохранятся для следующих откликов.")}
              </p>
            </article>
            <article>
              <span>02</span>
              <h3>{t("Подтвердите опыт")}</h3>
              <p>
                {t("Обсудите детали прямо здесь и проверьте факты перед сохранением.")}
              </p>
            </article>
            <article>
              <span>03</span>
              <h3>{t("Создавайте отклики")}</h3>
              <p>
                {t("Выберите вакансию. Документы станут доступны после отдельной проверки.")}
              </p>
            </article>
          </div>
        </section>
      )}
    </div>
  );
}
