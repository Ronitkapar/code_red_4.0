// Small presentational helpers shared by the panes.

export function cx(...parts: (string | false | null | undefined)[]): string {
  return parts.filter(Boolean).join(" ");
}

const STATE_STYLE: Record<string, string> = {
  NEW: "bg-slate-100 text-slate-700 ring-slate-300",
  INTAKE: "bg-sky-50 text-sky-800 ring-sky-300",
  BOOKED: "bg-emerald-50 text-emerald-800 ring-emerald-300",
  PRE_VISIT: "bg-teal-50 text-teal-800 ring-teal-300",
  IN_HOSPITAL: "bg-indigo-50 text-indigo-800 ring-indigo-300",
  FOLLOW_UP: "bg-amber-50 text-amber-800 ring-amber-300",
  ESCALATED: "bg-red-50 text-red-800 ring-red-400",
};

export function StateBadge({ state, size = "sm" }: { state: string | null | undefined; size?: "xs" | "sm" }) {
  const s = state ?? "—";
  return (
    <span
      className={cx(
        "inline-flex items-center rounded-full font-semibold tracking-wide ring-1 ring-inset",
        size === "xs" ? "px-1.5 py-0.5 text-[10px]" : "px-2 py-0.5 text-xs",
        STATE_STYLE[s] ?? "bg-slate-100 text-slate-600 ring-slate-300",
      )}
    >
      {s}
    </span>
  );
}

export function Pill({ children, tone = "slate", title }: { children: React.ReactNode; tone?: Tone; title?: string }) {
  return (
    <span title={title} className={cx("inline-flex items-center gap-1 rounded-md px-1.5 py-0.5 text-[11px] font-medium ring-1 ring-inset", TONES[tone])}>
      {children}
    </span>
  );
}

type Tone = "slate" | "teal" | "red" | "amber" | "green" | "sky" | "violet";
const TONES: Record<Tone, string> = {
  slate: "bg-slate-50 text-slate-700 ring-slate-200",
  teal: "bg-teal-50 text-teal-800 ring-teal-200",
  red: "bg-red-50 text-red-700 ring-red-200",
  amber: "bg-amber-50 text-amber-800 ring-amber-200",
  green: "bg-emerald-50 text-emerald-800 ring-emerald-200",
  sky: "bg-sky-50 text-sky-800 ring-sky-200",
  violet: "bg-violet-50 text-violet-800 ring-violet-200",
};

export function PaneShell({
  title,
  subtitle,
  right,
  children,
  className,
}: {
  title: string;
  subtitle?: React.ReactNode;
  right?: React.ReactNode;
  children: React.ReactNode;
  className?: string;
}) {
  return (
    <section className={cx("flex min-h-0 flex-col overflow-hidden rounded-2xl border border-slate-200 bg-white shadow-sm", className)}>
      <header className="flex items-center justify-between gap-2 border-b border-slate-100 px-4 py-3">
        <div className="min-w-0">
          <h2 className="truncate text-sm font-semibold text-slate-900">{title}</h2>
          {subtitle && <div className="truncate text-xs text-slate-500">{subtitle}</div>}
        </div>
        {right}
      </header>
      {children}
    </section>
  );
}

export function Toggle({
  checked,
  onChange,
  disabled,
  label,
  tone = "teal",
}: {
  checked: boolean;
  onChange(v: boolean): void;
  disabled?: boolean;
  label: string;
  tone?: "teal" | "red" | "amber";
}) {
  const on = { teal: "bg-teal-600", red: "bg-red-600", amber: "bg-amber-500" }[tone];
  return (
    <button
      type="button"
      role="switch"
      aria-checked={checked}
      aria-label={label}
      disabled={disabled}
      onClick={() => onChange(!checked)}
      className={cx(
        "relative inline-flex h-6 w-11 shrink-0 items-center rounded-full transition-colors focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-teal-600 disabled:opacity-50",
        checked ? on : "bg-slate-300",
      )}
    >
      <span className={cx("inline-block h-5 w-5 rounded-full bg-white shadow transition-transform", checked ? "translate-x-5" : "translate-x-0.5")} />
    </button>
  );
}

export function EmptyNote({ children }: { children: React.ReactNode }) {
  return <p className="rounded-lg border border-dashed border-slate-200 px-3 py-4 text-center text-xs text-slate-500">{children}</p>;
}
