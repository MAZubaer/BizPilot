// Small inline SVG icons (stroke style, 20x20). Decorative: hidden from screen readers,
// so every icon-only button must have its own aria-label.

type Props = { className?: string };

function Svg({ className = "h-5 w-5", children }: Props & { children: React.ReactNode }) {
  return (
    <svg
      className={className}
      viewBox="0 0 24 24"
      fill="none"
      stroke="currentColor"
      strokeWidth={1.8}
      strokeLinecap="round"
      strokeLinejoin="round"
      aria-hidden="true"
      focusable="false"
    >
      {children}
    </svg>
  );
}

export const MenuIcon = (p: Props) => <Svg {...p}><path d="M4 6h16M4 12h16M4 18h16" /></Svg>;
export const CloseIcon = (p: Props) => <Svg {...p}><path d="M6 6l12 12M18 6L6 18" /></Svg>;
export const SunIcon = (p: Props) => (
  <Svg {...p}>
    <circle cx="12" cy="12" r="4" />
    <path d="M12 2v2M12 20v2M4.9 4.9l1.4 1.4M17.7 17.7l1.4 1.4M2 12h2M20 12h2M4.9 19.1l1.4-1.4M17.7 6.3l1.4-1.4" />
  </Svg>
);
export const MoonIcon = (p: Props) => <Svg {...p}><path d="M20 14.5A8 8 0 1 1 9.5 4a6.5 6.5 0 0 0 10.5 10.5z" /></Svg>;
export const SendIcon = (p: Props) => <Svg {...p}><path d="M5 12h13M12 5l7 7-7 7" /></Svg>;
export const PlusIcon = (p: Props) => <Svg {...p}><path d="M12 5v14M5 12h14" /></Svg>;
export const TraceIcon = (p: Props) => <Svg {...p}><path d="M3 12h4l3-8 4 16 3-8h4" /></Svg>;
export const DocIcon = (p: Props) => (
  <Svg {...p}>
    <path d="M14 3H7a2 2 0 0 0-2 2v14a2 2 0 0 0 2 2h10a2 2 0 0 0 2-2V8z" />
    <path d="M14 3v5h5M9 13h6M9 17h4" />
  </Svg>
);
export const CheckIcon = (p: Props) => <Svg {...p}><path d="M5 12.5l4.5 4.5L19 7.5" /></Svg>;
export const AlertIcon = (p: Props) => (
  <Svg {...p}>
    <path d="M12 3l10 18H2z" />
    <path d="M12 10v5M12 18h.01" />
  </Svg>
);
export const ChevronIcon = (p: Props) => <Svg {...p}><path d="M9 6l6 6-6 6" /></Svg>;
export const RetryIcon = (p: Props) => <Svg {...p}><path d="M4 12a8 8 0 1 0 2.3-5.6M4 4v4h4" /></Svg>;
export const TableIcon = (p: Props) => (
  <Svg {...p}>
    <rect x="3" y="5" width="18" height="14" rx="2" />
    <path d="M3 10h18M9 10v9" />
  </Svg>
);

export const SearchIcon = (p: Props) => (
  <Svg {...p}>
    <circle cx="11" cy="11" r="6.5" />
    <path d="M16 16l4.5 4.5" />
  </Svg>
);
export const PlayIcon = (p: Props) => <Svg {...p}><path d="M7 5l12 7-12 7V5z" fill="currentColor" /></Svg>;
export const StopIcon = (p: Props) => <Svg {...p}><rect x="6" y="6" width="12" height="12" rx="1.5" fill="currentColor" /></Svg>;
export const DownloadIcon =(p: Props) => <Svg {...p}><path d="M12 4v11M7 10l5 5 5-5M5 20h14" /></Svg>;

/** BizPilot's own mark: a hexagon with a hub and three spokes (an original design, not a company logo).
 *  `spin` turns it slowly around its vertical axis (3D, off under reduced motion). */
export function HexLogo({ className = "h-8 w-8", spin = false }: Props & { spin?: boolean }) {
  const mark = (
    <svg className={className} viewBox="0 0 28 28" fill="none" aria-hidden="true" focusable="false">
      <path d="M14 2l11 6.5v11L14 26 3 19.5v-11L14 2z" stroke="var(--cyan)" strokeWidth="1.6" />
      <circle cx="14" cy="14" r="3.2" fill="var(--cyan)" />
      <path d="M14 10.8V5.5M16.8 15.6l4.6 2.6M11.2 15.6l-4.6 2.6" stroke="var(--cyan)" strokeWidth="1.4" />
    </svg>
  );
  if (!spin) return mark;
  return (
    <span className="inline-flex [perspective:200px]">
      <span className="anim-spin inline-flex">{mark}</span>
    </span>
  );
}
