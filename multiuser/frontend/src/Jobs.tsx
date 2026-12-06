import { useCallback, useEffect, useRef, useState } from "react";
import { errorMessage, forgetOperation, isPending, operationKey, request, safeJobUrl, taskLabel } from "./api";
import { SearchDiagnostics, SearchHistory, SearchRunSummary } from "./SearchHistory";
import { Chat } from "./Chat";
import { JobMatch } from "./JobMatch";
import { ManualJob } from "./ManualJob";
import { compareRequirement } from "./cvEvidence";
import {
  formatCreatedAt,
  Icon,
  Loading,
  Notice,
  TaskStatus,
} from "./components";
import type { Fact, Job, JobPage, PostingStatus, Task } from "./types";
import { useRevealTarget } from "./revealElement";
import { useRefreshEffect } from "./useRefreshEffect";

const summaryLabels: Record<string, string> = {
  company_focus: "О компании", industry: "Отрасль", company_size: "Размер компании",
  founded: "Год основания", role_focus: "Фокус роли", experience: "Опыт",
  responsibilities: "Задачи", requirements: "Требования", stack: "Стек", benefits: "Условия",
};

const languageEvidenceLabels: Record<string, string> = {
  required: "Требуются",
  preferred: "Будет плюсом",
  team: "Язык команды",
  company_inferred: "Предположение по компании",
};
const languageNames: Record<string, string> = { ru: "русский", en: "английский", uk: "украинский" };
const postingLabels = { open: "Вакансия открыта", closed: "Вакансия закрыта", unconfirmed: "Не удалось подтвердить оригинал" };
const vacancyPlural = new Intl.PluralRules("ru");
const vacancyUnits = { one: "вакансия", few: "вакансии", many: "вакансий", other: "вакансии", zero: "вакансий", two: "вакансии" };

function CvComparison({ job, facts }: { job: Job; facts: Fact[] }) {
  const groups = [
    ["Обязательные требования", job.details.requirements],
    ["Желательные требования", job.details.preferred_requirements ?? []],
  ] as const;
  return (
    <details className="job-description cv-comparison">
      <summary>Сравнить отдельные требования</summary>
      <p>Сверяем формулировки с подтверждёнными фактами вашего эталона.</p>
      {groups.filter(([, requirements]) => requirements.length).map(([title, requirements]) => (
        <section key={title}>
          <h3>{title}</h3>
          <ul>{requirements.map((requirement, index) => {
            const { label, fact } = compareRequirement(requirement, facts);
            return <li key={index}>
              <p>{requirement}</p>
              <strong>{label}</strong>
              {fact && <blockquote>{fact.text}</blockquote>}
            </li>;
          })}</ul>
        </section>
      ))}
    </details>
  );
}

export function JobCard({
  snapshotId,
  personal = false,
  job,
  tasks,
  hasTemplate,
  cvFacts,
  onProfile,
  onState,
  onTask,
  onContentChange,
  revision,
}: {
  snapshotId?: string;
  personal?: boolean;
  job: Job;
  tasks: Task[];
  hasTemplate: boolean;
  cvFacts?: Fact[];
  onProfile: () => void;
  onState: () => void;
  onTask: () => void;
  onContentChange?: () => void;
  revision: number;
}) {
  const operations = useRef(new Map<string, string>());
  const [busy, setBusy] = useState("");
  const [editingJob, setEditingJob] = useState(false);
  const [checking, setChecking] = useState(false);
  const [postingNotice, setPostingNotice] = useState<PostingStatus | null>(null);
  const [queuedPosting, setQueuedPosting] = useState<Task | null>(null);
  const [needsTemplate, setNeedsTemplate] = useState(false);
  const [requestedDocument, setRequestedDocument] = useState("");
  const [postingFeedback, revealPosting] = useRevealTarget<HTMLDivElement>();
  const [deletingTask, setDeletingTask] = useState("");
  const [error, setError] = useState("");
  const [confirmingApplied, setConfirmingApplied] = useState(false);
  const [chatOpen, setChatOpen] = useState(false);
  const declineApplied = useRef<HTMLButtonElement>(null);
  const [chatDocumentKind, setChatDocumentKind] = useState<
    "cv" | "cover_letter"
  >("cv");
  const documents = [
    ...job.documents.filter(
      (document) => !tasks.some((task) => task.id === document.id),
    ),
    ...tasks.filter(
      (task) =>
        task.job_id === job.id && ["cv", "cover_letter"].includes(task.kind),
    ),
  ];
  const url = safeJobUrl(job.url);
  const qaTypes =
    /\bqa\b|\bquality\b|\btest(?:er|ing)?\b|\bsdet\b|тестиров/i.test(job.title)
      ? job.details.qa_types
      : [];
  useEffect(() => {
    if (!confirmingApplied) return;
    declineApplied.current?.focus();
    const close = (event: KeyboardEvent) => {
      if (event.key === "Escape" && !busy) setConfirmingApplied(false);
    };
    window.addEventListener("keydown", close);
    return () => window.removeEventListener("keydown", close);
  }, [busy, confirmingApplied]);
  async function state(value: { applied?: boolean; archived?: boolean }) {
    if (busy) return false;
    setBusy("state");
    setError("");
    try {
      await request(`/jobs/${encodeURIComponent(job.id)}/state`, {
        method: "PATCH",
        body: value,
      });
      onState();
      return true;
    } catch (failure) {
      setError(errorMessage(failure));
      return false;
    } finally {
      setBusy("");
    }
  }
  async function generate(kind: "cv" | "cover_letter", saved = false) {
    if (!hasTemplate) {
      if (job.manual_version) setNeedsTemplate(true);
      else onProfile();
      return;
    }
    if (busy) return;
    setBusy(kind);
    setError("");
    const operation = saved ? `${kind}:saved` : kind;
    try {
      const task = await request<Task>(`/jobs/${encodeURIComponent(job.id)}/documents`, {
        method: "POST",
        body: {
          kind,
          language: kind === "cv" ? "en" : "auto",
          request_id: operationKey(operations.current, operation),
          ...(personal && url ? { posting_mode: saved ? "saved" : "verify" } : {}),
          ...(snapshotId ? { snapshot_id: snapshotId } : {}),
        },
      });
      forgetOperation(operations.current, operation);
      setRequestedDocument(task.id);
      onTask();
    } catch (failure) {
      forgetOperation(operations.current, operation, failure);
      setError(errorMessage(failure));
    } finally {
      setBusy("");
    }
  }
  async function cancel(taskId: string) {
    setError("");
    try {
      await request(`/tasks/${encodeURIComponent(taskId)}/cancel`, {
        method: "POST",
        body: {},
      });
      onTask();
    } catch (failure) {
      setError(errorMessage(failure));
    }
  }
  async function remove(taskId: string) {
    if (deletingTask) return;
    setDeletingTask(taskId);
    setError("");
    try {
      await request(`/tasks/${encodeURIComponent(taskId)}`, {
        method: "DELETE",
      });
      onTask();
    } catch (failure) {
      setError(errorMessage(failure));
    } finally {
      setDeletingTask("");
    }
  }
  async function checkOriginal() {
    setChecking(true);
    setError("");
    try {
      const data = await request<{ posting?: PostingStatus; task?: Task }>(`/jobs/${encodeURIComponent(job.id)}/check-posting`, {
        method: "POST", body: { request_id: operationKey(operations.current, "posting") },
      });
      forgetOperation(operations.current, "posting");
      if (data.posting) setPostingNotice(data.posting);
      if (data.task) setQueuedPosting(data.task);
      revealPosting();
      onTask();
    } catch (failure) {
      forgetOperation(operations.current, "posting", failure);
      setError(errorMessage(failure));
    } finally {
      setChecking(false);
    }
  }
  const postingTask = tasks.find((task) => task.kind === "posting_check" && task.job_id === job.id) ?? queuedPosting;
  const postingPending = postingTask ? isPending(postingTask.status) : false;
  const posting = job.posting ?? postingNotice;
  const workTime = job.work_time;
  const vacancyDetails = (
    <>
      {(job.published_at || job.updated_at) && (
        <p className="small">
          {job.published_at && `Опубликовано · ${formatCreatedAt(job.published_at)}`}
          {job.published_at && job.updated_at && " · "}
          {job.updated_at && `Обновлено · ${formatCreatedAt(job.updated_at)}`}
        </p>
      )}
      {!job.manual_version && job.match_reasons?.length > 0 && <div className="job-match">
        <span>Почему вакансия в выдаче</span>
        <ul>
          {job.match_reasons.slice(0, 3).map((reason, index) => (
            <li key={`${reason}-${index}`}>{reason}</li>
          ))}
        </ul>
      </div>}
      {!!job.summary?.length && (
        <ul className="posting-summary" aria-label="Кратко о вакансии">
          {job.summary.map((item, index) => (
            <li key={`${item.field}-${index}`}>
              <strong>{summaryLabels[item.field] ?? item.field}</strong>
              <p>{item.value} {safeJobUrl(item.url) && <a href={safeJobUrl(item.url)!} target="_blank" rel="noreferrer" title={item.evidence}>Источник</a>}</p>
            </li>
          ))}
        </ul>
      )}
      {job.language_evidence?.map((item, index) => (
        <p className="small" key={`${item.kind}-${index}`} title={item.evidence}>
          {languageEvidenceLabels[item.kind] ?? "Язык публикации, предположение"}
          {" · "}
          {item.alternatives?.length
            ? item.alternatives.map((group) => group.map((language) => languageNames[language] ?? language).join(" и ")).join(" или ")
            : item.languages.map((language) => languageNames[language] ?? language).join(", ")}
          {item.level && ` · ${item.level}`}
        </p>
      ))}
      {workTime && (
        <p className="small">
          {workTime.needs_review
            ? workTime.zone ? `Часовой пояс · ${workTime.zone} · Проверьте рабочие часы` : "Проверьте рабочие часы"
            : `${workTime.mandatory ? "Обязательные часы" : "Рабочие часы"} · ${workTime.start}–${workTime.end} ${workTime.zone}`}
          {workTime.local_start && workTime.local_end && ` · ваше время ${workTime.local_start.slice(11, 16)}–${workTime.local_end.slice(11, 16)}`}
          {" · "}{workTime.evidence}
        </p>
      )}
      {(qaTypes.length > 0 ||
        (!job.language_evidence && job.details.languages.length > 0) ||
        job.details.programming_languages.length > 0) && (
        <div className="tags">
          {qaTypes.map((type) => (
            <span className="tag tag-qa" key={type}>
              {type}
            </span>
          ))}
          {!job.language_evidence && job.details.languages.map((language) => (
            <span className="tag" key={language}>
              Язык: {language}
            </span>
          ))}
          {job.details.programming_languages.map((language) => (
            <span className="tag" key={language}>
              {language}
            </span>
          ))}
        </div>
      )}
      {(job.details.responsibilities.length > 0 || job.details.requirements.length > 0 || !!job.details.preferred_requirements?.length) && (
        <details className="job-description">
          <summary>Обязанности и требования</summary>
          <div className="job-sections">
            {job.details.responsibilities.length > 0 && (
              <section>
                <h3>Чем предстоит заниматься</h3>
                <ul>
                  {job.details.responsibilities.map((item, index) => (
                    <li key={index}>{item}</li>
                  ))}
                </ul>
              </section>
            )}
            {job.details.requirements.length > 0 && (
              <section>
                <h3>Что понадобится</h3>
                <ul>
                  {job.details.requirements.map((item, index) => (
                    <li key={index}>{item}</li>
                  ))}
                </ul>
              </section>
            )}
            {!!job.details.preferred_requirements?.length && (
              <section>
                <h3>Будет плюсом</h3>
                <ul>
                  {job.details.preferred_requirements.map((item, index) => (
                    <li key={index}>{item}</li>
                  ))}
                </ul>
              </section>
            )}
          </div>
        </details>
      )}
      {job.description && (
        <details className="job-description">
          <summary>
            {job.description_quality === "fragment" ? "Фрагмент описания" : "Полное описание"} <span aria-hidden="true">+</span>
          </summary>
          <p>{job.description}</p>
        </details>
      )}
      {!job.description && (
        <p className="muted small">
          Полное описание пока недоступно. Откройте оригинал вакансии.
        </p>
      )}
      {personal && (
        <div className="posting-check" data-posting-status={posting?.status}>
          <div ref={postingFeedback} role="status">
            <strong>{postingPending ? taskLabel(postingTask!.status, "posting_check") : postingTask?.status === "failed" ? "Проверка прервалась" : posting ? postingLabels[posting.status] : "Статус объявления ещё не проверен."}</strong>
            {!postingPending && (postingTask?.status === "failed" ? <p>{postingTask.error}</p> : posting && <p>{posting.evidence} <time dateTime={posting.checked_at}>{formatCreatedAt(posting.checked_at)}</time></p>)}
          </div>
          <button className="button secondary" type="button" disabled={checking || postingPending}
            onClick={() => void checkOriginal()}>
            {checking ? "Проверяем оригинал…" : posting?.status !== "closed" && (job.description_quality === "fragment" || job.description_quality === "missing")
              ? "Найти полное описание" : "Проверить объявление"}
          </button>
        </div>
      )}
    </>
  );
  return (
    <article
      className={`job-card${personal ? " job-card-compact" : ""}${job.applied_at ? " job-applied" : ""}`}
      aria-label={job.title}
    >
      <div className="job-topline">
        <div className="company-line">
          <span className="company-avatar">
            {job.company.slice(0, 1).toUpperCase() || "Q"}
          </span>
          <div className="company-details">
            <span>{job.company || "Компания не указана"}</span>
            {job.location && <span className="job-location">{job.location}</span>}
            {job.russian_company && <span className="job-location">Компания из России</span>}
          </div>
        </div>
        {job.applied_at && (
          <span className="applied-badge">
            <Icon name="check" size={14} />
            Отклик отправлен
          </span>
        )}
      </div>
      <div className="job-title-row">
        <h2>{job.title}</h2>
        {job.salary && <span className="salary">{job.salary}</span>}
      </div>
      {job.freshness && job.freshness !== "legacy" && (
        <p className="job-freshness">
          {job.freshness === "retained"
            ? "Сохранённая вакансия: источник недоступен"
            : job.freshness === "unconfirmed"
              ? "Не подтверждена в последнем ограниченном фиде; закрытие не установлено"
            : job.source ? `Источник · ${job.source}` : "Получена из источника"}
          {job.fetched_at && ` · ${formatCreatedAt(job.fetched_at)}`}
          {job.location_status === "unknown" && " · Географию нужно проверить"}
        </p>
      )}
      {!personal && vacancyDetails}
      {needsTemplate && (
        <Notice tone="info" reveal>
          Для документов нужен подтверждённый шаблон CV. Вакансия сохранена в разделе «Добавленные вручную».
          <button type="button" className="text-button" onClick={onProfile}>Открыть профиль</button>
        </Notice>
      )}
      {job.manual_version && <button className="text-button" type="button" onClick={() => setEditingJob(true)}>Изменить вакансию</button>}
      {editingJob && (
        <ManualJob job={job} onClose={() => setEditingJob(false)}
          onSave={() => { setEditingJob(false); onContentChange?.(); }} />
      )}
      {job.needs_refresh && (
        <Notice>
          Историческая вакансия без описания. Обновите её перед генерацией.
        </Notice>
      )}
      {error && !confirmingApplied && <Notice reveal={error}>{error}</Notice>}
      <div className="job-actions">
        {url && (
          <a
            className={`button primary vacancy-link${busy ? " link-disabled" : ""}`}
            href={url}
            target="_blank"
            rel="noopener noreferrer"
            aria-disabled={!!busy}
            onClick={(event) => {
              if (busy) {
                event.preventDefault();
                return;
              }
              setConfirmingApplied(true);
            }}
          >
            Перейти на страницу вакансии
            <Icon name="arrow" size={16} />
          </a>
        )}
        <button
          className={`button ${url ? "secondary" : "primary"}`}
          disabled={
            !!busy ||
            !!job.needs_refresh ||
            documents.some(
              (task) => task.kind === "cv" && isPending(task.status),
            )
          }
          onClick={() => void generate("cv")}
        >
          <Icon name="file" size={16} />
          {busy === "cv" ? "Создаём задание…" : "Сделать CV"}
        </button>
        <button
          className="button secondary"
          disabled={
            !!busy ||
            !!job.needs_refresh ||
            documents.some(
              (task) => task.kind === "cover_letter" && isPending(task.status),
            )
          }
          onClick={() => void generate("cover_letter")}
        >
          {busy === "cover_letter"
            ? "Создаём задание…"
            : "Сделать кавер леттер"}
        </button>
        {!url && (
          <span className="muted small">Ссылка недоступна</span>
        )}
      </div>
      <footer className="job-footer">
        <button
          className="text-button reject-button"
          disabled={!!busy}
          onClick={() => void state({ archived: !job.archived_at })}
        >
          <Icon name={job.archived_at ? "refresh" : "close"} size={14} />
          {job.archived_at ? "Вернуть из архива" : "Не подходит"}
        </button>
        {job.applied_at && (
          <button
            className="text-button"
            disabled={!!busy}
            onClick={() => void state({ applied: false })}
          >
            Отменить отметку об отклике
          </button>
        )}
      </footer>
      <JobMatch assessment={job.match_assessment} hasTemplate={hasTemplate}>
        {!!cvFacts?.length && (job.details.requirements.length > 0 || !!job.details.preferred_requirements?.length)
          && <CvComparison job={job} facts={cvFacts} />}
      </JobMatch>
      {documents.length > 0 && (
        <div className="document-tasks">
          {documents.map((task) => (
            <TaskStatus
              key={task.id}
              task={task}
              reveal={task.id === requestedDocument}
              onDiscuss={() => {
                setChatDocumentKind(task.kind as "cv" | "cover_letter");
                setChatOpen(true);
              }}
              onCancel={() => void cancel(task.id)}
              onDelete={() => void remove(task.id)}
              deleting={deletingTask === task.id}
              onUseSaved={task.result?.posting_confirmation && job.description.length >= 40
                ? () => void generate(task.kind as "cv" | "cover_letter", true) : undefined}
            />
          ))}
        </div>
      )}
      {personal && (
        <details className="job-card-details">
          <summary>Подробнее о вакансии</summary>
          {vacancyDetails}
        </details>
      )}
      {chatOpen && (
        <Chat
          snapshotId={snapshotId}
          jobId={job.id}
          documentKind={chatDocumentKind}
          verifyOriginal={personal && !!url}
          revision={revision}
          onGenerated={onTask}
          onClose={() => setChatOpen(false)}
        />
      )}
      {confirmingApplied && (
        <div className="modal-backdrop">
          <section
            className="confirmation-modal"
            role="dialog"
            aria-modal="true"
            aria-labelledby={`applied-question-${job.id}`}
          >
            <p>Статус вакансии</p>
            <h2 id={`applied-question-${job.id}`}>Ты откликнулся?</h2>
            <p className="muted">
              Если да, вакансия перейдёт из общего списка во вкладку Applied.
            </p>
            {error && <Notice reveal={error}>{error}</Notice>}
            <div className="confirmation-actions">
              <button
                type="button"
                className="button primary"
                disabled={!!busy}
                onClick={async () => {
                  if (await state({ applied: true })) {
                    setConfirmingApplied(false);
                  }
                }}
              >
                {busy ? "Сохраняем…" : "Да"}
              </button>
              <button
                ref={declineApplied}
                type="button"
                className="button secondary"
                disabled={!!busy}
                onClick={() => setConfirmingApplied(false)}
              >
                Нет
              </button>
            </div>
          </section>
        </div>
      )}
    </article>
  );
}

export function Jobs({
  personal = false,
  tab,
  onManual,
  onBrowse,
  listingPage,
  onPageChange,
  revision,
  tasks,
  hasTemplate,
  cvFacts,
  onProfile,
  onTask,
}: {
  personal?: boolean;
  tab: "active" | "applied" | "archive" | "manual";
  onManual?: () => void;
  onBrowse?: () => void;
  listingPage?: number;
  onPageChange?: (page: number, replace?: boolean) => void;
  revision: number;
  tasks: Task[];
  hasTemplate: boolean;
  cvFacts?: Fact[];
  onProfile: () => void;
  onTask: () => void;
}) {
  const [localPage, setLocalPage] = useState(1);
  const page = listingPage ?? localPage;
  const setPage = useCallback((next: number, replace?: boolean) => {
    if (onPageChange) onPageChange(next, replace);
    else setLocalPage(next);
  }, [onPageChange]);
  const [run, setRun] = useState("");
  const snapshot = useRef("");
  const [result, setResult] = useState<JobPage | null>(null);
  const [refresh, setRefresh] = useState(0);
  const [error, setError] = useState<{ message: string; reveal?: boolean } | null>(null);
  const [loading, setLoading] = useState(true);
  const searchOperations = useRef(new Map<string, string>());
  const [addJob, setAddJob] = useState(false);
  const [manualFeedback, setManualFeedback] = useState("");
  const [searching, setSearching] = useState(false);
  const [cancelingSearch, setCancelingSearch] = useState(false);
  const [dismissedSearchId, setDismissedSearchId] = useState("");
  const [startedSearch, setStartedSearch] = useState<Task | null>(null);
  const [refreshingSearch, setRefreshingSearch] = useState(false);
  const displayedSearch = useRef("");
  const [undo, setUndo] = useState(false);
  const [listMeta, revealList] = useRevealTarget<HTMLDivElement>(true);

  const loadJobs = useCallback(async (signal: AbortSignal) => {
    setLoading(true);
    const query = new URLSearchParams({
      tab,
      page: String(page),
      page_size: "10",
    });
    if (snapshot.current) query.set("snapshot_id", snapshot.current);
    if (run) query.set("run_id", run);
    try {
      let data = await request<JobPage>(`/jobs?${query}`, { signal });
      if (!signal.aborted && tab === "active" && page === 1 && !run && snapshot.current
        && data.latest_run_id && data.search_run?.id !== data.latest_run_id) {
        query.delete("snapshot_id");
        data = await request<JobPage>(`/jobs?${query}`, { signal });
      }
      if (signal.aborted) return;
      setError(null);
      if (data.pages > 0 && page > data.pages) {
        setPage(data.pages, true);
        return;
      }
      setResult(data);
      snapshot.current = data.snapshot_id;
    } catch (failure) {
      if (!signal.aborted) setError({ message: errorMessage(failure) });
    } finally {
      if (!signal.aborted) {
        setLoading(false);
        setRefreshingSearch(false);
      }
    }
  }, [tab, page, run, refresh, setPage]);
  useRefreshEffect(loadJobs, revision);

  async function search() {
    setSearching(true);
    setError(null);
    try {
      const task = await request<Task>("/search-runs", {
        method: "POST",
        body: { request_id: operationKey(searchOperations.current, "search") },
      });
      forgetOperation(searchOperations.current, "search");
      setStartedSearch(task);
      onTask();
    } catch (failure) {
      forgetOperation(searchOperations.current, "search", failure);
      setError({ message: errorMessage(failure), reveal: true });
    } finally {
      setSearching(false);
    }
  }
  function changed() {
    setRefresh((value) => value + 1);
    setUndo(true);
  }
  function fresh() {
    setRun("");
    snapshot.current = "";
    setPage(1);
    setRefresh((value) => value + 1);
    setStartedSearch(null);
  }
  function openPage(next: number) {
    setPage(next);
    revealList();
  }
  const latestSearch = tasks.find((task) => task.kind === "search");
  const previousProblem = personal && latestSearch && ["failed", "cancelled"].includes(latestSearch.status)
    && latestSearch.id !== dismissedSearchId ? latestSearch : null;
  const currentSearch = tasks.find((task) => task.id === startedSearch?.id) ?? startedSearch ?? previousProblem;
  const searchResult = currentSearch?.result;
  const unpublished = searchResult?.published === false;
  const searchTask = tasks.find(
    (task) => task.kind === "search" && isPending(task.status),
  ) ?? (currentSearch && isPending(currentSearch.status) ? currentSearch : null);
  const completedSearch = tab === "active" && currentSearch?.status === "ready" && !unpublished
    ? currentSearch.id : "";
  const showSearchSkeleton = tab === "active" && (searching || refreshingSearch
    || (searchTask && (searchTask.id === startedSearch?.id
      || (!run && page === 1 && searchTask.status === "running")))
    || (!!completedSearch && displayedSearch.current !== completedSearch) || (loading && !result));

  useEffect(() => {
    if (!completedSearch || displayedSearch.current === completedSearch) return;
    displayedSearch.current = completedSearch;
    snapshot.current = "";
    setRefreshingSearch(true);
    setRun("");
    setPage(1, true);
    setRefresh((value) => value + 1);
  }, [completedSearch, setPage]);
  async function cancelSearch(task: Task) {
    setCancelingSearch(true);
    setError(null);
    try {
      const response = await request<Task>(`/tasks/${encodeURIComponent(task.id)}/cancel`, { method: "POST" });
      setStartedSearch(response);
      onTask();
    } catch (failure) {
      setError({ message: errorMessage(failure), reveal: true });
    } finally {
      setCancelingSearch(false);
    }
  }
  function dismissSearch(task: Task) {
    setDismissedSearchId(task.id);
    setStartedSearch(null);
  }
  const headings = {
    active: {
      title: "Подходящие вакансии",
    },
    applied: {
      title: "Отклики",
      description: "Вакансии, на которые вы уже откликнулись.",
    },
    manual: {
      title: "Добавленные вручную",
      description: "Вакансии, которые вы сохранили по ссылке или описанию.",
    },
    archive: {
      title: "Архив вакансий",
      description: "Вакансии, которые вы отложили. Любую можно вернуть.",
    },
  }[tab];
  return (
    <div>
      <div className="page-heading">
        <div>
          <h1>
            {headings.title}
          </h1>
          {"description" in headings && <p className="muted">{headings.description}</p>}
        </div>
        {tab === "active" && (
          <button
            className="button secondary refresh-button"
            data-tour-target="refresh"
            onClick={() => void search()}
            disabled={searching || !!searchTask}
          >
            <Icon name="refresh" size={16} />
            {searchTask ? taskLabel(searchTask.status, "search") : searching ? "Запускаем поиск…" : "Обновить поиск"}
          </button>
        )}
      </div>
      {tab === "active" && searchTask && (
        <button type="button" className="text-button" disabled={cancelingSearch}
          onClick={() => void cancelSearch(searchTask)}>Отменить поиск</button>
      )}
      {personal && (tab === "active" || tab === "manual") && (
        <div className="job-list-actions">
          <button type="button" className="button secondary" onClick={() => setAddJob(true)}>Добавить вакансию</button>
          {tab === "active" && onManual && (
            <button type="button" className="text-button" onClick={onManual}>Добавленные вручную</button>
          )}
        </div>
      )}
      {addJob && (
        <ManualJob onClose={() => setAddJob(false)} onSave={(_, existing) => {
          setAddJob(false);
          setManualFeedback(existing ? "Эта вакансия уже добавлена." : "Вакансия сохранена.");
          if (tab === "active" && onManual) onManual();
          else fresh();
        }} />
      )}
      {manualFeedback && <Notice tone="success" reveal={manualFeedback}>{manualFeedback}</Notice>}
      {!showSearchSkeleton && <div className="list-meta" ref={listMeta} tabIndex={-1}>
        <span>
          {result ? `${result.total} ${vacancyUnits[vacancyPlural.select(result.total)]}` : "Ваши вакансии"}
          {result && result.pages > 1 && <><span className="dot-separator">·</span>По 10 на странице</>}
        </span>
        {tab === "active" && <span>
          {result?.last_search_at
            ? `Последний поиск: ${formatCreatedAt(result.last_search_at)}`
            : "Поиск ещё не завершался"}
          {result?.snapshot_at &&
            result.last_search_at &&
            new Date(result.snapshot_at).getTime() <
              new Date(result.last_search_at).getTime() &&
            " · Просматривается сохранённый снимок"}
          {result?.schedule && <small className="search-freshness-schedule">{result.schedule.enabled
            ? `Следующее автообновление · ${formatCreatedAt(new Date(result.schedule.next_run_at * 1000).toISOString())}`
            : "Автоматическое обновление выключено"}</small>}
        </span>}
      </div>}
      {error && (
        <Notice reveal={error.reveal ? error.message : false}>
          {error.message}
          <button className="text-button" onClick={fresh}>
            Повторить
          </button>
        </Notice>
      )}
      {tab === "active" && !showSearchSkeleton && result?.criteria_changed && <Notice tone="info">
        Критерии изменились. Сейчас показана выдача по прежним настройкам.
        <button type="button" className="text-button" onClick={() => void search()} disabled={searching || !!searchTask}>
          Запустить поиск с этими настройками
        </button>
      </Notice>}
      {!showSearchSkeleton && (run ||
        (result?.latest_run_id &&
          result.search_run?.id !== result.latest_run_id)) && (
        <Notice tone="info">
          Просматривается сохранённый запуск.
          <button className="text-button" onClick={fresh}>
            Показать текущую выдачу
          </button>
        </Notice>
      )}
      {tab === "active" && currentSearch?.status === "failed" && (
        <Notice reveal={currentSearch.id === startedSearch?.id} onClose={() => dismissSearch(currentSearch)}>
          {currentSearch.error || "Не удалось завершить поиск. Попробуйте запустить его ещё раз."}
          {searchResult?.outcome === "failed" && result?.last_search_at && " Показана предыдущая выдача."}
          {searchResult?.outcome === "failed" && (
            <button className="text-button" disabled={searching || !!searchTask} onClick={() => void search()}>
              Повторить поиск
            </button>
          )}
        </Notice>
      )}
      {tab === "active" && currentSearch?.status === "cancelled" && (
        <Notice tone="info" reveal={currentSearch.id === startedSearch?.id} onClose={() => dismissSearch(currentSearch)}>Поиск отменён.</Notice>
      )}
      {tab === "active" && !showSearchSkeleton && currentSearch?.status === "ready" && (
        <Notice tone="info" reveal={currentSearch.id === startedSearch?.id}>
          {unpublished ? "Настройки изменились во время поиска. Результаты сохранены в истории."
              : searchResult?.outcome === "partial" ? "Поиск завершён частично. Доступные результаты сохранены."
                : searchResult?.outcome === "empty" ? "Поиск завершён. Совпадений по вашим критериям нет."
                  : "Поиск завершён."}
        </Notice>
      )}
      {undo && (
        <Notice tone="success" reveal onClose={() => setUndo(false)}>
          Изменения сохранены.
        </Notice>
      )}
      {showSearchSkeleton ? (
        <div className="search-loading">
          <p className="search-loading-status" role="status">
            {searching ? "Запускаем поиск вакансий…" : searchTask ? "Поиск запущен. Проверяем источники и подбираем вакансии…" : "Загружаем выдачу…"}
          </p>
          <div className="job-list" aria-busy="true" aria-hidden="true">
            {[1, 2, 3].map((card) => <div className="job-card job-card-compact job-skeleton" key={card}>
              <div className="job-skeleton-company"><span /><span /></div>
              <span className="job-skeleton-title" />
              <span className="job-skeleton-meta" />
              <div className="job-skeleton-actions"><span /><span /><span /></div>
              <span className="job-skeleton-footer" />
              <div className="job-fit job-fit-summary">
                <span className="job-skeleton-fit-badge" />
                <span className="job-skeleton-fit-label" />
                <span className="job-skeleton-fit-button" />
              </div>
            </div>)}
          </div>
        </div>
      ) : loading && !result ? (
        <Loading text="Подбираем ваше рабочее пространство…" />
      ) : result && result.items.length === 0 ? (
        <div className="empty-state">
          <div className="round-icon">
            <Icon
              name={
                tab === "active"
                  ? "jobs"
                  : tab === "applied"
                    ? "applied"
                    : "archive"
              }
              size={28}
            />
          </div>
          <h2>
            {tab === "active"
              ? searchResult?.outcome === "failed" && !result.last_search_at ? "Выдача пока недоступна"
                : result.last_search_at ? "Подходящих вакансий пока нет" : "Начните поиск"
              : tab === "applied"
                ? "Откликов пока нет"
                : tab === "manual" ? "Добавленных вручную вакансий пока нет" : "В архиве пока пусто"}
          </h2>
          <p>
            {tab === "active"
              ? searchResult?.outcome === "failed" && !result.last_search_at ? "Повторите поиск, чтобы загрузить вакансии."
                : result.last_search_at ? "Обновите поиск или измените критерии в настройках." : "Запустите поиск, чтобы получить актуальные вакансии."
              : tab === "applied"
                ? "После подтверждения отклика вакансия появится здесь."
                : tab === "manual" ? "Добавьте вакансию по ссылке или вставьте её описание."
                  : "Здесь будут вакансии, для которых вы выбрали «Не подходит»."}
          </p>
          {tab === "active" && (
            <button
              className="button primary"
              disabled={searching || !!searchTask}
              onClick={() => void search()}
            >
              Найти вакансии
              <Icon name="arrow" />
            </button>
          )}
          {(tab === "applied" || tab === "archive") && onBrowse && (
            <button type="button" className="button primary" onClick={onBrowse}>Перейти к вакансиям</button>
          )}
        </div>
      ) : (
        result && (
          <>
            <div
              className={`job-list${loading ? " list-loading" : ""}`}
              aria-busy={loading}
            >
              {result.items.map((job) => (
                <JobCard
                personal={personal}
                  key={`${result.snapshot_id}:${job.id}`}
                  snapshotId={result.snapshot_id}
                  job={job}
                  tasks={tasks}
                  hasTemplate={hasTemplate}
                  cvFacts={cvFacts}
                  onProfile={onProfile}
                  onState={changed}
                  onContentChange={fresh}
                  onTask={onTask}
                  revision={revision}
                />
              ))}
            </div>
            {result.pages > 1 && (
              <nav className="pagination" aria-label="Пагинация вакансий">
                <span>
                  Страница {page} из {result.pages}
                </span>
                <div>
                  <button
                    className="page-button"
                    disabled={page === 1 || loading}
                    onClick={() => openPage(page - 1)}
                    aria-label="Предыдущая страница"
                  >
                    ←
                  </button>
                  {Array.from({ length: result.pages }, (_, index) => index + 1)
                    .filter(
                      (number) =>
                        number === 1 ||
                        number === result.pages ||
                        Math.abs(number - page) <= 1,
                    )
                    .map((number, index, numbers) => (
                      <span key={number}>
                        {index > 0 && number - numbers[index - 1] > 1 && (
                          <span className="page-ellipsis">…</span>
                        )}
                        <button
                          className={`page-button${number === page ? " current" : ""}`}
                          aria-label={`Страница ${number}`}
                          aria-current={number === page ? "page" : undefined}
                          disabled={loading}
                          onClick={() => openPage(number)}
                        >
                          {number}
                        </button>
                      </span>
                    ))}
                  <button
                    className="page-button"
                    disabled={page === result.pages || loading}
                    onClick={() => openPage(page + 1)}
                    aria-label="Следующая страница"
                  >
                    →
                  </button>
                </div>
              </nav>
            )}
          </>
        )
      )}
      {tab === "active" && !showSearchSkeleton && result?.search_run && <SearchDiagnostics run={result.search_run} visibleCount={result.total} />}
      {personal && tab === "active" && (
        <SearchHistory
          revision={revision + refresh}
          onSelect={(id) => {
            setRun(id);
            snapshot.current = "";
            openPage(1);
            setStartedSearch(null);
          }}
        />
      )}
      {tab === "active" && !showSearchSkeleton && result?.search_run && <SearchRunSummary run={result.search_run} />}
    </div>
  );
}
