"use client";

import { useState } from "react";
import { errorText, postJSON } from "@/lib/api";
import type { Escalation } from "@/lib/types";
import { fmtTime } from "@/lib/workspace";
import { Pill, cx } from "./ui";

/** CRITICAL / HIGH warm-handoff card: 3-line summary, extracted entities, urgency and Take Over. */
export function HandoffCard({ esc, label }: { esc: Escalation; label?: string | null }) {
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState<string | null>(null);
  const open = esc.status === "OPEN";
  const critical = esc.urgency === "CRITICAL";
  const lines = esc.summary.split("\n").filter(Boolean);
  const entities = Object.entries(esc.entities ?? {}).filter(([, v]) => v !== null && v !== "" && !(Array.isArray(v) && !v.length));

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
        "rounded-xl border-2 p-3",
        open && critical && "critical-flash border-red-500 bg-red-50",
        open && !critical && "border-amber-400 bg-amber-50",
        !open && "border-slate-200 bg-slate-50",
      )}
      aria-live={open ? "assertive" : undefined}
    >
      <header className="mb-1.5 flex flex-wrap items-center gap-1.5">
        <span className={cx("rounded px-1.5 py-0.5 text-[11px] font-bold tracking-wide text-white", critical ? "bg-red-600" : "bg-amber-500")}>
          {esc.urgency}
        </span>
        <span className="text-sm font-semibold text-slate-900">Warm handoff · {esc.reason}</span>
        <span className="ml-auto text-[11px] text-slate-500">{fmtTime(esc.created_at)}</span>
      </header>
      <p className="mb-1 text-[11px] text-slate-500">
        {label ?? "Unregistered caller"} · session {esc.session_id}
      </p>
      <ol className="mb-2 list-inside list-decimal space-y-0.5 text-xs text-slate-800">
        {lines.slice(0, 3).map((l, i) => (
          <li key={i}>{l}</li>
        ))}
      </ol>
      {entities.length > 0 && (
        <div className="mb-2 flex flex-wrap gap-1">
          {entities.map(([k, v]) => (
            <Pill key={k} tone={critical ? "red" : "amber"}>
              {k}: {typeof v === "string" ? v : JSON.stringify(v)}
            </Pill>
          ))}
        </div>
      )}
      <div className="flex items-center gap-2">
        {open ? (
          <button
            type="button"
            onClick={takeOver}
            disabled={busy}
            className="rounded-lg bg-red-600 px-3 py-1.5 text-xs font-bold text-white hover:bg-red-500 disabled:opacity-60"
          >
            {busy ? "Connecting…" : "Take Over Call"}
          </button>
        ) : (
          <Pill tone="green">✓ {esc.status === "TAKEN_OVER" ? "Nurse on the line — AI on hold" : esc.status}</Pill>
        )}
        <span className="text-[10px] text-slate-500">No diagnosis given · audit-logged · PII masked</span>
      </div>
      {err && <p className="mt-1 text-xs text-red-600">{err}</p>}
    </article>
  );
}
