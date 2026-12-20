import { translate, useLocale, type Locale } from "./locale";
import { Fragment, useId, useState, type ReactNode } from "react";
import { errorMessage, isPending, request, taskLabel } from "./api";
import type { DocumentPreview, Task } from "./types";
import { useRevealOn } from "./revealElement";

export function Brand() {
  return (
    <a className="brand" href="/" aria-label="getCareer">
      <span className="brand-mark">
        get<span>Career</span>
      </span>
    </a>
  );
}

export function PublicInformationLinks({ inline = false }: { inline?: boolean }) {
  const { locale, t } = useLocale();
  const suffix = locale === "ru" ? "-ru.html" : "";
  function link(path: string, label: string) {
    return <a href={`${path}${suffix}`}>{t(label)}</a>;
  }
  if (inline) {
    return (
      <p className="login-public-info muted small">
        {t("Пожалуйста, ознакомьтесь с")}{" "}
        {link("/privacy", "политикой конфиденциальности")}{", "}
        {link("/terms", "условиями пилота")}{" "}{t("и")}{" "}
        {link("/security", "информацией о безопасности")}{"."}
      </p>
    );
  }
  return (
    <nav className="public-page-links small" aria-label={t("О сервисе")}>
      {link("/privacy", "Конфиденциальность")}
      {link("/terms", "Условия пилота")}
      {link("/security", "Безопасность")}
    </nav>
  );
}

export function formatCreatedAt(value: string, locale: Locale = "ru") {
  const date = new Date(value);
  if (Number.isNaN(date.getTime())) return translate(locale, "Время создания неизвестно");
  return new Intl.DateTimeFormat(locale === "ru" ? "ru-RU" : "en-GB", {
    day: "2-digit",
    month: "2-digit",
    year: "numeric",
    hour: "2-digit",
    minute: "2-digit",
  }).format(date);
}

const paths = {
  jobs: "M4 7h16v13H4z M8 7V4h8v3 M4 12h16 M10 12v3h4v-3",
  applied: "M4 12l5 5L20 6",
  archive: "M3 4h18v4H3z M5 8v12h14V8 M9 12h6",
  profile: "M16 7a4 4 0 1 1-8 0 4 4 0 0 1 8 0 M4 21v-2a8 8 0 0 1 16 0v2",
  chevron: "m6 9 6 6 6-6",
  globe: "M22 12a10 10 0 1 1-20 0 10 10 0 0 1 20 0 M2 12h20 M12 2c-6 5-6 15 0 20 6-5 6-15 0-20Z",
  clock: "M22 12a10 10 0 1 1-20 0 10 10 0 0 1 20 0 M12 6v6l4 2",
  download: "M12 3v12m-5-5 5 5 5-5M4 16v4h16v-4",
  preview: "M2 12s4-7 10-7 10 7 10 7-4 7-10 7S2 12 2 12Z M15 12a3 3 0 1 1-6 0 3 3 0 0 1 6 0Z",
  arrow: "M7 17 17 7 M7 7h10v10",
  refresh: "M20 11a8 8 0 1 0-2 7 M20 4v7h-7",
  file: "M14 3H5v18h14V8z M14 3v5h5 M8 12h8 M8 16h6",
  check: "m5 12 4 4L19 6",
  close: "m6 6 12 12 M6 18 18 6",
  plus: "M12 5v14 M5 12h14",
  logout: "M9 4H4v16h5 M9 12h12 M17 8l4 4-4 4",
  search: "M21 21l-5-5 M18 10a8 8 0 1 1-16 0 8 8 0 0 1 16 0",
  access: "M12 3l8 3v6c0 5-8 9-8 9s-8-4-8-9V6z M9 12l2 2 4-4",
  send: "m3 3 19 9-19 9 4-9z M7 12h15",
};

export function Icon({
  name,
  size = 18,
}: {
  name: keyof typeof paths;
  size?: number;
}) {
  return (
    <svg
      width={size}
      height={size}
      viewBox="0 0 24 24"
      fill="none"
      stroke="currentColor"
      strokeWidth="1.6"
      strokeLinecap="round"
      strokeLinejoin="round"
      aria-hidden="true"
    >
      <path d={paths[name]} />
    </svg>
  );
}

export function Notice({
  children,
  tone = "error",
  onClose,
  reveal = false,
}: {
  children: ReactNode;
  tone?: "error" | "success" | "info";
  onClose?: () => void;
  reveal?: string | boolean;
}) {
  const target = useRevealOn<HTMLDivElement>(reveal);
  const { t } = useLocale();
  return (
    <div
      ref={target}
      className={`notice notice-${tone}`}
      role={tone === "error" ? "alert" : "status"}
    >
      <span>{typeof children === "string" ? t(children) : children}</span>
      {onClose && (
        <button
          type="button"
          className="icon-button"
          aria-label={t("Закрыть уведомление")}
          onClick={onClose}
        >
          <Icon name="close" />
        </button>
      )}
    </div>
  );
}

export function Loading({ text = "Загружаем…" }: { text?: string }) {
  const { t } = useLocale();
  return (
    <div className="loading" role="status">
      <span className="spinner" />
      {t(text)}
    </div>
  );
}

export function TaskStatus({
  task,
  onDiscuss,
  onCancel,
  onDelete,
  onUseSaved,
  deleting = false,
  reveal = false,
}: {
  task: Task;
  onDiscuss?: () => void;
  onCancel?: () => void;
  onDelete?: () => void;
  onUseSaved?: () => void;
  deleting?: boolean;
  reveal?: boolean;
}) {
  const { t, locale } = useLocale();
  const [confirmingDelete, setConfirmingDelete] = useState(false);
  const previewId = useId();
  const [previewOpen, setPreviewOpen] = useState(false);
  const [previewLoading, setPreviewLoading] = useState(false);
  const [preview, setPreview] = useState<DocumentPreview | null>(null);
  const [previewError, setPreviewError] = useState("");
  const previewHeading = useRevealOn<HTMLHeadingElement>(previewOpen && !!preview);
  const cancelDelete = useRevealOn<HTMLButtonElement>(confirmingDelete, true);
  const taskHeading = useRevealOn<HTMLDivElement>(reveal && (isPending(task.status) ? "pending" : task.status));
  const isDocument = ["cv", "cover_letter"].includes(task.kind);
  const orderedArtifacts = [...task.artifacts].sort(
    (first, second) => Number(second.format === "pdf") - Number(first.format === "pdf"),
  );
  const needsPosting = isDocument && task.status === "needs_input" && task.result?.posting_confirmation;
  const taskError = needsPosting && task.error === "Оригинал недоступен или изменился. Проверьте сохранённое описание."
    ? "Не удалось подтвердить оригинал вакансии."
    : task.error;
  const createdAt = formatCreatedAt(task.created_at, locale);
  const title = task.kind === "cv" ? "CV" : task.kind === "cover_letter"
    ? t("Сопроводительное письмо") : t("Обновление поиска");
  const status = needsPosting ? t("Проверьте описание вакансии") : taskLabel(task.status, task.kind, locale);
  async function togglePreview() {
    if (previewOpen) {
      setPreviewOpen(false);
      return;
    }
    setPreviewOpen(true);
    if (preview) return;
    setPreviewLoading(true);
    setPreviewError("");
    try {
      setPreview(
        await request<DocumentPreview>(
          `/tasks/${encodeURIComponent(task.id)}/document-preview`,
        ),
      );
    } catch (failure) {
      setPreviewError(errorMessage(failure));
    } finally {
      setPreviewLoading(false);
    }
  }
  return (
    <div className={`task-status task-${task.status}`} role="group" aria-label={`${title} · ${status} · ${createdAt}`}>
      <div className="task-main">
        <div ref={taskHeading} className="task-heading">
          <div>
            <strong>{title}</strong>
            {isDocument && (
              <time dateTime={task.created_at} title={t("Дата и время создания")}>
                {createdAt}
              </time>
            )}
          </div>
          <span className="task-label" aria-live="polite">
            {isPending(task.status) && <span className="spinner" />}
            {task.status === "ready" && <Icon name="check" size={15} />}
            {status}
          </span>
        </div>
        {task.input_summary && (
          <div className="task-inputs">
            <p>
              {t("Эталон:")} {task.input_summary.template_filename || "CV"}
              {task.input_summary.confirmed_at &&
                t(" · подтверждён {0}", formatCreatedAt(task.input_summary.confirmed_at, locale))}
            </p>
            {task.input_summary.job_title && <p>{t("Вакансия: {0}", task.input_summary.job_title)}</p>}
            <div className="task-sources">
              {task.input_summary.job_version && <small>{t("Версия вакансии закреплена")}</small>}
              {task.input_summary.document_source?.kind === "original" && <small>{t("Описание из оригинала")}</small>}
              {task.input_summary.document_source?.kind === "saved" && <small>{t("Сохранённое описание")}</small>}
            </div>
          </div>
        )}
        {taskError && <p className="task-error">{t(taskError)}</p>}
        {onUseSaved && <button type="button" className="button secondary task-use-saved" onClick={onUseSaved}>
          {t("Создать по сохранённому описанию")}
        </button>}
        {onCancel && isPending(task.status) && (
          <button className="text-button" onClick={onCancel}>
            {t("Отменить создание")}
          </button>
        )}
        {task.status === "ready" && orderedArtifacts.length > 0 && (
          <div className="download-row">
            {orderedArtifacts.map((artifact) => (
              <Fragment key={artifact.id}>
                {artifact.format === "pdf" && (
                  <a
                    href={`/api/artifacts/${encodeURIComponent(artifact.id)}/preview`}
                    target="_blank"
                    rel="noopener noreferrer"
                    className="download-link preview-link"
                  >
                    <Icon name="preview" size={16} />
                    {t("Просмотреть PDF")}
                  </a>
                )}
                <a
                  href={`/api/artifacts/${encodeURIComponent(artifact.id)}/download`}
                  className="download-link"
                  download={artifact.filename}
                >
                  <Icon name="download" size={16} />
                  {t("Скачать")} {artifact.format.toUpperCase()}
                </a>
              </Fragment>
            ))}
          </div>
        )}
        <div className="task-actions">
          {task.status === "ready" && task.preview_available && (
            <button
              type="button"
              className="text-button"
              aria-expanded={previewOpen}
              aria-controls={previewId}
              onClick={() => void togglePreview()}
            >
              {t("Содержание и подтверждённые факты")}
            </button>
          )}
          {onDiscuss &&
            ["needs_input", "blocked", "failed", "ready"].includes(task.status) && (
              <button className="text-button" onClick={onDiscuss}>
                {task.status === "ready"
                  ? t("Обсудить и доработать")
                  : t("Обсудить с агентом")}{" "}
                <span aria-hidden="true">↗</span>
              </button>
            )}
          {onDelete &&
            isDocument &&
            !isPending(task.status) &&
            (confirmingDelete ? (
              <div
                className="task-delete-confirmation"
                role="group"
                aria-label={t("Подтверждение удаления")}
              >
                <span>{t("Документ и его файлы будут удалены.")}</span>
                <div>
                  <button
                    type="button"
                    className="text-button task-delete-button"
                    disabled={deleting}
                    onClick={onDelete}
                  >
                    {deleting ? t("Удаляем…") : t("Удалить документ")}
                  </button>
                  <button
                    ref={cancelDelete}
                    type="button"
                    className="text-button"
                    disabled={deleting}
                    onClick={() => setConfirmingDelete(false)}
                  >
                    {t("Отмена")}
                  </button>
                </div>
              </div>
            ) : (
              <button
                type="button"
                className="text-button task-delete-button"
                onClick={() => setConfirmingDelete(true)}
              >
                {t("Удалить")}
              </button>
            ))}
        </div>
      </div>
      {task.status === "ready" && task.preview_available && previewOpen && (
        <div
          id={previewId}
          className="document-preview"
          role="region"
          aria-label={t("Проверенное содержание документа")}
        >
          {previewLoading && <Loading text={t("Загружаем содержание…")} />}
          {previewError && <Notice reveal={previewError}>{t(previewError)}</Notice>}
          {preview && (
            <>
              <h4 ref={previewHeading}>{preview.draft.title}</h4>
              {preview.draft.sections.map((section, sectionIndex) => (
                <section key={sectionIndex}>
                  {section.heading && <h5>{section.heading}</h5>}
                  {section.paragraphs.map((paragraph, paragraphIndex) => (
                    <div className="preview-paragraph" key={paragraphIndex}>
                      <p>{paragraph.text}</p>
                      <details>
                        <summary>{t("Подтверждённые факты")}</summary>
                        <ul>
                          {paragraph.fact_ids.map((id) => {
                            const fact = preview.facts.find(
                              (item) => item.id === id,
                            );
                            return fact ? (
                              <li key={id}>{fact.text}</li>
                            ) : null;
                          })}
                        </ul>
                      </details>
                    </div>
                  ))}
                </section>
              ))}
            </>
          )}
        </div>
      )}
    </div>
  );
}
