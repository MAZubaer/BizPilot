"use client";

// Pointer and number effects that never re-render React: they write CSS variables or text
// straight on the element inside requestAnimationFrame.

import { useEffect, useRef } from "react";

/** True when the user asked for less motion, or the device has no fine pointer (touch). */
export function prefersStill(): boolean {
  if (typeof window === "undefined" || !window.matchMedia) return true;
  return matchMedia("(prefers-reduced-motion: reduce)").matches;
}

function coarsePointer(): boolean {
  return typeof window === "undefined" || !window.matchMedia || matchMedia("(hover: none), (pointer: coarse)").matches;
}

/**
 * 3D tilt toward the pointer. Sets --rx / --ry (up to `max` degrees), --tz (lift), --gx / --gy (glare
 * position) and --glare on the element; the .tilt class in globals.css turns them into a transform.
 * Off on touch screens and under prefers-reduced-motion. Use with a perspective parent.
 */
export function useTilt<T extends HTMLElement>(max = 10, lift = 14) {
  const ref = useRef<T>(null);
  useEffect(() => {
    const el = ref.current;
    if (!el || coarsePointer() || prefersStill()) return;
    let frame = 0;
    let x = 0;
    let y = 0;
    const paint = () => {
      frame = 0;
      el.style.setProperty("--rx", `${(-y * max).toFixed(2)}deg`);
      el.style.setProperty("--ry", `${(x * max * 1.2).toFixed(2)}deg`);
      el.style.setProperty("--tz", `${lift}px`);
      el.style.setProperty("--gx", `${((x + 0.5) * 100).toFixed(0)}%`);
      el.style.setProperty("--gy", `${((y + 0.5) * 100).toFixed(0)}%`);
      el.style.setProperty("--glare", "1");
      el.dataset.tilting = "true";
    };
    const move = (e: PointerEvent) => {
      const r = el.getBoundingClientRect();
      x = (e.clientX - r.left) / r.width - 0.5;
      y = (e.clientY - r.top) / r.height - 0.5;
      if (!frame) frame = requestAnimationFrame(paint);
    };
    const leave = () => {
      cancelAnimationFrame(frame);
      frame = 0;
      for (const v of ["--rx", "--ry", "--tz", "--gx", "--gy", "--glare"]) el.style.removeProperty(v);
      delete el.dataset.tilting;
    };
    el.addEventListener("pointermove", move);
    el.addEventListener("pointerleave", leave);
    return () => {
      leave();
      el.removeEventListener("pointermove", move);
      el.removeEventListener("pointerleave", leave);
    };
  }, [max, lift]);
  return ref;
}

/**
 * The pointer's position over the element as --px and --py (-0.5 … 0.5), for CSS that turns them into a
 * rotation (the agent graph's platform, .graph-3d in globals.css). Written straight on the element in
 * requestAnimationFrame, so moving the pointer never re-renders React. Off on touch screens and under
 * prefers-reduced-motion; removed when the pointer leaves, so the CSS falls back to its resting angle.
 */
export function usePointerVars<T extends HTMLElement>() {
  const ref = useRef<T>(null);
  useEffect(() => {
    const el = ref.current;
    if (!el || coarsePointer() || prefersStill()) return;
    let frame = 0;
    let x = 0;
    let y = 0;
    const paint = () => {
      frame = 0;
      el.style.setProperty("--px", x.toFixed(3));
      el.style.setProperty("--py", y.toFixed(3));
    };
    const move = (e: PointerEvent) => {
      const r = el.getBoundingClientRect();
      x = Math.max(-0.5, Math.min(0.5, (e.clientX - r.left) / r.width - 0.5));
      y = Math.max(-0.5, Math.min(0.5, (e.clientY - r.top) / r.height - 0.5));
      if (!frame) frame = requestAnimationFrame(paint);
    };
    const leave = () => {
      cancelAnimationFrame(frame);
      frame = 0;
      el.style.removeProperty("--px");
      el.style.removeProperty("--py");
    };
    el.addEventListener("pointermove", move);
    el.addEventListener("pointerleave", leave);
    return () => {
      leave();
      el.removeEventListener("pointermove", move);
      el.removeEventListener("pointerleave", leave);
    };
  }, []);
  return ref;
}

/**
 * Count a number up from 0 once (ease-out), writing the text into the element. The element is
 * rendered with the final text, so without JavaScript, with reduced motion and for screen readers
 * (give the final value in an aria-label or sr-only text) it simply shows the result.
 */
export function useCountUp<T extends HTMLElement>(value: number | null, format: (n: number) => string, ms = 1200) {
  const ref = useRef<T>(null);
  const formatRef = useRef(format);
  useEffect(() => {
    formatRef.current = format;
  });
  useEffect(() => {
    const el = ref.current;
    if (!el || value == null) return;
    if (prefersStill()) {
      el.textContent = formatRef.current(value);
      return;
    }
    const start = performance.now();
    let frame = requestAnimationFrame(function tick(now) {
      const t = Math.min(1, (now - start) / ms);
      el.textContent = formatRef.current(value * (1 - (1 - t) ** 3));
      if (t < 1) frame = requestAnimationFrame(tick);
    });
    return () => cancelAnimationFrame(frame);
  }, [value, ms]);
  return ref;
}
