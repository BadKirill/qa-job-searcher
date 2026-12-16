import { useLocale } from "./locale";
import { useEffect, useState } from "react";
import { request, errorMessage } from "./api";
import { Loading, Notice } from "./components";

type Pilot = {
  phase: "not_started" | "pair" | "cohort";
  limit: number | null;
  reserved: number;
  pair_verified: boolean;
};

export function PilotStatus() {
  const { t } = useLocale();
  const [status, setStatus] = useState<Pilot | null>(null);
  const [error, setError] = useState("");
  const [revision, setRevision] = useState(0);
  useEffect(() => {
    const controller = new AbortController();
    setError("");
    setStatus(null);
    request<Pilot>("/admin/pilot", { signal: controller.signal })
      .then((value) => {
        if (controller.signal.aborted) return;
        if (
          !value ||
          !["not_started", "pair", "cohort"].includes(value.phase) ||
          !Number.isInteger(value.reserved) ||
          value.reserved < 0 ||
          typeof value.pair_verified !== "boolean" ||
          (value.phase === "pair" &&
            value.limit !== 2 &&
            value.limit !== 3 &&
            value.limit !== 4 &&
            value.limit !== 5) ||
          (value.phase === "cohort" &&
            (value.limit !== 20 || !value.pair_verified)) ||
          (value.phase === "not_started" && value.limit !== null)
        )
          throw new Error(t("Не удалось получить состояние пилота."));
        setStatus(value);
      })
      .catch((failure) => {
        if (!controller.signal.aborted) setError(errorMessage(failure));
      });
    return () => controller.abort();
  }, [revision]);
  return (
    <section className="pilot-panel" aria-label={t("Закрытый пилот")}>
      <h2>{t("Закрытый пилот")}</h2>
      {error && <Notice>{error}</Notice>}
      {!status && !error && <Loading />}
      {status &&
        (status.phase === "not_started" ? (
          <p>{t("Закрытый пилот ещё не подготовлен.")}</p>
        ) : (
          <>
            <p>
              {t("Зарезервировано мест:")} {status.reserved} {t("из")} {status.limit}.
            </p>
            <p>
              {status.phase === "pair"
                ? t(
                    "Третье и четвёртое места открываются после активации двух и трёх аккаунтов соответственно. Пятое место открывается, когда первые три аккаунта активны, а четвёртое место закреплено за включённым аккаунтом. Для дальнейших приглашений нужно завершить проверку двух основных аккаунтов.",
                  )
                : t("Проверка двух аккаунтов завершена. Можно приглашать участников закрытого пилота.")}
            </p>
            <p>{t("Неиспользованное приглашение тоже резервирует место.")}</p>
          </>
        ))}
      <button
        className="button secondary"
        onClick={() => setRevision((value) => value + 1)}
      >
        {t("Обновить состояние пилота")}
      </button>
    </section>
  );
}
