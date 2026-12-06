"use client";
// Motion system: tokens shared with globals.css (--d-*, --ease-*), a reduced-motion hook and small primitives.
// Simple interactions are CSS transitions; these helpers cover what CSS cannot do alone (counting numbers,
// measuring a moving indicator). No animation library: nothing here adds to the bundle beyond a few hundred bytes.
import { useEffect, useLayoutEffect, useRef, useState, type ReactNode } from "react";

export const DURATION = { press: 120, hover: 150, menu: 180, tab: 220, sidebar: 260, panel: 300, modal: 240, mapFocus: 600, chart: 420 } as const;
export const EASE = {
  standard: [0.2, 0, 0, 1],
  enter: [0.16, 1, 0.3, 1],
  exit: [0.4, 0, 1, 1],
  smooth: [0.22, 1, 0.36, 1],
} as const;

const useIso = typeof window === "undefined" ? useEffect : useLayoutEffect;

export function prefersReducedMotion() {
  return typeof window !== "undefined" && window.matchMedia?.("(prefers-reduced-motion: reduce)").matches;
}

export function useReducedMotion() {
  const [reduced, setReduced] = useState(false);
  useEffect(() => {
    const m = window.matchMedia("(prefers-reduced-motion: reduce)");
    const on = () => setReduced(m.matches);
    on();
    m.addEventListener("change", on);
    return () => m.removeEventListener("change", on);
  }, []);
  return reduced;
}

// ease-out cubic-bezier(.16,1,.3,1) approximated: fast start, gentle landing.
const easeOut = (t: number) => 1 - Math.pow(1 - t, 4);

/** A number that glides from its previous value to the new one. Only real values: it never invents intermediate data. */
export function useCountUp(value: number, duration: number = DURATION.chart) {
  const [shown, setShown] = useState(value);
  const from = useRef(value);
  useEffect(() => {
    const start = from.current;
    // Reduced motion, or a page in the background (where animation frames do not run): show the real value at once.
    if (start === value || prefersReducedMotion() || document.hidden) { from.current = value; setShown(value); return; }
    let raf = 0;
    const t0 = performance.now();
    const step = (now: number) => {
      const p = Math.min(1, (now - t0) / duration);
      const v = start + (value - start) * easeOut(p);
      setShown(v);
      from.current = v;
      if (p < 1) raf = requestAnimationFrame(step);
      else from.current = value;
    };
    raf = requestAnimationFrame(step);
    return () => cancelAnimationFrame(raf);
  }, [value, duration]);
  return shown;
}

export function AnimatedNumber({ value, decimals = 0, from }: { value: number; decimals?: number; from?: number }) {
  const [target, setTarget] = useState(from ?? value);
  useEffect(() => {
    if (document.hidden) { setTarget(value); return; }
    const r = requestAnimationFrame(() => setTarget(value));
    return () => cancelAnimationFrame(r);
  }, [value]);
  const v = useCountUp(target);
  const text = v.toLocaleString("en-US", { minimumFractionDigits: decimals, maximumFractionDigits: decimals });
  return <span className="tnum" aria-label={value.toLocaleString("en-US", { minimumFractionDigits: decimals, maximumFractionDigits: decimals })}>{text}</span>;
}

/** Positions an absolutely placed indicator over the active child of a container (sidebar, tabs). */
export function useIndicator<T extends HTMLElement>(selector: string, deps: unknown[]) {
  const box = useRef<T>(null);
  const [rect, setRect] = useState<{ x: number; y: number; w: number; h: number } | null>(null);
  useIso(() => {
    const el = box.current?.querySelector<HTMLElement>(selector);
    if (!box.current || !el) { setRect(null); return; }
    const measure = () => setRect({ x: el.offsetLeft, y: el.offsetTop, w: el.offsetWidth, h: el.offsetHeight });
    measure();
    const ro = new ResizeObserver(measure);
    ro.observe(box.current);
    return () => ro.disconnect();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, deps);
  return { box, rect };
}

export function Skeleton({ rows = 4, blocks = 0 }: { rows?: number; blocks?: number }) {
  return (
    <div className="skeleton" role="status" aria-label="Loading">
      <div className="sk h" />
      {Array.from({ length: blocks }, (_, i) => <div key={`b${i}`} className="sk block" />)}
      {Array.from({ length: rows }, (_, i) => <div key={i} className="sk" style={{ width: `${92 - ((i * 17) % 40)}%` }} />)}
    </div>
  );
}

/** Re-runs its entrance animation whenever `k` changes (route, tab, selected business). */
export function Enter({ k, className = "page-enter", children }: { k: string; className?: string; children: ReactNode }) {
  return <div key={k} className={className}>{children}</div>;
}
