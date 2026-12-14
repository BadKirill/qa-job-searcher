import { useLocale } from "./locale";
import { useEffect, useId, useState } from "react";
import { errorMessage, request, withCredentialChange } from "./api";
import { Brand, Icon, Notice, PublicInformationLinks } from "./components";
import { collect, textIssue, unreadableAccessLink, useIssues } from "./formValidation";
import type { Session } from "./types";

export function Login({
  session,
  onLogin,
  accessLink,
  notice,
  onCancelAccess,
}: {
  session: Session;
  onLogin: (session: Session) => void;
  accessLink?: string;
  notice?: string;
  onCancelAccess?: () => void;
}) {
  const { t } = useLocale();
  const errorId = useId();
  const [link, setLink] = useState(() => {
    const values = new URLSearchParams(
      (accessLink ?? window.location.hash).slice(1),
    );
    const kind = values.has("invite")
      ? "invite"
      : values.has("reset")
        ? "reset"
        : "";
    return { kind, token: values.get(kind) ?? "" };
  });
  const [login, setLogin] = useState("");
  useEffect(() => {
    if (link.kind)
      window.history.replaceState(
        null,
        "",
        window.location.pathname + window.location.search,
      );
  }, [link.kind]);
  const [password, setPassword] = useState("");
  const [token, setToken] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const issues = useIssues();
  const setup = session.setup_required && !link.kind;
  const namedLogin = session.account_mode && !session.setup_required && !link.kind;
  async function submit(event: React.FormEvent) {
    event.preventDefault();
    if (busy) return;
    setError("");
    const form = event.currentTarget as HTMLFormElement;
    const local = collect({
      token: setup ? textIssue(token.trim(), 256, "Укажите код первоначальной настройки.") : "",
      login: namedLogin ? textIssue(login.trim(), 100, "Введите логин.") : "",
      password: textIssue(password, 256, "Введите пароль.", setup || link.kind ? 12 : 1),
    });
    if (issues.show(local, form)) return;
    setBusy(true);
    try {
      onLogin(
        await withCredentialChange(() =>
          request<Session>(
            link.kind === "invite"
              ? "/invitations/accept"
              : link.kind === "reset"
                ? "/password-resets/accept"
                : session.setup_required
                  ? "/setup"
                  : "/login",
            {
              method: "POST",
              body: link.kind
                ? { token: link.token, password }
                : session.setup_required
                  ? { token, password }
                  : session.account_mode
                    ? { login, password }
                    : { password },
            },
          ),
        ),
      );
    } catch (failure) {
      if (!issues.capture(failure, ["token", "login", "password"], form)) setError(errorMessage(failure));
    } finally {
      setBusy(false);
    }
  }
  return (
    <main className="login-screen">
      <div className="login-intro">
        <Brand />
        <div>
          <p className="login-description">
            {t("Портал для поиска работы в IT и смежных профессиях. Подбирайте вакансии и готовьте документы для отклика.")}
          </p>
        </div>
      </div>
      <div className="login-form-wrap">
        <form noValidate className="login-form" onSubmit={submit}>
          <h1>
            {link.kind === "invite"
              ? t("Принять приглашение")
              : link.kind === "reset"
                ? t("Восстановить доступ")
                : session.setup_required
                  ? t("Добро пожаловать")
                  : t("Вход в getCareer")}
          </h1>
          <p className="muted">
            {link.kind === "invite"
              ? t("Задайте пароль для своего личного кабинета.")
              : link.kind === "reset"
                ? t("Задайте новый пароль, чтобы восстановить доступ и войти в кабинет.")
                : session.setup_required
                  ? t("Задайте пароль, чтобы вакансии, резюме и документы были доступны только вам.")
                  : t("Войдите, чтобы продолжить поиск.")}
          </p>
          {notice && <Notice tone="info">{notice}</Notice>}
          {error && (
            <div id={errorId}>
              <Notice>{error}</Notice>
            </div>
          )}
          {link.kind && !link.token && <Notice>{unreadableAccessLink}</Notice>}
          {link.kind && issues.message("token")}
          {session.setup_required && !link.kind && (
            <label>
              {t("Код первоначальной настройки")}
              <input
                value={token}
                onChange={(event) => { setToken(event.target.value); issues.clear("token"); }}
                {...issues.props("token", `${errorId}-setup-hint`)}
                aria-label={t("Код первоначальной настройки")}
                autoComplete="off"
                required
                type="password"
              />
              <small id={`${errorId}-setup-hint`}>{t("Код хранится в локальном файле настройки сервиса.")}</small>
              {issues.message("token")}
            </label>
          )}
          {session.account_mode && !session.setup_required && !link.kind && (
            <label>
              {t("Логин")}
              <input aria-label={t("Логин")}
                value={login}
                onChange={(event) => { setLogin(event.target.value); issues.clear("login"); }}
                {...issues.props("login")}
                autoComplete="username"
                required
              />
              {issues.message("login")}
            </label>
          )}
          <label>
            {t("Пароль")}
            <input
              aria-label={t("Пароль")}
              type="password"
              value={password}
              onChange={(event) => { setPassword(event.target.value); issues.clear("password"); }}
              {...issues.props("password", setup || link.kind ? `${errorId}-hint` : undefined)}
              autoComplete={
                session.setup_required || link.kind
                  ? "new-password"
                  : "current-password"
              }
              required
              minLength={session.setup_required || link.kind ? 12 : 1}
            />
            {(session.setup_required || link.kind) && (
              <small id={`${errorId}-hint`}>{t("Не менее 12 символов.")}</small>
            )}
            {issues.message("password")}
          </label>
          <button
            className="button primary wide"
            disabled={busy || (!!link.kind && !link.token)}
          >
            {busy
              ? t("Подождите…")
              : link.kind === "invite"
                ? t("Принять приглашение")
                : link.kind === "reset"
                  ? t("Сохранить новый пароль")
                  : session.setup_required
                    ? t("Создать рабочее пространство")
                    : t("Войти")}
            <Icon name="arrow" />
          </button>
          <PublicInformationLinks inline />
          {link.kind ? (
            <button
              type="button"
              className="text-button"
              disabled={busy}
              onClick={() => {
                setLink({ kind: "", token: "" });
                setPassword("");
                issues.show({});
                setError("");
                onCancelAccess?.();
              }}
            >
              {t("Вернуться ко входу")}
            </button>
          ) : (
            session.account_mode &&
            !session.setup_required && (
              <p className="muted small">
                {t("Нужен доступ или новый пароль? Попросите администратора выдать одноразовую ссылку. Она работает и при ограничении входа по паролю.")}
              </p>
            )
          )}
        </form>
      </div>
    </main>
  );
}
