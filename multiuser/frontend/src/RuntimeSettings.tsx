import { useLocale } from "./locale";
import { collect, numberIssue, useIssues } from "./formValidation";
import { useEffect, useState } from "react";
import { errorMessage, request } from "./api";
import { Loading, Notice } from "./components";
import { Diagnostics } from "./Diagnostics";

type Usage = {
  day: string;
  daily_calls: number;
  used_calls: number;
  unknown_calls: number;
  tokens: number;
  cooldown_until: number;
};
type Schedule = {
  enabled: boolean;
  interval_seconds: number;
  next_run_at: number;
};
type Configuration = {
  limits: Record<string, number>;
  users: (Usage & { id: string; login: string })[];
};
const labels: Record<string, string> = {
  search_slots: "Одновременные поиски",
  chat_slots: "Одновременные чаты",
  document_slots: "Одновременные документы",
  per_user_documents: "Документы одного пользователя",
  api_slots: "Одновременные вызовы OpenAI",
  daily_calls: "Общий лимит вызовов в сутки",
  user_daily_calls: "Лимит пользователя по умолчанию",
};

function limitsFor(key: string): [number, number] {
  return key.includes("calls") ? [0, 1000000] : [1, key === "per_user_documents" ? 4 : 16];
}

export function RuntimeSettings({ admin }: { admin: boolean }) {
  const { t } = useLocale();
  const [usage, setUsage] = useState<Usage | null>(null);
  const [schedule, setSchedule] = useState<Schedule | null>(null);
  const [configuration, setConfiguration] = useState<Configuration | null>(
    null,
  );
  const [revision, setRevision] = useState(0);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");
  const [diagnostics, setDiagnostics] = useState(false);
  const [edits, setEdits] = useState<Record<string, string>>({});
  const [memberId, setMemberId] = useState("");
  const scheduleFields = useIssues();
  const runtimeFields = useIssues();
  const memberFields = useIssues();
  const interval = edits.interval_seconds ?? String((schedule?.interval_seconds ?? 10800) / 60);
  const numberValue = (key: string, value: number) => edits[key] ?? String(value);
  const changeNumber = (key: string, value: string) => setEdits((current) => ({ ...current, [key]: value }));
  useEffect(() => {
    const controller = new AbortController();
    Promise.all([
      request<Usage>("/usage", { signal: controller.signal }),
      request<Schedule>("/schedule", { signal: controller.signal }),
      admin
        ? request<Configuration>("/admin/runtime", {
            signal: controller.signal,
          })
        : Promise.resolve(null),
    ])
      .then(([nextUsage, nextSchedule, nextConfiguration]) => {
        if (controller.signal.aborted) return;
        setEdits({});
        setUsage(nextUsage);
        setSchedule(nextSchedule);
        setConfiguration(nextConfiguration);
      })
      .catch((failure) => {
        if (!controller.signal.aborted) setError(errorMessage(failure));
      });
    return () => controller.abort();
  }, [admin, revision]);
  async function save(path: string, body: unknown, fieldError: (failure: unknown) => boolean) {
    if (busy) return;
    setBusy(true);
    setError("");
    setNotice("");
    try {
      await request(path, { method: "PUT", body });
      setNotice(t("Настройки исполнения сохранены."));
      setRevision((value) => value + 1);
    } catch (failure) {
      if (!fieldError(failure)) setError(errorMessage(failure));
    } finally {
      setBusy(false);
    }
  }
  return (
    <section className="runtime-settings" aria-label={t("Расписание и лимиты")}>
      {error && <Notice reveal={!!schedule && error}>{t(error)}</Notice>}
      {notice && <Notice tone="success" reveal={notice}>{t(notice)}</Notice>}
      {!usage || !schedule ? (
        <Loading />
      ) : (
        <>
          <section className="usage-summary" aria-labelledby="usage-title">
            <h2 id="usage-title">{t("Использование OpenAI")}</h2>
            <p>
              {t("Вызовы за")} {usage.day} (UTC): {usage.used_calls} {t("из")}{" "}
              {usage.daily_calls}.
            </p>
            <p>
              {t("Токены с известным расходом:")} {usage.tokens}{t(". Вызовы без точного учёта:")} {usage.unknown_calls}.
            </p>
            <p className="muted">{t("Генерация, проверка, исправление и чат расходуют лимит отдельно.")}</p>
            {usage.cooldown_until * 1000 > Date.now() && (
              <Notice tone="info">
                {t("OpenAI запросил паузу. Задания ожидают доступности API.")}
              </Notice>
            )}
          </section>
          <form noValidate
            onSubmit={(event) => {
              event.preventDefault();
              const form = event.currentTarget;
              if (scheduleFields.show(collect({ interval_seconds: numberIssue(interval, 15, 1440) }), form)) return;
              void save("/schedule", {
                enabled: schedule.enabled,
                interval_seconds: Number(interval) * 60,
              }, (failure) => scheduleFields.capture(failure, ["enabled", "interval_seconds"], form));
            }}
          >
            <h2>{t("Ваше расписание поиска")}</h2>
            <label>
              <input
                type="checkbox"
                checked={schedule.enabled}
                {...scheduleFields.props("enabled")}
                aria-label={t("Автоматический поиск")}
                onChange={(event) => {
                  scheduleFields.clear("enabled");
                  setSchedule({ ...schedule, enabled: event.target.checked });
                }}
              />
              {t("Автоматический поиск")}
              {scheduleFields.message("enabled")}
            </label>
            <label>
              {t("Интервал поиска в минутах")}
              <input
                type="number"
                required
                min={15}
                max={1440}
                value={interval}
                aria-label={t("Интервал поиска в минутах")}
                {...scheduleFields.props("interval_seconds")}
                onChange={(event) => {
                  scheduleFields.clear("interval_seconds");
                  changeNumber("interval_seconds", event.target.value);
                }}
              />
              {scheduleFields.message("interval_seconds")}
            </label>
            <p>
              {schedule.enabled
                ? t("Следующий запуск · {0}. Нужны сохранённые критерии и включённые источники.", new Date(schedule.next_run_at * 1000).toLocaleString())
                : t("Автоматический поиск выключен. Ручной поиск доступен на странице вакансий.")}
            </p>
            <button className="button primary" disabled={busy}>
              {t("Сохранить расписание")}
            </button>
          </form>
          {configuration && (
            <>
              <button
                className="button secondary"
                onClick={() => setDiagnostics((value) => !value)}
              >
                {diagnostics ? t("Закрыть диагностику") : t("Открыть диагностику")}
              </button>
              {diagnostics && <Diagnostics />}
              <form noValidate
                onSubmit={(event) => {
                  event.preventDefault();
                  const form = event.currentTarget;
                  const values = Object.entries(configuration.limits);
                  const issues = collect(Object.fromEntries(values.map(([key, value]) =>
                    [key, numberIssue(numberValue(key, value), ...limitsFor(key))])));
                  if (runtimeFields.show(issues, form)) return;
                  const limits = Object.fromEntries(values.map(([key, value]) => [key, Number(numberValue(key, value))]));
                  void save("/admin/runtime", limits, (failure) => runtimeFields.capture(failure, Object.keys(limits), form));
                }}
              >
                <h2>{t("Общие ограничения исполнения")}</h2>
                {Object.entries(configuration.limits).map(([key, value]) => (
                  <label key={key}>
                    {t(labels[key])}
                    <input
                      type="number"
                      required
                      min={limitsFor(key)[0]}
                      max={limitsFor(key)[1]}
                      aria-label={t(labels[key])}
                      {...runtimeFields.props(key)}
                      value={numberValue(key, value)}
                      onChange={(event) => {
                        runtimeFields.clear(key);
                        changeNumber(key, event.target.value);
                      }}
                    />
                    {runtimeFields.message(key)}
                  </label>
                ))}
                <button className="button primary" disabled={busy}>
                  {t("Сохранить общие лимиты")}
                </button>
              </form>
              {configuration.users.map((member) => (
                <form noValidate
                  key={member.id}
                  onSubmit={(event) => {
                    event.preventDefault();
                    const form = event.currentTarget;
                    const value = numberValue(member.id, member.daily_calls);
                    setMemberId(member.id);
                    if (memberFields.show(collect({ daily_calls: numberIssue(value, 0, 1000000) }), form)) return;
                    void save(
                      `/admin/users/${encodeURIComponent(member.id)}/limits`,
                      { daily_calls: Number(value) },
                      (failure) => memberFields.capture(failure, ["daily_calls"], form),
                    );
                  }}
                >
                  <label>
                    {t("Суточный лимит")} {member.login}
                    <input
                      type="number"
                      required
                      min={0}
                      max={1000000}
                      value={numberValue(member.id, member.daily_calls)}
                      aria-label={t("Суточный лимит {0}", member.login)}
                      {...(member.id === memberId ? memberFields.props("daily_calls") : { "data-field": "daily_calls" })}
                      onChange={(event) => {
                        if (member.id === memberId) memberFields.clear("daily_calls");
                        changeNumber(member.id, event.target.value);
                      }}
                    />
                    {member.id === memberId && memberFields.message("daily_calls")}
                  </label>
                  <p>{t("Зарезервировано и использовано:")} {member.used_calls}.</p>
                  <button className="button secondary" disabled={busy}>
                    {t("Сохранить лимит")} {member.login}
                  </button>
                </form>
              ))}
            </>
          )}
        </>
      )}
    </section>
  );
}
