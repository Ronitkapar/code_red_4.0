import { useEffect, useRef, useState, type ReactNode } from "react";
import { X, ChevronRight, Inbox, type LucideIcon } from "lucide-react";
import { getJSON, errorText } from "@/lib/api";
import type { DemoProfile } from "@/lib/types";

export const human = (s?: string | null) => {
  if (!s) return "—";
  if (s.toUpperCase() === "WHATSAPP") return "WhatsApp";
  if (s === "PRE_VISIT") return "Pre-visit";
  const text = s.replaceAll("_", " ").toLowerCase();
  return text[0].toUpperCase() + text.slice(1);
};
export const time = (s: string) =>
  new Date(s).toLocaleTimeString("en-IN", { hour: "2-digit", minute: "2-digit" });
export const stamp = (s: string) =>
  new Date(s).toLocaleString("en-IN", { day: "numeric", month: "short", hour: "numeric", minute: "2-digit" });
export const ms = (n?: number | null) => (n == null ? "—" : (n > 0 && n < 1 ? "<1" : Math.round(n)) + " ms");
export const caller = (p: DemoProfile) => p.label.split(":").at(-1)!.split(" (")[0].trim();
export const scenarios = [
  {
    title: "New booking",
    kind: "New patient",
    steps: ["Find a slot", "Register patient", "Change the time", "Confirm booking"],
  },
  { title: "Reschedule", kind: "Returning patient", steps: ["Move the appointment", "Check queue status"] },
  { title: "Urgent handoff", kind: "Urgent call", steps: ["Request urgent help"] },
  {
    title: "Service disruption",
    kind: "Returning patient",
    steps: ["Check availability", "Ask about a delay"],
  },
];
export function scenario(p: DemoProfile) {
  return scenarios[p.scene - 1] ?? { title: p.label, kind: human(p.language), steps: [] };
}

// A change of identity must never render the previous patient's cached data.
// For a refresh of the same identity keep the content and the scroll position.
export function useResource<T>(url: string | null, version = 0) {
  const [result, setResult] = useState<{ url: string; data?: T; error?: string }>();
  const [retry, setRetry] = useState(0);
  useEffect(() => {
    if (!url) {
      setResult(undefined);
      return;
    }
    let current = true;
    getJSON<T>(url)
      .then((data) => {
        if (current) setResult({ url, data });
      })
      .catch((e) => {
        if (current) setResult({ url, error: errorText(e) });
      });
    return () => {
      current = false;
    };
  }, [url, version, retry]);
  const match = result?.url === url ? result : undefined;
  return { data: match?.data, error: match?.error, reload: () => setRetry((n) => n + 1) };
}

export function Empty({ children, icon: Icon = Inbox }: { children: ReactNode; icon?: LucideIcon }) {
  return (
    <div className="empty">
      <Icon size={25} />
      {children}
    </div>
  );
}

export function ErrorLine({ error, retry }: { error?: string; retry?: () => void }) {
  return error ? (
    <div role="alert" className="notice bad">
      {error}
      {retry && (
        <button className="link" onClick={retry}>
          Retry
        </button>
      )}
    </div>
  ) : null;
}

export function Tag({ value }: { value?: string | null }) {
  const tone = /CRITICAL|HIGH|ERROR|FAIL|ESCALATED|OPEN/.test(value ?? "")
    ? "red"
    : /PASS|BOOKED|RESOLVED|CONFIRMED|OK|SUCCESS/.test(value ?? "")
      ? "green"
      : "";
  return <span className={"tag " + tone}>{human(value)}</span>;
}

export function Toggle({
  label,
  value,
  onChange,
  disabled,
}: {
  label: string;
  value: boolean;
  onChange: (v: boolean) => void;
  disabled?: boolean;
}) {
  return (
    <button
      type="button"
      className="toggle"
      role="switch"
      aria-label={label}
      aria-checked={value}
      onClick={() => onChange(!value)}
      disabled={disabled}
    >
      <span />
    </button>
  );
}

export function Dialog({
  title,
  close,
  children,
}: {
  title: string;
  close: () => void;
  children: ReactNode;
}) {
  const ref = useRef<HTMLDialogElement>(null);
  useEffect(() => {
    const node = ref.current!;
    const previous = document.activeElement;
    node.showModal();
    return () => {
      node.close();
      if (previous instanceof HTMLElement && previous.isConnected) previous.focus({ preventScroll: true });
    };
  }, []);
  return (
    <dialog
      ref={ref}
      aria-label={title}
      onCancel={close}
      onClick={(e) => {
        if (e.target === e.currentTarget) close();
      }}
    >
      <div className="modal-content">
        <div className="row">
          <h2>{title}</h2>
          <button className="icon" aria-label="Close" onClick={close}>
            <X />
          </button>
        </div>
        {children}
      </div>
    </dialog>
  );
}

export function Details({ label, data }: { label: ReactNode; data: unknown }) {
  return (
    <details className="details">
      <summary>
        <ChevronRight size={16} />
        {label}
      </summary>
      <pre>{JSON.stringify(data, null, 2)}</pre>
    </details>
  );
}
