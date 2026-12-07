import { useLocale } from "./locale";
import { useEffect, useState } from "react";
import { Icon, Notice } from "./components";
import type { Template } from "./types";

export type PdfSelection = { page: number; block: number; sequence: number };

export function pdfFactLocation(source: string) {
  const match =
    /^(?:user_confirmed; original:)?page:([1-9]\d*):block:([1-9]\d*)$/.exec(
      source,
    );
  if (!match) return null;
  const page = Number(match[1]);
  const block = Number(match[2]);
  return Number.isSafeInteger(page) && Number.isSafeInteger(block)
    ? { page, block }
    : null;
}

export function editedFactSource(source: string) {
  const location = pdfFactLocation(source);
  return location
    ? `user_confirmed; original:page:${location.page}:block:${location.block}`
    : "user_confirmed";
}

export function PdfFactSource({
  source,
  pageCount,
  onSelect,
}: {
  source: string;
  pageCount: number;
  onSelect: (page: number, block: number) => void;
}) {
  const { t } = useLocale();
  const location = pdfFactLocation(source);
  return (
    <small className="fact-source">
      {location && location.page <= pageCount ? (
        <>
          {source.startsWith("user_confirmed;")
            ? t("Уточнено вами · исходник: ")
            : t("Источник: ")}
          <button
            type="button"
            className="text-button fact-source-link"
            onClick={() => onSelect(location.page, location.block)}
            aria-label={t("Показать источник: страница {0}, блок {1}", location.page, location.block)}
          >
            {t("Стр.")} {location.page}{t(", блок")} {location.block}
          </button>
        </>
      ) : (
        <>{t("Источник:")} {source}</>
      )}
    </small>
  );
}

function PdfPage({ templateId, page }: { templateId: string; page: number }) {
  const { t } = useLocale();
  const [failed, setFailed] = useState(false);
  const [attempt, setAttempt] = useState(0);
  const [zoomed, setZoomed] = useState(false);
  const path = `/api/templates/${encodeURIComponent(templateId)}/pages/${page}`;
  return (
    <div className="pdf-page">
      <div className="pdf-page-actions">
        <span>{t("Страница")} {page}</span>
        <div>
          <button
            className="text-button"
            type="button"
            aria-pressed={zoomed}
            onClick={() => setZoomed((value) => !value)}
          >
            {zoomed ? t("Уместить по ширине") : t("Увеличить")}
          </button>
          <a
            className="text-button"
            href={path}
            target="_blank"
            rel="noopener noreferrer"
          >
            {t("Открыть страницу")}
            <Icon name="arrow" size={13} />
          </a>
        </div>
      </div>
      {failed ? (
        <Notice>
          {t("Не удалось загрузить страницу PDF. Проверьте соединение и доступ к аккаунту.")}
          <button
            type="button"
            className="text-button"
            onClick={() => {
              setFailed(false);
              setAttempt((value) => value + 1);
            }}
          >
            {t("Повторить загрузку страницы")}
          </button>
        </Notice>
      ) : (
        <div className={`pdf-page-image${zoomed ? " pdf-page-zoomed" : ""}`}>
          <img
            key={attempt}
            src={`${path}?attempt=${attempt}`}
            alt={t("Исходный PDF, страница {0}", page)}
            onError={() => setFailed(true)}
          />
        </div>
      )}
    </div>
  );
}

export function PdfReference({
  template,
  selected,
  onReparse,
  busy,
  initiallyOpen = false,
}: {
  template: Template;
  selected?: PdfSelection | null;
  onReparse: () => void;
  busy: boolean;
  initiallyOpen?: boolean;
}) {
  const { t } = useLocale();
  const [open, setOpen] = useState(initiallyOpen);
  const [page, setPage] = useState(1);
  const pageCount = template.reference?.page_count ?? 0;
  useEffect(() => {
    if (selected && selected.page <= pageCount) {
      setPage(selected.page);
      setOpen(true);
    }
  }, [selected, pageCount]);

  return (
    <section className="pdf-reference" aria-label={t("Исходный PDF")}>
      <header className="pdf-reference-heading">
        <div>
          <span>{t("Сверьтесь с оригиналом")}</span>
          <h3>{t("Исходный PDF")}</h3>
          <p>{template.filename}</p>
        </div>
        <Icon name="file" size={23} />
      </header>
      <p className="muted pdf-reference-explanation">
        {t("Сравните текст, порядок разделов и оформление. Выберите источник факта, чтобы открыть нужную страницу и сверить абзац с оригиналом.")}
      </p>
      <div className="pdf-reference-actions">
        <a
          className="text-button"
          href={`/api/templates/${encodeURIComponent(template.id)}/source`}
          download={template.filename}
        >
          {t("Скачать исходный PDF")}
          <Icon name="arrow" size={13} />
        </a>
        <button
          type="button"
          className="text-button"
          onClick={onReparse}
          disabled={busy}
        >
          <Icon name="refresh" size={13} />
          {busy ? t("Обрабатываем PDF…") : t("Перечитать PDF")}
        </button>
      </div>
      {pageCount > 0 ? (
        <details
          className="pdf-pages"
          open={open}
          onToggle={(event) => setOpen(event.currentTarget.open)}
        >
          <summary>
            {t("Страницы исходника")} <span>{pageCount}</span>
          </summary>
          {open && (
            <>
              <nav className="pdf-pagination" aria-label={t("Страницы PDF")}>
                <button
                  type="button"
                  className="page-button"
                  aria-label={t("Предыдущая страница PDF")}
                  disabled={page === 1}
                  onClick={() => setPage((value) => value - 1)}
                >
                  ←
                </button>
                <span>
                  {t("Страница")} {page} {t("из")} {pageCount}
                </span>
                <button
                  type="button"
                  className="page-button"
                  aria-label={t("Следующая страница PDF")}
                  disabled={page === pageCount}
                  onClick={() => setPage((value) => value + 1)}
                >
                  →
                </button>
              </nav>
              {selected?.page === page && (
                <p className="pdf-selected-source" role="status">
                  {t("Источник выбранного факта: страница")} {page}{t(", блок")}{" "}
                  {selected.block}.
                </p>
              )}
              <PdfPage
                key={`${template.id}:${page}`}
                templateId={template.id}
                page={page}
              />
            </>
          )}
        </details>
      ) : (
        <p className="pdf-legacy-note">
          {t("У этого эталона ещё нет изображений страниц. Нажмите «Перечитать PDF», чтобы получить новый черновик для проверки. Активный эталон сохранится до подтверждения.")}
        </p>
      )}
    </section>
  );
}
