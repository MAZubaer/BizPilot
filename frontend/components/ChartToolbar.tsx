"use client";

// Small toggle and action buttons shared by the chart cards (view switch, Table, PNG, CSV).

type ToggleProps = { pressed: boolean; onClick: () => void; children: React.ReactNode; label?: string };

export function ToggleButton({ pressed, onClick, children, label }: ToggleProps) {
  return (
    <button
      type="button"
      onClick={onClick}
      aria-pressed={pressed}
      aria-label={label}
      className={`h-8 min-w-8 rounded-lg border px-3 text-xs transition-colors pointer-coarse:h-11 pointer-coarse:min-w-11 ${
        pressed ? "border-cyan-border bg-cyan-bg text-cyan-text" : "border-border text-muted hover:text-text"
      }`}
    >
      {children}
    </button>
  );
}

export function ActionButton({ onClick, children, label }: { onClick: () => void; children: React.ReactNode; label: string }) {
  return (
    <button
      type="button"
      onClick={onClick}
      aria-label={label}
      className="lift h-8 min-w-8 rounded-lg border border-border px-3 text-xs text-muted hover:text-text pointer-coarse:h-11 pointer-coarse:min-w-11"
    >
      {children}
    </button>
  );
}
