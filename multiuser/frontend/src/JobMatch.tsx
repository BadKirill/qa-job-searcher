import { useId, useState, type ReactNode } from "react";
import { useRevealTarget } from "./revealElement";
import { useLocale, type Translate } from "./locale";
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

function translatedExplanation(explanation: string, t: Translate) {
  return explanation.split(/(?<=\.)\s+/).map((sentence) => {
    const role = /^Оценивается выбранная роль «(.+)»\.$/.exec(sentence);
    if (role) return t("Оценивается выбранная роль «{0}».", role[1]);
    const skills = /^Полностью подтверждено (\d+) из (\d+) групп навыков \((обязательных|желательных|из задач)\)\.$/.exec(sentence);
    if (skills) return t("Полностью подтверждено {0} из {1} групп навыков (" + skills[3] + ").", skills[1], skills[2]);
    const partial = /^С учётом частичных совпадений зачтено (\d+[.,]\d+) групп\.$/.exec(sentence);
    return partial ? t("С учётом частичных совпадений зачтено {0} групп.", partial[1]) : t(sentence);
  }).join(" ");
}

function MatchBlock({ block, headingId, targetRole }: {
  block: JobMatchBlock;
  headingId: string;
  targetRole?: string | null;
}) {
  const { locale, t } = useLocale();
  return (
    <section className="job-fit-block" aria-labelledby={headingId}>
      <div className="job-fit-block-heading">
        <h3 id={headingId}>{t(blockLabels[block.key])}</h3>
        {targetRole && <p className="job-fit-target">{t("Целевая роль: {0}", targetRole)}</p>}
        {block.required_status && <p className="job-fit-requirement" data-requirement={block.required_status}>
          {t(blockRequirementLabels[block.required_status])}
        </p>}
      </div>
      <dl className="job-fit-values">
        <Evidence label={t("В вашем CV")} entries={block.cv} empty={t("Подтверждённых сведений нет")} />
        <Evidence label={t("В вакансии")} entries={block.vacancy} empty={t("В описании не указано")} />
      </dl>
      <ScoreBadge score={block.score} />
      <p className="job-fit-explanation">{locale === "ru" ? block.explanation
        : translatedExplanation(block.explanation, t)}</p>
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
        <div className="job-fit-average">
          <ScoreBadge score={score} total average={average} />
          {average && <span aria-hidden="true">{t("Среднее")}</span>}
        </div>
        <div className="job-fit-status">
          <strong>{t("Совпадение с CV")}</strong>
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
