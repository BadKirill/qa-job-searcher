import { useEffect, useLayoutEffect, useRef, useState, type RefObject } from "react";
import { request } from "./api";
import { useLocale } from "./locale";
import { Notice } from "./components";
import "./workspace-tour.css";

const steps = [
  {
    target: "settings",
    menu: true,
    title: "Настройте поиск",
    text: "Укажите должности, географию и формат работы. Здесь же подключаются источники вакансий.",
  },
  {
    target: "refresh",
    menu: false,
    title: "Получите вакансии",
    text: "На вкладке «Вакансии» запустите поиск по своим критериям. Если у вас уже есть ссылка, сохраните её через «Добавить вакансию».",
  },
  {
    target: "template",
    menu: true,
    title: "Подготовьте документы",
    text: "Загрузите эталон CV и подтвердите факты. Из карточки вакансии можно подготовить CV и сопроводительное письмо под объявление.",
  },
  {
    target: "applied",
    menu: false,
    title: "Отслеживайте отклики",
    text: "Отметьте отклик в карточке, чтобы вакансия появилась здесь. Отложенные вакансии можно найти в архиве.",
  },
];

type Size = { width: number; height: number };
type Position = { left: number; top: number };
type Rect = Position & Size;

const margin = 12;
const gap = 14;
const padding = 5;

export function tourPlacement(target: Rect | null, panel: Size, viewport: Size) {
  const clamp = (value: number, screen: number, length: number) =>
    Math.max(margin, Math.min(value, screen - length - margin));
  const centered = {
    left: clamp((viewport.width - panel.width) / 2, viewport.width, panel.width),
    top: clamp((viewport.height - panel.height) / 2, viewport.height, panel.height),
  };
  if (!target || target.width <= 0 || target.height <= 0) return { spot: null, panel: centered };

  const left = Math.max(0, target.left - padding);
  const right = Math.min(viewport.width, target.left + target.width + padding);
  const top = Math.max(0, target.top - padding);
  const bottom = Math.min(viewport.height, target.top + target.height + padding);
  if (right <= left || bottom <= top) return { spot: null, panel: centered };

  const spot = { left, top, width: right - left, height: bottom - top };
  const below = bottom + gap;
  const above = top - gap - panel.height;
  const alignedX = clamp((left + right - panel.width) / 2, viewport.width, panel.width);
  const alignedY = clamp((top + bottom - panel.height) / 2, viewport.height, panel.height);
  if (below + panel.height <= viewport.height - margin) {
    return { spot, panel: { left: alignedX, top: below } };
  }
  if (above >= margin) return { spot, panel: { left: alignedX, top: above } };
  if (right + gap + panel.width <= viewport.width - margin) {
    return { spot, panel: { left: right + gap, top: alignedY } };
  }
  if (left - gap - panel.width >= margin) {
    return { spot, panel: { left: left - gap - panel.width, top: alignedY } };
  }
  const availableBelow = viewport.height - margin - below;
  const availableAbove = top - gap - margin;
  const maxHeight = Math.max(availableBelow, availableAbove);
  if (maxHeight < 96) return { spot: null, panel: centered };
  return {
    spot,
    panel: { left: alignedX, top: availableBelow >= availableAbove ? below : margin, maxHeight },
  };
}

type TourAnchors = {
  workspace: RefObject<HTMLDivElement | null>;
  accountMenu: RefObject<HTMLDetailsElement | null>;
  searchVisible: boolean;
};

function TourDialog({ workspace, accountMenu, searchVisible, onDismiss }: TourAnchors & {
  onDismiss: (start: boolean) => void;
}) {
  const { t } = useLocale();
  const dialog = useRef<HTMLDialogElement>(null);
  const panel = useRef<HTMLDivElement>(null);
  const title = useRef<HTMLHeadingElement>(null);
  const skipButton = useRef<HTMLButtonElement>(null);
  const nextButton = useRef<HTMLButtonElement>(null);
  const [index, setIndex] = useState(0);
  const [placement, setPlacement] = useState<ReturnType<typeof tourPlacement> | null>(null);
  const step = steps[index];
  const last = index === steps.length - 1;

  useLayoutEffect(() => {
    const overlay = dialog.current!;
    const menu = accountMenu.current!;
    const wasOpen = menu.open;
    const restoreFocus = document.activeElement;
    overlay.showModal();
    return () => {
      overlay.close();
      menu.open = wasOpen;
      if (restoreFocus instanceof HTMLElement && restoreFocus.isConnected) {
        restoreFocus.focus({ preventScroll: true });
      }
    };
  }, [accountMenu]);

  useLayoutEffect(() => {
    accountMenu.current!.open = step.menu;
    const target = step.target === "refresh" && !searchVisible ? "jobs" : step.target;
    const anchor = workspace.current!.querySelector<HTMLElement>(`[data-tour-target="${target}"]`);
    const card = panel.current!;
    const overlay = dialog.current!;
    function reposition() {
      const cardSize = {
        width: card.offsetWidth,
        height: card.scrollHeight + card.offsetHeight - card.clientHeight,
      };
      setPlacement(tourPlacement(anchor?.getBoundingClientRect() ?? null, cardSize, {
        width: overlay.clientWidth, height: overlay.clientHeight,
      }));
    }
    const bounds = anchor?.getBoundingClientRect();
    if (bounds && (bounds.top < margin || bounds.bottom > overlay.clientHeight - margin)) {
      anchor?.scrollIntoView?.({ block: "center", inline: "nearest", behavior: "instant" });
    }
    reposition();
    title.current!.focus({ preventScroll: true });
    const observer = new ResizeObserver(reposition);
    observer.observe(card);
    observer.observe(workspace.current!);
    if (anchor) observer.observe(anchor);
    window.addEventListener("resize", reposition);
    window.addEventListener("scroll", reposition, true);
    return () => {
      observer.disconnect();
      window.removeEventListener("resize", reposition);
      window.removeEventListener("scroll", reposition, true);
    };
  }, [workspace, accountMenu, searchVisible, step]);

  function next() {
    if (last) onDismiss(true);
    else setIndex(index + 1);
  }

  return (
    <dialog
      ref={dialog}
      className="workspace-tour"
      aria-modal="true"
      aria-labelledby="workspace-tour-title"
      aria-describedby="workspace-tour-progress workspace-tour-text"
      data-spotlight={placement?.spot ? "visible" : "missing"}
      onKeyDown={(event) => {
        if (event.key !== "Tab") return;
        const [edge, other] = event.shiftKey ? [skipButton, nextButton] : [nextButton, skipButton];
        if (event.target === edge.current) {
          event.preventDefault();
          other.current?.focus();
        }
      }}
      onCancel={(event) => {
        event.preventDefault();
        onDismiss(false);
      }}
    >
      {placement?.spot && (
        <div className="workspace-tour-spot" aria-hidden="true" style={placement.spot} onClick={next} />
      )}
      <div className="workspace-tour-panel" ref={panel} style={placement?.panel}>
        <div className="workspace-tour-header">
          <span id="workspace-tour-progress">{t("Шаг {0} из {1}", index + 1, steps.length)}</span>
          <button type="button" ref={skipButton} className="text-button" onClick={() => onDismiss(false)}>{t("Пропустить")}</button>
        </div>
        <h2 ref={title} tabIndex={-1} id="workspace-tour-title">{t(step.title)}</h2>
        <p id="workspace-tour-text">{t(step.text)}</p>
        <div className="workspace-tour-actions">
          {index > 0 && (
            <button type="button" className="button secondary" onClick={() => setIndex(index - 1)}>{t("Назад")}</button>
          )}
          <button type="button" ref={nextButton} className="button primary" onClick={next}>
            {last ? t("Открыть настройки поиска") : t("Далее")}
          </button>
        </div>
      </div>
    </dialog>
  );
}

export function WorkspaceTour({ onStart, ...anchors }: TourAnchors & { onStart: () => void }) {
  const { t } = useLocale();
  const [open, setOpen] = useState(false);
  const [saveError, setSaveError] = useState(false);
  useEffect(() => {
    const controller = new AbortController();
    void request<{ pending: boolean }>("/account/onboarding", { signal: controller.signal })
      .then(({ pending }) => {
        if (pending && !controller.signal.aborted) setOpen(true);
      })
      .catch(() => undefined);
    return () => controller.abort();
  }, []);

  async function save() {
    setSaveError(false);
    try {
      await request("/account/onboarding", { method: "DELETE" });
    } catch {
      setSaveError(true);
    }
  }

  if (open) return <TourDialog {...anchors} onDismiss={(start) => {
    setOpen(false);
    if (start) onStart();
    void save();
  }} />;
  return saveError && (
    <Notice>
      {t("Не удалось сохранить прохождение тура.")}
      <button type="button" className="text-button" onClick={() => void save()}>{t("Повторить")}</button>
    </Notice>
  );
}
