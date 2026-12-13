"use client";

// A side drawer for small screens, built on the native <dialog>: showModal() gives focus
// trapping, Escape to close and an inert page behind it for free.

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
  }, [open]);

  return (
    <dialog
      ref={ref}
      aria-label={label}
      onClose={onClose}
      onClick={(e) => e.target === ref.current && onClose()} // click on the backdrop
      className={`fixed inset-y-0 m-0 h-dvh max-h-none w-[22rem] max-w-[88vw] border-border bg-surface p-0 text-fg backdrop:bg-black/50 ${
        side === "left" ? "left-0 right-auto border-r" : "left-auto right-0 border-l"
      }`}
    >
      <div className="flex h-full flex-col">
        <div className="flex justify-end border-b border-border p-2">
          <button
            type="button"
            onClick={onClose}
            aria-label={`Close ${label.toLowerCase()}`}
            className="rounded-lg p-2 text-muted hover:bg-surface-2 hover:text-fg"
          >
            <CloseIcon />
          </button>
        </div>
        <div className="min-h-0 flex-1">{open && children}</div>
      </div>
    </dialog>
  );
}
