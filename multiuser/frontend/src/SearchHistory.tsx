import { russian, useLocale, type Translate } from "./locale";
import { useEffect, useState } from "react";
import { errorMessage, request } from "./api";
import { formatCreatedAt, Loading, Notice } from "./components";
import type { SearchRun } from "./types";

export function sourceErrorMessage(value: string, t: Translate = russian) {
  const separator = value.lastIndexOf(":");
  const name = separator < 0 ? value : value.slice(0, separator);
  const code = separator < 0 ? "" : value.slice(separator + 1).trim();
  const reasons: Record<string, string> = {
    ReadTimeout: t("источник не ответил вовремя"),
    ConnectTimeout: t("не удалось подключиться вовремя"),
    HTTPStatusError: t("источник вернул ошибку"),
    SourceNetworkError: t("ответ источника не прошёл сетевую проверку"),
    JSONDecodeError: t("не удалось разобрать ответ источника"),
    ValueError: t("не удалось разобрать ответ источника"),
    request_limit: t("достигнут лимит запросов к источнику"),
    design_feed_stale: t("лента дизайна не обновлялась больше трёх дней"),
    design_feed_originals: t("часть оригиналов вакансий в ленте дизайна недоступна"),
    run_request_limit: t("достигнут лимит запросов этого поиска"),
    directory_window: t("достигнут лимит ссылок или времени обработки каталога"),
    response_limit: t("ответ источника превышает допустимый размер"),
    run_response_limit: t("достигнут допустимый объём данных этого поиска"),
    blocked_address: t("адрес источника не прошёл проверку безопасности"),
    blocked_resolution: t("сетевой адрес источника не прошёл проверку безопасности"),
    unsupported_encoding: t("источник прислал неподдерживаемый формат сжатия"),
    HTTP_429: t("источник временно ограничил частоту запросов"),
    HTTP_403: t("источник отказал в доступе"),
    HTTP_404: t("страница источника не найдена; проверьте настройки источника"),
  };
  const reason = reasons[code] ?? (/^HTTP_5\d\d$/.test(code)
    ? t("на стороне источника произошёл сбой")
    : t("не удалось получить вакансии"));
  return t("{0}: {1}. Повторите поиск позже.", name, reason);
}

function SourceErrors({ errors }: { errors: string[] }) {
  const { t } = useLocale();
  return (
    <details>
      <summary>{t("Проблемы источников:")} {errors.length}</summary>
      <ul>{errors.map((error, index) => <li key={index}>{sourceErrorMessage(error, t)}</li>)}</ul>
    </details>
  );
}

export function SearchHistory({
  revision,
  onSelect,
}: {
  revision: number;
  onSelect: (id: string) => void;
}) {
  const { t, locale } = useLocale();
  const [page, setPage] = useState(1);
  const [open, setOpen] = useState(false);
  const [data, setData] = useState<{
    items: SearchRun[];
    has_more: boolean;
  } | null>(null);
  const [error, setError] = useState("");
  const [retry, setRetry] = useState(0);
  useEffect(() => {
    if (!open) return;
    const controller = new AbortController();
    request<{ items: SearchRun[]; has_more: boolean }>(
      `/search-runs?page=${page}`,
      { signal: controller.signal },
    )
      .then((result) => {
        if (!controller.signal.aborted) {
          setData(result);
          setError("");
        }
      })
      .catch((failure) => {
        if (!controller.signal.aborted) setError(errorMessage(failure));
      });
    return () => controller.abort();
  }, [page, revision, retry, open]);
  const labels: Record<string, string> = {
    pending: t("Выполняется"),
    published: t("Опубликован"),
    superseded: t("Настройки изменились: сохранён в истории"),
    cancelled: t("Отменён"),
    failed: t("Ошибка"),
    ready: t("Завершён"),
    queued: t("В очереди"),
    running: t("Выполняется"),
  };
  return (
    <details
      className="search-history"
      onToggle={(event) => setOpen(event.currentTarget.open)}
    >
      <summary>{t("История поиска")}</summary>
      {error && (
        <Notice>
          {t(error)}
          <button
            className="text-button"
            onClick={() => setRetry((value) => value + 1)}
          >
            {t("Повторить загрузку истории")}
          </button>
        </Notice>
      )}
      {!data ? (
        <Loading text={t("Загружаем историю…")} />
      ) : (
        <>
          {data.items.length === 0 && <p>{t("Поисковых запусков пока нет.")}</p>}
          <ol>
            {data.items.map((run) => (
              <li key={run.id}>
                <strong>{formatCreatedAt(run.created_at, locale)}</strong> ·{" "}
                {run.state === "published" && run.outcome === "partial" ? t("Частичный результат")
                  : run.state === "published" && run.outcome === "empty" ? t("Совпадений нет")
                    : labels[run.state ?? run.task_status] ?? run.task_status}
                {run.profile_version && (
                  <span> {t("· профиль v")}{run.profile_version}</span>
                )}
                {run.completed_at && run.task_status !== "failed" && (
                  <>
                    <span> {t("· вакансий:")} {run.count ?? 0}</span>
                    <button
                      className="text-button"
                      onClick={() => onSelect(run.id)}
                    >
                      {t("Открыть выдачу запуска")} {run.id.slice(0, 8)}
                    </button>
                  </>
                )}
                {run.task_error && <p>{t(run.task_error)}</p>}
                {!!run.errors?.length && <SourceErrors errors={[...new Set(run.errors)]} />}
              </li>
            ))}
          </ol>
          <div className="pagination">
            <button
              className="button secondary"
              disabled={page === 1}
              onClick={() => setPage((value) => value - 1)}
            >
              {t("Предыдущие запуски")}
            </button>
            <span>{t("Страница истории")} {page}</span>
            <button
              className="button secondary"
              disabled={!data.has_more}
              onClick={() => setPage((value) => value + 1)}
            >
              {t("Следующие запуски")}
            </button>
          </div>
        </>
      )}
    </details>
  );
}

const rejectionLabels: Record<string, [string, string]> = {
  not_vacancy: ["Публикации без вакансии", "Из Telegram в выдачу попадают объявления о конкретных вакансиях."],
  excluded: ["Исключённые названия и уровни", "Проверьте исключения по названиям и уровням."],
  role: ["Роль, обязанности и навыки", "Добавьте в критерии варианты названия роли или навыки, по которым хотите находить вакансии."],
  workplace: ["Формат работы", "Проверьте, какие форматы включены для подходящих вам мест."],
  geography: ["География найма", "Проверьте выбранные места работы и ограничения найма."],
  geography_unknown: ["Место найма не определено", "Выполните новый поиск для проверки этих вакансий."],
  schedule: ["Обязательные рабочие часы", "Сверьте доступное время и часовой пояс."],
  language: ["Рабочий язык не подходит", "Проверьте выбранные рабочие языки."],
  language_unknown: ["Рабочий язык не определён", "В новом поиске такие вакансии показываются с пометкой."],
  score: ["Совпадение по прежним правилам", "Вакансии ниже порога совпадения с CV остаются в выдаче."],
};

export function SearchDiagnostics({ run, visibleCount }: { run: SearchRun; visibleCount: number }) {
  const { t } = useLocale();
  const details = run.diagnostics;
  if (!details) return null;
  const rejected = Object.entries(details.rejected).sort(([, a], [, b]) => b - a);
  const leading = rejectionLabels[rejected[0]?.[0]];
  const partial = run.outcome === "partial" || run.outcome === "failed";
  const hint = partial ? "Часть источников или оригиналов недоступна. Посмотрите состояние источников."
    : !details.fetched ? "Подключённые источники не вернули объявления. Проверьте источники или поисковые запросы."
      : leading?.[1] ?? (details.archived || details.applied
        ? "Часть совпадений уже в архиве или откликах."
        : "Подключённые источники вернули мало объявлений для этого запуска.");
  return (
    <details className="search-run-summary">
      <summary>{t("Как получилась эта выдача")}</summary>
      {visibleCount < 5 && <p>{t(hint)}</p>}
      <p>{t("Получено {0} объявлений · дублей {1} · совпадений {2}", details.fetched, details.duplicates, run.count ?? 0)}</p>
      {(details.retained > 0 || details.archived > 0 || details.applied > 0) && (
        <p>{t("На момент запуска из прежней выдачи {0}, в архиве {1}, в откликах {2}.", details.retained, details.archived, details.applied)}</p>
      )}
      {rejected.length > 0 && <ul>{rejected.map(([code, count]) => (
        <li key={code}>{t(rejectionLabels[code]?.[0] ?? code)} · {count}</li>
      ))}</ul>}
    </details>
  );
}

export function SearchRunSummary({ run }: { run: SearchRun }) {
  const { t, locale } = useLocale();
  const errors = run.sources?.some((source) => source.error)
    ? run.sources.filter((source) => source.error).map((source) => `${source.name}: ${source.error}`)
    : [...new Set(run.errors ?? [])];
  return (
    <section
      className="search-run-summary"
      aria-label={t("Результат поискового запуска")}
    >
      <p>
        {run.inputs?.profile_name ?? t("Профиль поиска v{0}", run.profile_version ?? "—")}
        {run.published === false &&
          t(" · Сохранён в истории, текущая выдача не заменена")}
      </p>
      {run.completed_at && <time dateTime={run.completed_at}>{formatCreatedAt(run.completed_at, locale)}</time>}
      {errors.length > 0 && (
        <Notice>
          {t("Не все источники загружены полностью. Доступные результаты сохранены.")}
          <SourceErrors errors={errors} />
        </Notice>
      )}
      {!!run.sources?.length && (
        <details>
          <summary>{t("Источники поиска:")} {run.sources.length}</summary>
          {run.sources.some((source) => source.limited) &&
            <p>{t("Некоторые источники предоставляют ограниченное окно объявлений. Отсутствие вакансии в ответе не подтверждает её закрытие.")}</p>}
          <ul>{run.sources.map((source) => (
            <li key={source.id}>
              {source.name} · {source.error ? (source.count ? t("получено частично") : t("ошибка получения")) : t("получено")}
              {source.count !== undefined && t(" · объявлений: {0}", source.count)}
              {source.snapshot_date && t(" · снимок от {0}", source.snapshot_date)}
              {" · "}{formatCreatedAt(source.fetched_at, locale)}
              {source.cached && t(" · из кэша")}
            </li>
          ))}</ul>
        </details>
      )}
    </section>
  );
}
