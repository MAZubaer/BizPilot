"use client";

// A side drawer for small screens, built on the native <dialog>: showModal() gives focus
// trapping, Escape to close, an inert page behind it and focus back on the button that opened it.
// The page behind does not scroll while it is open. The parent closes it when the screen gets
// wide enough to show its content inline (BizPilotApp).

import { useEffect, useRef } from "react";
import { CloseIcon } from "./Icons";

type Props = {
  open: boolean;
  side: "left" | "right";
  label: string;
  onClose: () => void;
  children: React.ReactNode;
};

export default function Drawer({ open, side, label, onClose, children }: Props) {
  const ref = useRef<HTMLDialogElement>(null);

  useEffect(() => {
    const dialog = ref.current;
    if (!dialog) return;
    if (open && !dialog.open) dialog.showModal();
    if (!open && dialog.open) dialog.close();
    if (!open) return;
    const root = document.documentElement;
    root.style.overflow = "hidden"; // no scrolling of the page behind the drawer
    return () => {
      root.style.overflow = "";
    };
  }, [open]);

  return (
    <dialog
      ref={ref}
      aria-label={label}
      onClose={onClose}
      onClick={(e) => e.target === ref.current && onClose()} // click on the backdrop
      className={`fixed inset-y-0 m-0 h-dvh max-h-none w-[22rem] max-w-[88vw] border-border bg-panel p-0 text-text shadow-pop backdrop:bg-[var(--scrim)] ${
        side === "left" ? "left-0 right-auto border-r" : "left-auto right-0 border-l"
      }`}
    >
      <div className="flex h-full flex-col">
        <div className="flex justify-end border-b border-border p-1.5">
          <button
            type="button"
            onClick={onClose}
            aria-label={`Close ${label.toLowerCase()}`}
            className="flex h-11 w-11 items-center justify-center rounded-btn text-muted hover:bg-raised hover:text-text"
          >
            <CloseIcon />
          </button>
        </div>
        <div className="min-h-0 flex-1">{open && children}</div>
      </div>
    </dialog>
  );
}
