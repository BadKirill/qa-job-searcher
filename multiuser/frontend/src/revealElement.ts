import { useEffect, useRef, useState } from "react";

export function revealElement(element: HTMLElement | null | undefined, focus = false) {
  if (!element?.isConnected) return;
  if (focus) element.focus({ preventScroll: true });
  element.scrollIntoView?.({ block: "nearest", inline: "nearest", behavior: "instant" });
}

export function useRevealOn<T extends HTMLElement>(trigger: string | number | boolean, focus = false) {
  const target = useRef<T>(null);
  useEffect(() => {
    if (trigger) revealElement(target.current, focus);
  }, [focus, trigger]);
  return target;
}

export function useRevealTarget<T extends HTMLElement>(focus = false) {
  const [request, setRequest] = useState(0);
  const target = useRevealOn<T>(request, focus);
  return [target, () => setRequest((current) => current + 1)] as const;
}
