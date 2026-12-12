"use client";

import { useState } from "react";
import { errorText, postJSON } from "@/lib/api";
import type { Escalation } from "@/lib/types";
import { fmtTime } from "@/lib/workspace";
import { Pill, cx } from "./ui";

const KEY_LABELS: Record<string, string> = {
  symptom_hint: "Reported concern",
  patient_name: "Patient",
  department: "Department",
  relation: "Caller relation",
  urgency: "Urgency",
};

function humanizeKey(key: string): string {
  if (KEY_LABELS[key]) return KEY_LABELS[key];
  const s = key.replaceAll("_", " ").trim();
  return s ? s[0].toUpperCase() + s.slice(1) : key;
}

/** CRITICAL / HIGH warm-handoff card: 3-line summary, extracted details, urgency, and Take Over. */
export function HandoffCard({ esc, label }: { esc: Escalation; label?: string | null }) {
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState<string | null>(null);
  const open = esc.status === "OPEN";
  const critical = esc.urgency === "CRITICAL";
  const lines = esc.summary.split("\n").filter(Boolean);
  const entities = Object.entries(esc.entities ?? {}).filter(
    ([, v]) => v !== null && v !== "" && !(Array.isArray(v) && !v.length),
  );

  const takeOver = async () => {
    setBusy(true);
    setErr(null);
    try {
      await postJSON(`/api/admin/escalations/${encodeURIComponent(esc.id)}/takeover`, { staff: "nurse_station" });
    } catch (e) {
      setErr(errorText(e));
    } finally {
      setBusy(false);
    }
  };

  return (
    <article
      className={cx(
        "rounded-2xl border-2 p-5",
        open && critical && "critical-flash border-red-500 bg-red-50",
        open && !critical && "border-amber-400 bg-amber-50",
        !open && "border-[#DDE6E1] bg-[#F7F9F8]",
      )}
      aria-live={open ? "assertive" : undefined}
    >
      <header className="mb-2 flex flex-wrap items-center gap-2.5">
        <span
          className={cx(
            "rounded-lg px-2.5 py-1 text-sm font-semibold text-white",
            critical ? "bg-red-600" : "bg-amber-600",
          )}
        >
          {critical ? "Critical" : "High"}
        </span>
        <span className="text-base font-semibold text-[#0D1F1B]">Warm handoff: {esc.reason}</span>
        <span className="ml-auto text-sm text-[#4B615A] tabular-nums">{fmtTime(esc.created_at)}</span>
      </header>

      <p className="mb-3 text-sm text-[#4B615A]">{label ?? "Unregistered caller"}</p>

      <ol className="mb-4 list-inside list-decimal space-y-1 text-[15px] leading-relaxed text-[#0D1F1B]">
        {lines.slice(0, 3).map((l, i) => (
          <li key={i}>{l}</li>
        ))}
      </ol>

      {entities.length > 0 && (
        <dl className="mb-4 flex flex-wrap gap-x-6 gap-y-2 border-y border-black/10 py-3 text-sm">
          {entities.map(([k, v]) => (
            <div key={k} className="flex items-center gap-1.5">
              <dt className="font-medium text-[#4B615A]">{humanizeKey(k)}:</dt>
              <dd className="font-semibold text-[#0D1F1B]">
                {typeof v === "string" ? v : JSON.stringify(v)}
              </dd>
            </div>
          ))}
        </dl>
      )}

      <div className="flex flex-wrap items-center gap-3">
        {open ? (
          <button
            type="button"
            onClick={takeOver}
            disabled={busy}
            className="h-11 cursor-pointer rounded-xl bg-red-600 px-5 text-sm font-semibold text-white transition-colors duration-200 hover:bg-red-700 disabled:cursor-not-allowed disabled:opacity-60"
          >
            {busy ? "Connecting..." : "Take Over Call"}
          </button>
        ) : (
          <Pill tone="green">
            {esc.status === "TAKEN_OVER" ? "Nurse connected, AI paused" : esc.status}
          </Pill>
        )}
      </div>
      {err && <p className="mt-2 text-sm text-red-600">{err}</p>}
    </article>
  );
}
