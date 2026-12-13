import { useLocale } from "./locale";
import { collect, displayNameIssue, textIssue, useIssues } from "./formValidation";
import { useEffect, useLayoutEffect, useRef, useState } from "react";
import {
  errorMessage,
  request,
  setCsrfToken,
  withCredentialChange,
} from "./api";
import { Loading, Notice, PublicInformationLinks } from "./components";
import type { AccountUser, Session } from "./types";
import { RuntimeSettings } from "./RuntimeSettings";
import { PilotStatus } from "./PilotStatus";
import { useRevealOn } from "./revealElement";

type Member = AccountUser & { disabled: boolean; pending: boolean };
type Invitation = {
  id: string;
  user_id: string;
  expires_at: number;
  used_at: number | null;
  revoked_at: number | null;
};
type Access = { id: string; token: string; expires_at: number };
type Confirmation = { title: string; description: string; label: string; run: () => Promise<void> };

export function Account({
  user,
  onLogout,
  initialRuntime = false,
}: {
  user: AccountUser;
  onLogout: () => void;
  initialRuntime?: boolean;
}) {
  const { t } = useLocale();
  const [members, setMembers] = useState<Member[] | null>(null);
  const [invitations, setInvitations] = useState<Invitation[]>([]);
  const [revision, setRevision] = useState(0);
  const [busy, setBusy] = useState(false);
  const profileIssues = useIssues();
  const passwordIssues = useIssues();
  const inviteIssues = useIssues();
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");
  const [access, setAccess] = useState("");
  const [resetId, setResetId] = useState("");
  const [login, setLogin] = useState("");
  const [name, setName] = useState("");
  const [currentPassword, setCurrentPassword] = useState("");
  const [password, setPassword] = useState("");
  const [showRuntime, setShowRuntime] = useState(initialRuntime);
  const [displayName, setDisplayName] = useState(user.display_name);
  const [loadError, setLoadError] = useState("");
  const [showPilot, setShowPilot] = useState(false);
  const [confirmation, setConfirmation] = useState<Confirmation | null>(null);
  const dialog = useRef<HTMLDialogElement>(null);
  const errorSummary = useRevealOn<HTMLDivElement>(error, true);
  const accessInput = useRevealOn<HTMLInputElement>(access, true);
  useLayoutEffect(() => {
    if (confirmation) dialog.current?.showModal();
    else dialog.current?.close();
  }, [confirmation]);
  useEffect(() => {
    if (user.role !== "admin") return;
    const controller = new AbortController();
    setLoadError("");
    Promise.all([
      request<{ items: Member[] }>("/admin/users", {
        signal: controller.signal,
      }),
      request<{ items: Invitation[] }>("/admin/invitations", {
        signal: controller.signal,
      }),
    ])
      .then(([users, links]) => {
        if (controller.signal.aborted) return;
        setMembers(users.items);
        setInvitations(links.items);
      })
      .catch((failure) => {
        if (!controller.signal.aborted) setLoadError(errorMessage(failure));
      });
    return () => controller.abort();
  }, [user.role, revision]);
  async function action(operation: () => Promise<void>, fieldError?: (failure: unknown) => boolean) {
    if (busy) return;
    setBusy(true);
    setError("");
    setNotice("");
    setAccess("");
    setResetId("");
    try {
      await operation();
    } catch (failure) {
      if (!fieldError?.(failure)) setError(errorMessage(failure));
    } finally {
      setBusy(false);
    }
  }
  function showLink(issued: Access, kind: "invite" | "reset") {
    setResetId(kind === "reset" ? issued.id : "");
    setAccess(
      `${window.location.origin}/#${kind}=${encodeURIComponent(issued.token)}`,
    );
    setNotice(
      t("Ссылка действует до {0}. Скопируйте и передайте её адресату.", new Date(issued.expires_at * 1000).toLocaleString()),
    );
    setRevision((value) => value + 1);
  }
  return (
    <section className="account-settings">
      <header className="page-heading">
        <div>
          <h1>{t("Аккаунт и доступ")}</h1>
          <p className="muted">{user.display_name} · {user.login}</p>
        </div>
      </header>
      <div className="account-sections">
        <button
          className="button secondary"
          onClick={() => setShowRuntime((value) => !value)}
          aria-expanded={showRuntime}
        >
          {t("Расписание и лимиты")}
        </button>
        {user.role === "admin" && (
          <button
            className="button secondary"
            aria-expanded={showPilot}
            onClick={() => setShowPilot((value) => !value)}
          >
            {t("Состояние закрытого пилота")}
          </button>
        )}
      </div>
      {showRuntime && <RuntimeSettings admin={user.role === "admin"} />}
      {user.role === "admin" && showPilot && <PilotStatus />}
      {error && <div ref={errorSummary} tabIndex={-1}><Notice>{error}</Notice></div>}
      {notice && <Notice tone="success" reveal={access ? false : notice}>{notice}</Notice>}
      <dialog ref={dialog} className="workspace-dialog" aria-labelledby="account-confirmation-title"
        aria-describedby="account-confirmation-description" onCancel={(event) => {
          event.preventDefault();
          setConfirmation(null);
        }}>
        {confirmation && <div className="confirmation-content">
          <h2 id="account-confirmation-title">{confirmation.title}</h2>
          <p id="account-confirmation-description">{confirmation.description}</p>
          <div className="source-actions">
            <button type="button" className="button secondary" onClick={() => setConfirmation(null)}>{t("Отмена")}</button>
            <button type="button" className="button primary" disabled={busy} onClick={() => {
              setConfirmation(null);
              void action(confirmation.run);
            }}>{confirmation.label}</button>
          </div>
        </div>}
      </dialog>
      {loadError && !error && (
        <Notice>
          {t(loadError)}
          <button
            className="text-button"
            onClick={() => setRevision((value) => value + 1)}
          >
            {t("Повторить загрузку администрирования")}
          </button>
        </Notice>
      )}
      <form noValidate
        onSubmit={(event) => {
          event.preventDefault();
          const form = event.currentTarget;
          setError("");
          if (profileIssues.show(collect({
            display_name: displayNameIssue(displayName),
          }), form)) return;
          void action(async () => {
            const updated = await request<AccountUser>("/account", {
              method: "PATCH",
              body: { display_name: displayName.trim() },
            });
            setDisplayName(updated.display_name);
            setNotice(t("Имя обновлено."));
            window.dispatchEvent(new Event("session-changed"));
          }, (failure) => profileIssues.capture(failure, ["display_name"], form));
        }}
      >
        <h2>{t("Личные данные")}</h2>
        <label>
          {t("Отображаемое имя")}
          <input
            required
            aria-label={t("Отображаемое имя")}
            {...profileIssues.props("display_name")}
            value={displayName}
            onChange={(event) => { setDisplayName(event.target.value); profileIssues.clear("display_name"); }}
            autoComplete="name"
          />
          {profileIssues.message("display_name")}
        </label>
        <button className="button primary" disabled={busy}>
          {t("Сохранить имя")}
        </button>
      </form>
      {access && (
        <label>
          {t("Одноразовая ссылка")}
          <input
            ref={accessInput}
            value={access}
            readOnly
            onFocus={(event) => event.target.select()}
          />
        </label>
      )}
      {resetId && (
        <button
          className="button secondary"
          disabled={busy}
          onClick={() =>
            void action(async () => {
              await request(
                `/admin/password-resets/${encodeURIComponent(resetId)}`,
                { method: "DELETE" },
              );
              setNotice(t("Ссылка восстановления отозвана."));
            })
          }
        >
          {t("Отозвать ссылку восстановления")}
        </button>
      )}
      <form noValidate
        onSubmit={(event) => {
          event.preventDefault();
          const form = event.currentTarget;
          setError("");
          if (passwordIssues.show(collect({
            current_password: textIssue(currentPassword, 256, "Введите текущий пароль."),
            password: textIssue(password, 256, "Введите пароль.", 12),
          }), form)) return;
          void action(async () => {
            const session = await withCredentialChange(() =>
              request<Session>("/account/password", {
                method: "POST",
                body: { current_password: currentPassword, password },
              }),
            );
            setCsrfToken(session.csrf_token);
            setCurrentPassword("");
            setPassword("");
            setNotice(t("Пароль изменён. Остальные сессии завершены."));
          }, (failure) => passwordIssues.capture(failure, ["current_password", "password"], form));
        }}
      >
        <h2>{t("Смена пароля")}</h2>
        <label>
          {t("Текущий пароль")}
          <input
            type="password"
            autoComplete="current-password"
            required
            aria-label={t("Текущий пароль")}
            {...passwordIssues.props("current_password")}
            value={currentPassword}
            onChange={(event) => { setCurrentPassword(event.target.value); passwordIssues.clear("current_password"); }}
          />
          {passwordIssues.message("current_password")}
        </label>
        <label>
          {t("Новый пароль")}
          <input
            type="password"
            autoComplete="new-password"
            required
            minLength={12}
            aria-label={t("Новый пароль")}
            {...passwordIssues.props("password")}
            value={password}
            onChange={(event) => { setPassword(event.target.value); passwordIssues.clear("password"); }}
          />
          {passwordIssues.message("password")}
        </label>
        <button className="button primary" disabled={busy}>
          {t("Изменить пароль")}
        </button>
      </form>
      <button
        className="button secondary"
        disabled={busy}
        onClick={() => setConfirmation({
          title: t("Завершить все сессии?"),
          description: t("Вы выйдете из аккаунта на всех устройствах, включая это. Для продолжения потребуется войти снова."),
          label: t("Завершить сессии"),
          run: async () => {
            await request("/account/sessions/revoke", { method: "POST" });
            onLogout();
          },
        })}
      >
        {t("Завершить все сессии")}
      </button>
      {user.role === "admin" && (
        <>
          <form noValidate
            onSubmit={(event) => {
              event.preventDefault();
              const form = event.currentTarget;
              setError("");
              const invitationLogin = login.normalize("NFKC").trim();
              if (inviteIssues.show(collect({
                login: textIssue(login, 100) || textIssue(invitationLogin, 100, "Введите логин.", 3)
                  || (/^[\p{L}\p{N}_.@+-]+$/u.test(invitationLogin) ? "" : "Логин: 3–100 букв, цифр или символов . @ + - _."),
                display_name: displayNameIssue(name),
              }), form)) return;
              void action(async () => {
                showLink(
                  await request<Access>("/admin/invitations", {
                    method: "POST",
                    body: { login, display_name: name },
                  }),
                  "invite",
                );
                setLogin("");
                setName("");
              }, (failure) => inviteIssues.capture(failure, ["login", "display_name"], form));
            }}
          >
            <h2>{t("Пригласить пользователя")}</h2>
            <label>
              {t("Логин нового пользователя")}
              <input
                autoComplete="off"
                required
                minLength={3}
                aria-label={t("Логин нового пользователя")}
                {...inviteIssues.props("login")}
                value={login}
                onChange={(event) => { setLogin(event.target.value); inviteIssues.clear("login"); }}
              />
              {inviteIssues.message("login")}
            </label>
            <label>
              {t("Имя пользователя")}
              <input
                autoComplete="off"
                required
                aria-label={t("Имя пользователя")}
                {...inviteIssues.props("display_name")}
                value={name}
                onChange={(event) => { setName(event.target.value); inviteIssues.clear("display_name"); }}
              />
              {inviteIssues.message("display_name")}
            </label>
            <button className="button primary" disabled={busy}>
              {t("Создать приглашение")}
            </button>
          </form>
          <h2>{t("Пользователи")}</h2>
          {!members ? (
            loadError ? (
              <p>{t("Список пользователей временно недоступен.")}</p>
            ) : (
              <Loading text={t("Загружаем пользователей…")} />
            )
          ) : (
            <ul className="account-members">
              {members.map((member) => (
                <li key={member.id}>
                  <strong>
                    {member.display_name} · {member.login}
                  </strong>
                  <span className="status-badge" data-state={member.disabled ? "disabled" : member.pending ? "pending" : "active"}>
                    {member.disabled
                      ? t("Отключён")
                      : member.pending
                        ? t("Ожидает приглашения")
                        : t("Активен")}
                  </span>
                  {!member.disabled && (
                    <button
                      className="button secondary"
                      disabled={busy}
                      onClick={() =>
                        void action(async () => {
                          showLink(
                            await request<Access>(
                              `/admin/users/${encodeURIComponent(member.id)}/${member.pending ? "invitations" : "password-resets"}`,
                              { method: "POST" },
                            ),
                            member.pending ? "invite" : "reset",
                          );
                        })
                      }
                    >
                      {member.pending
                        ? t("Новое приглашение")
                        : t("Ссылка восстановления")}
                    </button>
                  )}
                  {member.id !== user.id && (
                    <button
                      className="button secondary"
                      disabled={busy}
                      onClick={() => {
                        const run = async () => {
                          await request(
                            `/admin/users/${encodeURIComponent(member.id)}`,
                            {
                              method: "PATCH",
                              body: { disabled: !member.disabled },
                            },
                          );
                          setRevision((value) => value + 1);
                        };
                        if (member.disabled) void action(run);
                        else setConfirmation({
                          title: t("Отключить аккаунт {0}?", member.display_name),
                          description: t("Доступ будет закрыт, текущие сессии завершатся. Аккаунт можно включить снова."),
                          label: t("Отключить доступ"),
                          run,
                        });
                      }}
                    >
                      {member.disabled
                        ? t("Включить аккаунт")
                        : t("Отключить аккаунт")}
                    </button>
                  )}
                </li>
              ))}
            </ul>
          )}
          <h2>{t("Приглашения")}</h2>
          {members &&
            !invitations.some(
              (item) =>
                !item.used_at &&
                !item.revoked_at &&
                item.expires_at * 1000 > Date.now(),
            ) && <p>{t("Нет действующих приглашений.")}</p>}
          {invitations
            .filter(
              (item) =>
                !item.used_at &&
                !item.revoked_at &&
                item.expires_at * 1000 > Date.now(),
            )
            .map((item) => (
              <p key={item.id}>
                {members?.find((member) => member.id === item.user_id)?.login ??
                  t("Приглашение")}
                <button
                  className="button secondary"
                  disabled={busy}
                  onClick={() =>
                    void action(async () => {
                      await request(
                        `/admin/invitations/${encodeURIComponent(item.id)}`,
                        { method: "DELETE" },
                      );
                      setRevision((value) => value + 1);
                    })
                  }
                >
                  {t("Отозвать приглашение")}
                </button>
              </p>
            ))}
        </>
      )}
      <PublicInformationLinks />
    </section>
  );
}
