import { useId, useState, type ReactNode } from "react";
import { Icon } from "./components";
import { useRevealTarget } from "./revealElement";
import { useLocale, type Translate } from "./locale";
import type { JobMatchAssessment, JobMatchBlock, JobSkillRequirement } from "./types";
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

const skillStatusLabels: Record<JobSkillRequirement["status"], string> = {
  met: "Подтверждено",
  partial: "Частично подтверждено",
  unconfirmed: "Сведений недостаточно",
};

function ScoreBadge({ score, total = false, average = false }: {
  score: number | null;
  total?: boolean;
  average?: boolean;
}) {
  const { t } = useLocale();
  const band = average ? "unknown" : bandByScore[score ?? 0];
  const label = t(average ? "Среднее по оценённым блокам" : bandLabels[band]);
  const value = score === null ? label : t(average ? "Среднее {0} из 10" : "{0} из 10", score);
  return (
    <span
      className="job-fit-score"
      data-band={band}
      role="img"
      aria-label={total || score === null ? value : `${value}. ${label}`}
      title={label}
    >
      <svg aria-hidden="true" viewBox="0 0 48 48" fill="none" strokeWidth="3.5">
        <circle cx="24" cy="24" r="22" stroke="var(--border)" />
        {score !== null && (
          <circle cx="24" cy="24" r="22" stroke="currentColor" strokeLinecap="round"
            pathLength="10" strokeDasharray={`${score} 10`} transform="rotate(-90 24 24)" />
        )}
      </svg>
      {score === null ? "—" : total ? `${score}/10` : score}
    </span>
  );
}

function EvidenceEntries({ entries, empty }: { entries: string[]; empty: string }) {
  return entries.length > 0
    ? <ul>{entries.map((entry, index) => <li key={index}>{entry}</li>)}</ul>
    : <span className="muted">{empty}</span>;
}

function Evidence({ label, entries, empty }: { label: string; entries: string[]; empty: string }) {
  return (
    <div className="job-fit-evidence">
      <dt>{label}</dt>
      <dd><EvidenceEntries entries={entries} empty={empty} /></dd>
    </div>
  );
}

function SkillRequirements({ requirements }: { requirements: JobSkillRequirement[] }) {
  const { t } = useLocale();
  const cvLabel = t("В вашем CV");
  const vacancyLabel = t("В вакансии");
  return (
    <table className="job-fit-skill-requirements" role="table" aria-label={t("Сопоставление навыков")}>
      <thead role="rowgroup">
        <tr role="row">
          <th role="columnheader" scope="col">{cvLabel}</th>
          <th role="columnheader" scope="col">{vacancyLabel}</th>
        </tr>
      </thead>
      <tbody role="rowgroup">
        {requirements.map(({ requirement, status, cv, optional, explanation }, index) => (
          <tr key={index} role="row">
            <td className="job-fit-evidence" role="cell">
              <span className="job-fit-skill-label" aria-hidden="true">{cvLabel}</span>
              <EvidenceEntries entries={cv} empty={t("Подтверждённых сведений нет")} />
              {explanation && <MatchExplanation className="job-fit-skill-explanation" explanation={explanation} />}
            </td>
            <td className="job-fit-evidence" role="cell">
              <span className="job-fit-skill-label" aria-hidden="true">{vacancyLabel}</span>
              {requirement}
              <p className="job-fit-skill-status">
                {optional && <span className="muted">{t("Желательно")} · </span>}
                <strong data-status={status}>{t(skillStatusLabels[status])}</strong>
              </p>
            </td>
          </tr>
        ))}
      </tbody>
    </table>
  );
}

function translatedExplanation(explanation: string, t: Translate) {
  return explanation.split(/(?<=\.)\s+/).map((sentence) => {
    const role = /^Оценивается выбранная роль «(.+)»\.$/.exec(sentence);
    if (role) return t("Оценивается выбранная роль «{0}».", role[1]);
    const inferredRole = /^Из заголовка выделена роль «(.+)»\.$/.exec(sentence);
    if (inferredRole) return t("Из заголовка выделена роль «{0}».", inferredRole[1]);
    const skills = /^Полностью подтверждено (\d+) из (\d+) групп навыков \((обязательных|желательных|из задач|из описания)\)\.$/.exec(sentence);
    if (skills) return t("Полностью подтверждено {0} из {1} групп навыков (" + skills[3] + ").", skills[1], skills[2]);
    const partial = /^С учётом частичных совпадений зачтено (\d+[.,]\d+) групп\.$/.exec(sentence);
    return partial ? t("С учётом частичных совпадений зачтено {0} групп.", partial[1]) : t(sentence);
  }).join(" ");
}

export function MatchExplanation({ explanation, className }: { explanation: string; className?: string }) {
  const { locale, t } = useLocale();
  return <p className={className}>{locale === "ru" ? explanation : translatedExplanation(explanation, t)}</p>;
}

function MatchBlock({ block, headingId, targetRole }: {
  block: JobMatchBlock;
  headingId: string;
  targetRole?: string | null;
}) {
  const { t } = useLocale();
  const requirements = block.skill_requirements;
  return (
    <section className="job-fit-block" aria-labelledby={headingId}>
      <ScoreBadge score={block.score} />
      <div className="job-fit-block-heading">
        <h3 id={headingId}>{t(blockLabels[block.key])}</h3>
        {targetRole && <p className="job-fit-target">{t("Целевая роль: {0}", targetRole)}</p>}
        {block.required_status && <p className="job-fit-requirement" data-requirement={block.required_status}>
          {t(blockRequirementLabels[block.required_status])}
        </p>}
      </div>
      <MatchExplanation className="job-fit-explanation" explanation={block.explanation} />
      {requirements?.length
        ? <SkillRequirements requirements={requirements} />
        : <dl className="job-fit-values">
          <Evidence label={t("В вашем CV")} entries={block.cv} empty={t("Подтверждённых сведений нет")} />
          <Evidence label={t("В вакансии")} entries={block.vacancy} empty={t("В описании не указано")} />
        </dl>}
    </section>
  );
}

export function JobMatch({ assessment, hasTemplate, belowThreshold, children }: {
  assessment?: JobMatchAssessment;
  hasTemplate: boolean;
  belowThreshold?: boolean;
  children?: ReactNode;
}) {
  const { t } = useLocale();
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
        <ScoreBadge score={score} total average={average} />
        <div className="job-fit-status">
          <div className="job-fit-title">
            <strong>{t("Совпадение с CV")}</strong>
            {average && <span aria-hidden="true">{t("Средний балл")}</span>}
          </div>
          <span className="job-fit-outcome" data-requirement={requirementIssue}>{t(status)}</span>
          {score !== null && belowThreshold && <span className="job-fit-coverage">{t("Ниже вашего порога")}</span>}
          {scored.length > 0 && <span className="job-fit-coverage">{t("Оценено {0} из {1} блоков", scored.length, blocks.length)}</span>}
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
          {t(open ? "Скрыть оценку по блокам" : "Показать оценку по блокам")}
          <Icon name="chevron" size={16} />
        </button>
      </div>
      <section id={panelId} className="job-fit-panel" aria-label={t("Оценка совпадения")} hidden={!open}>
        {open && <>
          <div ref={panelStart} className="job-fit-calculation">
            {score !== null
              ? <>
                <p>{t("Общий балл — среднее оценённых блоков с округлением до целого. В расчёте {0} из {1} блоков.", scored.length, blocks.length)}</p>
                <p className="job-fit-formula">({scored.map((block) => block.score).join(" + ")}) ÷ {scored.length} → {t("{0} из 10", score)}</p>
              </>
              : <p>{t(!hasTemplate ? "Для оценки загрузите и подтвердите CV в профиле."
                : roleOnly ? "Оценка роли показана отдельно. Для общего балла нужны данные по требованиям вакансии."
                  : "Общий балл появится, когда будет достаточно данных для сравнения.")}</p>}
          </div>
          {blocks.map((block) => <MatchBlock
            key={block.key}
            block={block}
            headingId={`${panelId}-${block.key}`}
            targetRole={block.key === "role" ? assessment?.target_role : null}
          />)}
          {unchecked.length > 0 && <section className="job-fit-unchecked" aria-labelledby={`${panelId}-unchecked`}>
            <h3 id={`${panelId}-unchecked`}>{t("Требования для ручной проверки")}</h3>
            <ul>{unchecked.map((requirement) => <li key={requirement}>{requirement}</li>)}</ul>
          </section>}
          {children}
        </>}
      </section>
    </div>
  );
}
