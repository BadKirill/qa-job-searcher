import { useId, useState, type ReactNode } from "react";
import { useRevealTarget } from "./revealElement";
import type { JobMatchAssessment, JobMatchBlock } from "./types";
import "./job-match.css";

const bandByScore = [
  "unknown", "poor", "poor", "low", "below", "average", "above", "good", "good", "excellent", "excellent",
] as const;

const bandLabels = {
  unknown: "Недостаточно данных",
  poor: "Плохое совпадение",
  low: "Низкое совпадение",
  below: "Совпадение ниже среднего",
  average: "Среднее совпадение",
  above: "Совпадение выше среднего",
  good: "Хорошее совпадение",
  excellent: "Очень хорошее совпадение",
};

const blockLabels: Record<JobMatchBlock["key"], string> = {
  role: "Роль",
  experience: "Опыт работы",
  skills: "Навыки",
  languages: "Языки",
};

const blockRequirementLabels = {
  met: "Обязательные требования подтверждены",
  below: "Обязательное требование не выполнено",
  unconfirmed: "Обязательное требование не подтверждено",
};

const summaryRequirementLabels = {
  below: "Есть невыполненные обязательные требования",
  unconfirmed: "Есть обязательные требования без подтверждения",
};

function ScoreBadge({ score, total = false, average = false }: {
  score: number | null;
  total?: boolean;
  average?: boolean;
}) {
  const band = average ? "unknown" : bandByScore[score ?? 0];
  const label = average ? "Среднее по оценённым блокам" : bandLabels[band];
  const value = score === null ? label : `${average ? "Среднее " : ""}${score} из 10`;
  return (
    <span
      className="job-fit-score"
      data-band={band}
      role="img"
      aria-label={total || score === null ? value : `${value}. ${label}`}
      title={label}
    >
      {score === null ? "—" : total ? `${score}/10` : score}
    </span>
  );
}

function Evidence({ label, entries, empty }: { label: string; entries: string[]; empty: string }) {
  return (
    <div className="job-fit-evidence">
      <dt>{label}</dt>
      <dd>
        {entries.length > 0
          ? <ul>{entries.map((entry, index) => <li key={index}>{entry}</li>)}</ul>
          : <span className="muted">{empty}</span>}
      </dd>
    </div>
  );
}

function MatchBlock({ block, headingId, targetRole }: {
  block: JobMatchBlock;
  headingId: string;
  targetRole?: string | null;
}) {
  return (
    <section className="job-fit-block" aria-labelledby={headingId}>
      <div className="job-fit-block-heading">
        <h3 id={headingId}>{blockLabels[block.key]}</h3>
        {targetRole && <p className="job-fit-target">Целевая роль: {targetRole}</p>}
        {block.required_status && <p className="job-fit-requirement" data-requirement={block.required_status}>
          {blockRequirementLabels[block.required_status]}
        </p>}
      </div>
      <dl className="job-fit-values">
        <Evidence label="В вашем CV" entries={block.cv} empty="Подтверждённых сведений нет" />
        <Evidence label="В вакансии" entries={block.vacancy} empty="В описании не указано" />
      </dl>
      <ScoreBadge score={block.score} />
      <p className="job-fit-explanation">{block.explanation}</p>
    </section>
  );
}

export function JobMatch({ assessment, hasTemplate, children }: {
  assessment?: JobMatchAssessment;
  hasTemplate: boolean;
  children?: ReactNode;
}) {
  const panelId = useId();
  const [open, setOpen] = useState(false);
  const [panelStart, revealPanel] = useRevealTarget<HTMLDivElement>();
  const score = assessment?.score ?? null;
  const blocks = assessment?.blocks ?? [];
  const unchecked = assessment?.unchecked_requirements ?? [];
  const scored = blocks.filter((block) => block.score !== null);
  const roleOnly = score === null && scored.length === 1 && scored[0].key === "role";
  const belowRequired = blocks.some((block) => block.required_status === "below");
  const unconfirmedRequired = unchecked.length > 0 || blocks.some((block) => block.required_status === "unconfirmed");
  const requirementIssue = belowRequired ? "below" : unconfirmedRequired ? "unconfirmed" : undefined;
  const average = score !== null && !!requirementIssue;
  const status = requirementIssue ? summaryRequirementLabels[requirementIssue]
    : roleOnly ? "Оценена только роль" : bandLabels[bandByScore[score ?? 0]];

  return (
    <div className="job-fit">
      <div className="job-fit-summary">
        <div className="job-fit-average">
          <ScoreBadge score={score} total average={average} />
          {average && <span aria-hidden="true">Среднее</span>}
        </div>
        <div className="job-fit-status">
          <strong>Совпадение с CV</strong>
          <span className="job-fit-outcome" data-requirement={requirementIssue}>{status}</span>
          {scored.length > 0 && <span className="job-fit-coverage">Оценено {scored.length} из {blocks.length} блоков</span>}
        </div>
        <button
          className="button secondary"
          type="button"
          aria-expanded={open}
          aria-controls={panelId}
          onClick={() => {
            setOpen(!open);
            if (!open) revealPanel();
          }}
        >
          {open ? "Скрыть оценку по блокам" : "Показать оценку по блокам"}
        </button>
      </div>
      <section id={panelId} className="job-fit-panel" aria-label="Оценка совпадения" hidden={!open}>
        {open && <>
          <div ref={panelStart} className="job-fit-calculation">
            {score !== null
              ? <>
                <p>Общий балл — среднее оценённых блоков с округлением до целого. В расчёте {scored.length} из {blocks.length} блоков.</p>
                <p className="job-fit-formula">({scored.map((block) => block.score).join(" + ")}) ÷ {scored.length} → {score} из 10</p>
              </>
              : <p>{!hasTemplate ? "Для оценки загрузите и подтвердите CV в профиле."
                : roleOnly ? "Оценка роли показана отдельно. Для общего балла нужны данные по требованиям вакансии."
                  : "Общий балл появится, когда будет достаточно данных для сравнения."}</p>}
          </div>
          {blocks.map((block) => <MatchBlock
            key={block.key}
            block={block}
            headingId={`${panelId}-${block.key}`}
            targetRole={block.key === "role" ? assessment?.target_role : null}
          />)}
          {unchecked.length > 0 && <section className="job-fit-unchecked" aria-labelledby={`${panelId}-unchecked`}>
            <h3 id={`${panelId}-unchecked`}>Требования для ручной проверки</h3>
            <ul>{unchecked.map((requirement) => <li key={requirement}>{requirement}</li>)}</ul>
          </section>}
          {children}
        </>}
      </section>
    </div>
  );
}
