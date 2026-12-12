// Shared presentational primitives for the desktop console.

export function cx(...parts: (string | false | null | undefined)[]): string {
  return parts.filter(Boolean).join(" ");
}

const STATE_LABEL: Record<string, string> = {
  NEW: "New",
  INTAKE: "Intake",
  BOOKED: "Booked",
  PRE_VISIT: "Pre-visit",
  IN_HOSPITAL: "In clinic",
  FOLLOW_UP: "Follow-up",
  ESCALATED: "Escalated",
};

const STATE_STYLE: Record<string, string> = {
  NEW: "bg-[#EEF3F0] text-[#4B615A] ring-[#DDE6E1]",
  INTAKE: "bg-sky-50 text-sky-800 ring-sky-200",
  BOOKED: "bg-emerald-50 text-emerald-800 ring-emerald-200",
  PRE_VISIT: "bg-teal-50 text-teal-800 ring-teal-200",
  IN_HOSPITAL: "bg-indigo-50 text-indigo-800 ring-indigo-200",
  FOLLOW_UP: "bg-amber-50 text-amber-800 ring-amber-200",
  ESCALATED: "bg-red-50 text-red-700 ring-red-300",
};

export function StateBadge({ state }: { state: string | null | undefined; size?: "xs" | "sm" }) {
  const s = state ?? "";
  const label = STATE_LABEL[s] ?? (s || "Pending");
  return (
    <span
      className={cx(
        "inline-flex items-center rounded-full px-2.5 py-1 text-sm font-semibold whitespace-nowrap ring-1 ring-inset",
        STATE_STYLE[s] ?? "bg-[#EEF3F0] text-[#4B615A] ring-[#DDE6E1]",
      )}
    >
      {label}
    </span>
  );
}

export function Pill({ children, tone = "slate", title }: { children: React.ReactNode; tone?: Tone; title?: string }) {
  return (
    <span
      title={title}
      className={cx(
        "inline-flex items-center gap-1 rounded-lg px-2.5 py-0.5 text-sm font-medium whitespace-nowrap ring-1 ring-inset",
        TONES[tone],
      )}
    >
      {children}
    </span>
  );
}

type Tone = "slate" | "teal" | "red" | "amber" | "green" | "sky" | "violet";
const TONES: Record<Tone, string> = {
  slate: "bg-[#EEF3F0] text-[#4B615A] ring-[#DDE6E1]",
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
    <section
      className={cx(
        "flex min-h-0 flex-col overflow-hidden rounded-2xl border border-[#DDE6E1] bg-white shadow-sm",
        className,
      )}
    >
      <header className="flex items-center justify-between gap-3 border-b border-[#DDE6E1] px-5 py-4">
        <div className="min-w-0">
          <h2 className="truncate text-base font-semibold text-[#0D1F1B]">{title}</h2>
          {subtitle && <div className="truncate text-sm text-[#4B615A]">{subtitle}</div>}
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
  const on = { teal: "bg-[#0F766E]", red: "bg-red-600", amber: "bg-amber-600" }[tone];
  return (
    <button
      type="button"
      role="switch"
      aria-checked={checked}
      aria-label={label}
      disabled={disabled}
      onClick={() => onChange(!checked)}
      className={cx(
        "relative inline-flex h-6 w-11 shrink-0 cursor-pointer items-center rounded-full transition-colors duration-200 ease-[cubic-bezier(0.22,1,0.36,1)] focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-[#0F766E] disabled:cursor-not-allowed disabled:opacity-50",
        checked ? on : "bg-[#CBD7D1]",
      )}
    >
      <span
        className={cx(
          "inline-block h-5 w-5 rounded-full bg-white shadow transition-transform duration-200 ease-[cubic-bezier(0.22,1,0.36,1)]",
          checked ? "translate-x-5" : "translate-x-0.5",
        )}
      />
    </button>
  );
}

export function EmptyNote({ children }: { children: React.ReactNode }) {
  return (
    <p className="rounded-xl border border-dashed border-[#CBD7D1] bg-[#F7F9F8] px-4 py-8 text-center text-sm text-[#4B615A]">
      {children}
    </p>
  );
}
