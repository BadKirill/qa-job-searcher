import { useLocale } from "./locale";
import { useEffect, useState } from "react";
import { errorMessage, request } from "./api";
import { Loading, Notice } from "./components";

type Status = {
  queue: { kind: string; status: string; count: number }[];
  expired_leases: number;
  oldest_wait_seconds: number;
  usage_states: Record<string, number>;
  unknown_usage: number;
  cooldown_seconds: number;
  source_errors: number;
  services: Record<string, number>;
};

const services: Record<string, string> = {
  all: "Все очереди",
  telegram: "Telegram",
  scheduler: "Планировщик",
  search: "Поиск",
  chat: "Чаты",
  document: "Документы",
};

export function Diagnostics() {
  const { t } = useLocale();
  const [status, setStatus] = useState<Status | null>(null);
  const [error, setError] = useState("");
  const [revision, setRevision] = useState(0);
  useEffect(() => {
    const controller = new AbortController();
    setError("");
    setStatus(null);
    request<Status>("/admin/diagnostics", { signal: controller.signal })
      .then((result) => {
        if (!controller.signal.aborted) setStatus(result);
      })
      .catch((failure) => {
        if (!controller.signal.aborted) setError(errorMessage(failure));
      });
    return () => controller.abort();
  }, [revision]);
  return (
    <section className="diagnostics-panel" aria-label={t("Диагностика исполнения")}>
      <h2>{t("Диагностика исполнения")}</h2>
      <button
        className="button secondary"
        onClick={() => setRevision((value) => value + 1)}
      >
        {t("Обновить диагностику")}
      </button>
      {error && <Notice>{error}</Notice>}
      {!status && !error && <Loading />}
      {status && (
        <>
          <div className="diagnostics-summary">
            <p>
              {t("Просроченные задания:")} {status.expired_leases}{t(". Самое долгое ожидание:")} {status.oldest_wait_seconds} {t("с.")}
            </p>
            <p>
              {t("Вызовы без точного учёта:")} {status.unknown_usage}{t(". Пауза OpenAI:")}{" "}
              {status.cooldown_seconds} {t("с.")}
            </p>
            <p>{t("Ошибки источников за всю историю:")} {status.source_errors}.</p>
          </div>
          <h3>{t("Сервисы с сигналом за последнюю минуту")}</h3>
          <ul>
            {Object.entries(status.services).map(([name, count]) => (
              <li key={name}>
                {t(services[name] ?? name)}: {count}
              </li>
            ))}
          </ul>
          <h3>{t("Очередь")}</h3>
          {status.queue.length === 0 ? (
            <p>{t("Заданий пока нет.")}</p>
          ) : (
            <ul>
              {status.queue.map((item) => (
                <li key={`${item.kind}:${item.status}`}>
                  {item.kind} / {item.status}: {item.count}
                </li>
              ))}
            </ul>
          )}
          <h3>{t("Состояния вызовов API за всю историю")}</h3>
          {Object.keys(status.usage_states).length === 0 ? (
            <p>{t("Вызовов пока нет.")}</p>
          ) : (
            <ul>
              {Object.entries(status.usage_states).map(([name, count]) => (
                <li key={name}>
                  {name}: {count}
                </li>
              ))}
            </ul>
          )}
        </>
      )}
    </section>
  );
}
