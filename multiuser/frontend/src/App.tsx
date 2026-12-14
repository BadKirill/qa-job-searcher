import { LocaleContext, defaultLocale, readGuestLocale, translate, useLocale, writeGuestLocale, type Locale } from "./locale";
import { LanguageSwitch } from "./LanguageSwitch";
import { useCallback, useEffect, useLayoutEffect, useRef, useState, type ReactNode } from "react";
import { errorMessage, request, setCsrfToken, credentialsReady } from "./api";
import { Brand, Icon, Loading, Notice, PublicInformationLinks } from "./components";
import { SearchSettings } from "./SearchSettings";
import { Account } from "./Account";
import { Jobs } from "./Jobs";
import { Login } from "./Login";
import { Profile } from "./Profile";
import { WorkspaceStatus, type SetupPage } from "./WorkspaceStatus";
import { WorkspaceTour } from "./WorkspaceTour";
import { useRefreshEffect } from "./useRefreshEffect";
import type {
  AccountUser,
  Profile as ProfileData,
  Session,
  Task,
  View,
} from "./types";

type WorkspaceView = View | "account" | "search_settings" | SetupPage;

function isSearchSettingsView(view: WorkspaceView) {
  return view === "search_settings" || view === "criteria" || view === "sources";
}

function readWorkspaceLocation(personal: boolean) {
  const params = new URLSearchParams(window.location.search);
  const requested = params.get("view");
  const views: WorkspaceView[] = ["active", "applied", "archive", "profile"];
  if (personal) views.push("manual", "account", "search_settings", "criteria", "sources", "usage");
  const view = views.find((item) => item === requested) ?? "active";
  const page = Number(params.get("page"));
  return { view, page: Number.isSafeInteger(page) && page > 0 ? page : 1 };
}

function writeWorkspaceLocation(view: WorkspaceView, page: number, replace = false) {
  const url = new URL(window.location.href);
  if (view === "active") url.searchParams.delete("view");
  else url.searchParams.set("view", view);
  if (page === 1) url.searchParams.delete("page");
  else url.searchParams.set("page", String(page));
  if (url.search !== window.location.search) {
    if (replace) window.history.replaceState(null, "", url);
    else window.history.pushState(null, "", url);
  }
}

export function Workspace({
  onLogout,
  user,
  csrfToken,
  languageControl,
  languageError,
}: {
  onLogout: () => void;
  user?: AccountUser | null;
  csrfToken?: string;
  languageControl?: ReactNode;
  languageError?: string;
}) {
  const { t } = useLocale();
  const personal = !!user;
  const [{ view, page }, setLocation] = useState(() => readWorkspaceLocation(personal));
  const inSearchSettings = isSearchSettingsView(view);
  const [settingsOpened, setSettingsOpened] = useState(inSearchSettings);
  const setView = useCallback((next: WorkspaceView) => {
    if (next === view) return;
    writeWorkspaceLocation(next, 1);
    setLocation({ view: next, page: 1 });
  }, [view]);
  const setPage = useCallback((next: number, replace?: boolean) => {
    writeWorkspaceLocation(view, next, replace);
    setLocation({ view, page: next });
  }, [view]);
  useEffect(() => {
    const restore = () => setLocation(readWorkspaceLocation(personal));
    window.addEventListener("popstate", restore);
    return () => window.removeEventListener("popstate", restore);
  }, [personal]);
  useEffect(() => {
    if (inSearchSettings) setSettingsOpened(true);
  }, [inSearchSettings]);
  const backFromProfile = useRef(false);
  const [profile, setProfile] = useState<ProfileData | null>(null);
  const [tasks, setTasks] = useState<Task[]>([]);
  const [revision, setRevision] = useState(0);
  const [error, setError] = useState("");
  const [connected, setConnected] = useState(true);
  const [loggingOut, setLoggingOut] = useState(false);
  const workspace = useRef<HTMLDivElement>(null);
  const main = useRef<HTMLElement>(null);
  const accountMenu = useRef<HTMLDetailsElement>(null);
  const reload = useCallback(() => setRevision((value) => value + 1), []);
  function openFromAccount(next: WorkspaceView) {
    if (accountMenu.current) accountMenu.current.open = false;
    setView(next);
  }
  useEffect(() => {
    const heading = main.current?.querySelector<HTMLHeadingElement>("h1:not([hidden] *)");
    heading?.setAttribute("tabindex", "-1");
    heading?.focus();
    if (view === "criteria" || view === "search_settings") {
      heading?.closest(".page-heading")?.scrollIntoView?.({ block: "start" });
    }
  }, [view]);
  const loadWorkspace = useCallback(async (signal: AbortSignal) => {
    try {
      const [data, results] = await Promise.all([
        request<ProfileData>("/profile", { signal }),
        request<{ items: Task[] }>("/tasks", { signal }),
      ]);
      if (signal.aborted) return;
      setProfile(data);
      setTasks(results.items);
      setError("");
    } catch (failure) {
      if (!signal.aborted) setError(errorMessage(failure));
    }
  }, []);
  useRefreshEffect(loadWorkspace, revision);
  useEffect(() => {
    let active = true;
    const change = () => {
      if (active) reload();
    };
    function connect() {
      const stream = new EventSource("/api/events");
      stream.onopen = () => {
        if (active) setConnected(true);
      };
      stream.onerror = () => {
        if (active) setConnected(false);
      };
      stream.onmessage = change;
      stream.addEventListener("change", change);
      stream.addEventListener("session-ended", () => {
        if (active) window.dispatchEvent(new Event("session-expired"));
      });
      stream.addEventListener("maintenance", () => {
        if (active) window.dispatchEvent(new Event("maintenance-started"));
      });
      return stream;
    }
    let events = connect();
    const timer = window.setInterval(() => {
      change();
      if (events.readyState === EventSource.CLOSED) events = connect();
    }, 30000);
    return () => {
      active = false;
      events.close();
      window.clearInterval(timer);
    };
  }, [csrfToken, reload]);
  async function logout() {
    setLoggingOut(true);
    try {
      await request("/logout", { method: "POST" });
      onLogout();
    } catch (failure) {
      setError(errorMessage(failure));
    } finally {
      setLoggingOut(false);
    }
  }
  return (
    <div className="workspace" ref={workspace}>
      <a href="#main-content" className="skip-link">
        {t("К содержимому")}
      </a>
      <aside className="sidebar">
        <Brand />
        <nav aria-label={t("Основная навигация")}>
          <button
            data-tour-target="jobs"
            className={view === "active" || view === "manual" ? "nav-item selected" : "nav-item"}
            onClick={() => setView("active")}
            aria-current={view === "active" || view === "manual" ? "page" : undefined}
          >
            <Icon name="jobs" />
            {t("Вакансии")}
          </button>
          <button
            data-tour-target="applied"
            className={view === "applied" ? "nav-item selected" : "nav-item"}
            onClick={() => setView("applied")}
            aria-current={view === "applied" ? "page" : undefined}
          >
            <Icon name="applied" />
            {t("Отклики")}
          </button>
          {!personal && <button
            className={view === "profile" ? "nav-item selected" : "nav-item"}
            onClick={() => setView("profile")}
            aria-current={view === "profile" ? "page" : undefined}
          >
            <Icon name="profile" />
            {t("Эталон CV")}
          </button>}
          <button
            className={view === "archive" ? "nav-item nav-item-archive selected" : "nav-item nav-item-archive"}
            onClick={() => setView("archive")}
            aria-current={view === "archive" ? "page" : undefined}
          >
            <Icon name="archive" />
            {t("Архив")}
          </button>
        </nav>
        {!personal && <div className="sidebar-bottom">
          <button
            className="text-button"
            onClick={() => void logout()}
            disabled={loggingOut}
          >
            <Icon name="logout" size={16} />
            {t("Выйти")}
          </button>
        </div>}
      </aside>
      <div className="main-shell">
        <header className="topbar">
          <div className="topbar-account" onFocus={(event) => {
            const menu = accountMenu.current;
            if (menu?.open && !menu.contains(event.target)) menu.open = false;
          }}>
            {user && <details className="account-menu" ref={accountMenu}
              onKeyDown={(event) => {
                if (event.key === "Escape" && event.currentTarget.open) {
                  event.currentTarget.open = false;
                  event.currentTarget.querySelector("summary")?.focus();
                }
              }}>
              <summary aria-label={t("Меню аккаунта · {0}", user.display_name)}>
                <span className="current-user" title={user.display_name} aria-label={t("Текущий пользователь")}>{user.display_name}</span>
                <span className="owner-avatar" aria-hidden="true">{user.display_name.slice(0, 1)}</span>
              </summary>
              <nav aria-label={t("Меню аккаунта")}>
                <button type="button" onClick={() => openFromAccount("account")} aria-current={view === "account" ? "page" : undefined}>
                  <Icon name="access" /> {t("Аккаунт и доступ")}
                </button>
                <button type="button" data-tour-target="template" onClick={() => openFromAccount("profile")} aria-current={view === "profile" ? "page" : undefined}>
                  <Icon name="profile" /> {t("Эталон CV")}
                </button>
                <button type="button" data-tour-target="settings" onClick={() => openFromAccount("search_settings")} aria-current={inSearchSettings ? "page" : undefined}>
                  <Icon name="search" /> {t("Настройки поиска")}
                </button>
                <button type="button" onClick={() => void logout()} disabled={loggingOut}>
                  <Icon name="logout" /> {t("Выйти")}
                </button>
              </nav>
            </details>}
            {languageControl}
          </div>
        </header>
        <main
          id="main-content"
          className="main-content"
          tabIndex={-1}
          ref={main}
        >
          {user && (
            <WorkspaceTour
              workspace={workspace}
              accountMenu={accountMenu}
              searchVisible={view === "active"}
              onStart={() => setView("search_settings")}
            />
          )}
          {languageError && <Notice>{t(languageError)}</Notice>}
          {!connected && (
            <Notice tone="info">
              {t("Связь с обновлениями потеряна. Повторяем подключение; данные обновляются каждые 30 секунд.")}
            </Notice>
          )}
          {error && (
            <Notice>
              {t(error)}
              <button className="text-button" onClick={reload}>
                {t("Повторить")}
              </button>
            </Notice>
          )}
          {user && <WorkspaceStatus revision={revision} tasks={tasks} onNavigate={setView} showSetup={view === "active"} />}
          {inSearchSettings ? null : (view === "account" || view === "usage") && user ? (
            <Account
              key={view}
              user={user}
              onLogout={onLogout}
              initialRuntime={view === "usage"}
            />
          ) : view === "profile" ? (
            profile ? (
              <>
                {backFromProfile.current && <button type="button" className="text-button" onClick={() => {
                  backFromProfile.current = false;
                  setView("manual");
                }}>{t("Вернуться к добавленным вакансиям")}</button>}
                <Profile profile={profile} revision={revision} onChange={reload} />
              </>
            ) : (
              <Loading text={t("Загружаем профиль…")} />
            )
          ) : (
            <Jobs
              personal={personal}
              key={view}
              tab={view === "applied" || view === "archive" || view === "manual" ? view : "active"}
              listingPage={page}
              onPageChange={setPage}
              onManual={() => setView("manual")}
              onBrowse={() => setView("active")}
              revision={revision}
              tasks={tasks}
              hasTemplate={!!profile?.active}
              cvFacts={profile?.active?.facts}
              onProfile={() => { backFromProfile.current = view === "manual"; setView("profile"); }}
              onTask={reload}
            />
          )}
          {(inSearchSettings || settingsOpened) && (
            <div hidden={!inSearchSettings}>
              <SearchSettings
                section={view === "sources" ? "sources" : "criteria"}
                landing={view === "search_settings"}
                visible={inSearchSettings}
                onSection={setView}
                onChange={reload}
                cvFacts={profile?.active?.facts}
                onProfile={() => setView("profile")}
              />
            </div>
          )}
          <footer className="main-footer">
            <span>getCareer</span>
            <PublicInformationLinks />
          </footer>
        </main>
      </div>
    </div>
  );
}

export function App() {
  const sessionVersion = useRef(0);
  const [session, setSession] = useState<Session | null>(null);
  const [accessLink, setAccessLink] = useState(() =>
    /(?:^#|&)(?:invite|reset)=/.test(window.location.hash)
      ? window.location.hash
      : "",
  );
  const [guestLocale, setGuestLocale] = useState(readGuestLocale);
  const [savingLocale, setSavingLocale] = useState(false);
  const [localeError, setLocaleError] = useState("");
  const signedIn = !!session?.authenticated && !accessLink;
  const account = signedIn ? session?.user : null;
  const locale = account ? session?.locale ?? defaultLocale : guestLocale;
  const t = useCallback((message: string, ...values: unknown[]) =>
    translate(locale, message, ...values), [locale]);
  useLayoutEffect(() => {
    document.documentElement.lang = locale;
    document.title = translate(locale, "getCareer · Поиск работы");
  }, [locale]);
  async function changeLocale(next: Locale) {
    if (locale === next || savingLocale) return;
    if (!account) {
      setGuestLocale(next);
      writeGuestLocale(next);
      return;
    }
    const version = sessionVersion.current;
    setSavingLocale(true);
    setLocaleError("");
    try {
      const saved = await request<{ locale: Locale }>("/account/locale", {
        method: "PUT",
        body: { locale: next },
      });
      if (version === sessionVersion.current) {
        setSession((current) => current && { ...current, locale: saved.locale });
      }
    } catch {
      if (version === sessionVersion.current) setLocaleError("Не удалось сохранить язык интерфейса.");
    } finally {
      setSavingLocale(false);
    }
  }
  const languageControl = <LanguageSwitch busy={savingLocale} onChange={(next) => void changeLocale(next)} />;
  const [linkVersion, setLinkVersion] = useState(0);
  const [authNotice, setAuthNotice] = useState("");
  useLayoutEffect(() => {
    if (accessLink)
      window.history.replaceState(
        null,
        "",
        window.location.pathname + window.location.search,
      );
  }, [accessLink]);
  const [error, setError] = useState("");
  const [retry, setRetry] = useState(0);
  function updateSession(value: Session) {
    setAuthNotice(
      !value.authenticated &&
        new URLSearchParams(accessLink.slice(1)).has("reset")
        ? "Пароль обновлён. Войдите с новым паролем."
        : "",
    );
    sessionVersion.current += 1;
    setCsrfToken(value.csrf_token);
    setSession((previous) => ({
      ...value,
      account_mode: value.account_mode ?? previous?.account_mode,
    }));
    setAccessLink("");
    setError("");
    setLocaleError("");
  }
  function endSession() {
    setLocaleError("");
    sessionVersion.current += 1;
    setCsrfToken(undefined);
    setSession((previous) => ({
      authenticated: false,
      setup_required: false,
      account_mode: previous?.account_mode,
    }));
    setError("");
  }
  useEffect(() => {
    let mounted = true;
    const initialVersion = sessionVersion.current;
    request<Session>("/session")
      .then((value) => {
        if (mounted && initialVersion === sessionVersion.current) {
          setCsrfToken(value.csrf_token);
          setSession(value);
        }
      })
      .catch((failure) => {
        if (mounted) setError(errorMessage(failure));
      });
    const expired = async () => {
      const version = ++sessionVersion.current;
      await credentialsReady();
      if (!mounted || version !== sessionVersion.current) return;
      try {
        const current = await request<Session>("/session");
        if (mounted && version === sessionVersion.current) {
          setCsrfToken(current.csrf_token);
          setSession(current);
        }
      } catch {
        if (mounted && version === sessionVersion.current) endSession();
      }
    };
    const accessChanged = () => {
      if (/(?:^#|&)(?:invite|reset)=/.test(window.location.hash)) {
        setAccessLink(window.location.hash);
        setLinkVersion((value) => value + 1);
        setAuthNotice("");
      }
    };
    const paused = () => {
      sessionVersion.current += 1;
      setCsrfToken(undefined);
      setSession({
        authenticated: false,
        setup_required: false,
        maintenance: true,
      });
      setError("");
    };
    window.addEventListener("hashchange", accessChanged);
    window.addEventListener("session-expired", expired);
    window.addEventListener("session-changed", expired);
    window.addEventListener("maintenance-started", paused);
    return () => {
      mounted = false;
      window.removeEventListener("hashchange", accessChanged);
      window.removeEventListener("session-expired", expired);
      window.removeEventListener("session-changed", expired);
      window.removeEventListener("maintenance-started", paused);
    };
  }, [retry]);
  function renderPage() {
    if (session?.maintenance)
      return (
        <main className="maintenance-screen">
          <Brand />
          <section className="maintenance-card" aria-label={t("Обслуживание сервиса")}>
            <div className="maintenance-icon" aria-hidden="true">
              <Icon name="refresh" size={28} />
            </div>
            <div className="maintenance-label">{t("Сервис обновляется")}</div>
            <h1>{t("Плановое обслуживание")}</h1>
            <p>{t("Мы обновляем сервис. Попробуйте зайти позже.")}</p>
            <button
              className="button primary"
              onClick={() => {
                sessionVersion.current += 1;
                setError("");
                setSession(null);
                setRetry((value) => value + 1);
              }}
            >
              {t("Проверить доступность")}
            </button>
          </section>
        </main>
      );
    if (!session)
      return (
        <main className="startup">
          {error ? (
            <Notice>
              {t(error)}
              <button
                className="button secondary"
                onClick={() => {
                  setError("");
                  setRetry((value) => value + 1);
                }}
              >
                {t("Повторить")}
              </button>
            </Notice>
          ) : (
            <Loading text={t("Открываем ваше пространство…")} />
          )}
        </main>
      );
    return signedIn ? (
      <Workspace
        key={session.user?.id ?? "legacy"}
        user={session.user}
        csrfToken={session.csrf_token}
        onLogout={endSession}
        languageControl={languageControl}
        languageError={localeError}
      />
    ) : (
      <Login
        key={accessLink ? `access-${linkVersion}` : "login"}
        session={session}
        onLogin={updateSession}
        accessLink={accessLink}
        notice={t(authNotice)}
        onCancelAccess={() => {
          setAccessLink("");
          setAuthNotice("");
        }}
      />
    );
  }
  return (
    <LocaleContext.Provider value={{ locale, t }}>
      {!signedIn && <div className="guest-language">{languageControl}</div>}
      {renderPage()}
    </LocaleContext.Provider>
  );
}
