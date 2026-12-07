import { useLocale } from "./locale";
import { useCallback, useState } from "react";
import { errorMessage, request, taskLabel } from "./api";
import { formatCreatedAt, Loading, Notice } from "./components";
import type { Task } from "./types";
import { useRefreshEffect } from "./useRefreshEffect";

export type WorkspaceSummary = {
  setup: {
    search_configured: boolean;
    profile_version: number;
    enabled_sources: number;
    valid_sources: number;
    sources_version: number;
    template_ready: boolean;
    template_name: string | null;
  };
  queue: { queued: number; active: number; attention: number };
  usage: {
    daily_calls: number;
    used_calls: number;
    unknown_calls: number;
    cooldown_until: number;
  };
};
export type SetupPage = "criteria" | "sources" | "profile" | "usage" | "active";
const attentionStatuses = new Set(["needs_input", "blocked", "failed"]);
const taskNames: Record<string, string> = {
  search: "Поиск вакансий", cv: "Подготовка CV", cover_letter: "Сопроводительное письмо",
  posting_check: "Проверка объявления", chat: "Сообщение помощнику",
};

export function WorkspaceStatus({
  revision,
  onNavigate,
  showSetup = true,
  tasks = [],
}: {
  revision: number;
  onNavigate: (page: SetupPage) => void;
  showSetup?: boolean;
  tasks?: Task[];
}) {
  const { locale, t } = useLocale();
  const [summary, setSummary] = useState<WorkspaceSummary | null>(null);
  const [error, setError] = useState("");
  const [retry, setRetry] = useState(0);
  const loadSummary = useCallback(async (signal: AbortSignal) => {
    try {
      const data = await request<WorkspaceSummary>("/workspace", { signal });
      if (signal.aborted) return;
      setSummary(data);
      setError("");
    } catch (failure) {
      if (!signal.aborted) setError(errorMessage(failure));
    }
  }, []);
  useRefreshEffect(loadSummary, revision + retry);
  const setup = summary?.setup;
  const attention = tasks.filter((task) => attentionStatuses.has(task.status));
  const sourcesReady =
    !!setup &&
    setup.enabled_sources > 0 &&
    setup.enabled_sources === setup.valid_sources;
  const nextStep = !setup?.search_configured
    ? { page: "criteria", label: t("Настроить критерии"), text: t("Укажите, какую работу вы ищете.") } as const
    : !sourcesReady
      ? { page: "sources", label: t("Подключить источники"), text: setup.enabled_sources
        ? t("Исправьте параметры включённых источников.")
        : t("Подключите хотя бы один источник вакансий.") } as const
      : !setup.template_ready
        ? { page: "profile", label: t("Открыть эталон CV"), text: t("Загрузите CV и подтвердите факты для подготовки документов.") } as const
        : null;
  return (
    <section
      className="workspace-status"
      aria-label={t("Состояние личного кабинета")}
    >
      {error && (
        <Notice>
          {t(error)}
          <button
            className="text-button"
            onClick={() => setRetry((value) => value + 1)}
          >
            {t("Повторить загрузку кабинета")}
          </button>
        </Notice>
      )}
      {!summary ? (
        !error && <Loading text={t("Загружаем состояние кабинета…")} />
      ) : (
        <>
          <div
            className="queue-summary"
            aria-label={t("Личная очередь")}
            aria-live="polite"
          >
            {summary.queue.queued > 0 && <span>{t("Заданий в очереди:")} {summary.queue.queued}</span>}
            {summary.queue.active > 0 && <span>{t("Заданий выполняется:")} {summary.queue.active}</span>}
            {summary.queue.attention > 0 && (
              <details className="attention-tasks">
                <summary>{t("Проблемные задания · {0}", summary.queue.attention)}</summary>
                <div className="attention-panel">
                  <ul>{attention.map((task) => {
                    const page = task.kind === "search" ? "sources"
                      : task.status === "needs_input" && !task.job_id ? "profile" : "active";
                    return <li key={task.id}>
                      <strong>{t(taskNames[task.kind] ?? "Задание")}</strong>
                      {task.input_summary?.job_title && <p>{task.input_summary.job_title}</p>}
                      <p>{t(task.error || taskLabel(task.status, task.kind))} · {formatCreatedAt(task.created_at, locale)}</p>
                      <button type="button" className="text-button" onClick={() => onNavigate(page)}>
                        {page === "sources" ? t("Проверить источники") : page === "profile"
                          ? t("Открыть эталон CV") : t("Перейти к вакансиям")}
                      </button>
                    </li>;
                  })}</ul>
                  {attention.length < summary.queue.attention && <p>{t("Показаны задания из последних 200 операций.")}</p>}
                </div>
              </details>
            )}
            <button className="text-button" onClick={() => onNavigate("usage")}>
              {t("OpenAI за сутки:")} {summary.usage.used_calls} {t("из")}{" "}
              {summary.usage.daily_calls}
            </button>
          </div>
          {summary.usage.used_calls >= summary.usage.daily_calls && (
            <Notice tone="info">
              {t("Личный лимит OpenAI исчерпан. Поиск вакансий доступен; для новых документов обратитесь к администратору или дождитесь следующего дня UTC.")}
            </Notice>
          )}
          {summary.usage.cooldown_until * 1000 > Date.now() && (
            <Notice tone="info">
              {t("OpenAI запросил паузу. Задания ожидают доступности API.")}
            </Notice>
          )}
          {showSetup && nextStep && (
            <section className="setup-guide" aria-labelledby="setup-heading">
              <div>
                <h2 id="setup-heading">{t("Подготовьте личный кабинет")}</h2>
                <p>{nextStep.text}</p>
              </div>
              <button className="button secondary" onClick={() => onNavigate(nextStep.page)}>
                {nextStep.label}
              </button>
            </section>
          )}
        </>
      )}
    </section>
  );
}
