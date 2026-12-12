import { useEffect, useLayoutEffect, useRef, useState } from "react";

export function JobName({ name }: { name: string }) {
  const wrapper = useRef<HTMLSpanElement>(null);
  const label = useRef<HTMLSpanElement>(null);
  const [truncated, setTruncated] = useState(false);
  const [open, setOpen] = useState(false);

  useLayoutEffect(() => {
    const element = label.current!;
    function measure() {
      const overflows = element.scrollWidth > element.clientWidth;
      setTruncated(overflows);
      if (!overflows) setOpen(false);
    }
    measure();
    if (typeof ResizeObserver === "undefined") return;
    const observer = new ResizeObserver(measure);
    observer.observe(element);
    return () => observer.disconnect();
  }, [name]);

  useEffect(() => {
    if (!open) return;
    function dismissOutside(event: PointerEvent) {
      if (!wrapper.current?.contains(event.target as Node)) setOpen(false);
    }
    function dismissOnEscape(event: KeyboardEvent) {
      if (event.key === "Escape") setOpen(false);
    }
    document.addEventListener("pointerdown", dismissOutside);
    document.addEventListener("keydown", dismissOnEscape);
    return () => {
      document.removeEventListener("pointerdown", dismissOutside);
      document.removeEventListener("keydown", dismissOnEscape);
    };
  }, [open]);

  return (
    <span
      className="job-name"
      ref={wrapper}
      onPointerEnter={(event) => {
        if (event.pointerType !== "touch" && truncated) setOpen(true);
      }}
      onPointerLeave={(event) => {
        if (event.pointerType !== "touch") setOpen(false);
      }}
    >
      <span
        ref={label}
        className="job-name-label"
        tabIndex={truncated ? 0 : undefined}
        onFocus={() => setOpen(truncated)}
        onBlur={() => setOpen(false)}
        onClick={() => setOpen(truncated)}
      >
        {name}
      </span>
      {open && truncated && <span className="job-name-tooltip" aria-hidden="true">{name}</span>}
    </span>
  );
}
