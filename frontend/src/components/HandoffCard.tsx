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
  caller_phone: "Caller phone",
  language: "Language",
  matched: "Matched trigger",
};

function humanizeKey(key: string): string {
  if (KEY_LABELS[key]) return KEY_LABELS[key];
  const s = key.replaceAll("_", " ").trim();
  return s ? s[0].toUpperCase() + s.slice(1) : key;
}

function flattenEntities(obj: Record<string, unknown>, prefix = ""): { key: string; label: string; value: string }[] {
  const out: { key: string; label: string; value: string }[] = [];
  for (const [k, v] of Object.entries(obj)) {
    if (k.startsWith("_") || v === null || v === undefined || v === "") continue;
    const fullKey = prefix ? `${prefix}.${k}` : k;
    const label = prefix ? `${humanizeKey(prefix)} ${humanizeKey(k).toLowerCase()}` : humanizeKey(k);
    if (Array.isArray(v)) {
      if (!v.length) continue;
      const rendered = v
        .map((item) =>
          item && typeof item === "object"
            ? flattenEntities(item as Record<string, unknown>)
                .map((x) => `${x.label}: ${x.value}`)
                .join(", ")
            : String(item),
        )
        .filter(Boolean)
        .join(", ");
      if (rendered) out.push({ key: fullKey, label, value: rendered });
    } else if (typeof v === "object") {
      out.push(...flattenEntities(v as Record<string, unknown>, k));
    } else {
      out.push({ key: fullKey, label, value: String(v) });
    }
  }
  return out;
}

/** CRITICAL / HIGH warm-handoff card: 3-line summary, extracted details, urgency, Take Over & Resolve. */
export function HandoffCard({ esc, label }: { esc: Escalation; label?: string | null }) {
  const [busy, setBusy] = useState<"takeover" | "resolve" | null>(null);
  const [err, setErr] = useState<string | null>(null);
  const open = esc.status === "OPEN";
  const takenOver = esc.status === "TAKEN_OVER";
  const resolved = esc.status === "RESOLVED";
  const critical = esc.urgency === "CRITICAL";
  const lines = esc.summary.split("\n").filter(Boolean);
  const entityPills = flattenEntities(esc.entities ?? {});

  const takeOver = async () => {
    setBusy("takeover");
    setErr(null);
    try {
      await postJSON(`/api/admin/escalations/${encodeURIComponent(esc.id)}/takeover`, { staff: "nurse_station" });
    } catch (e) {
      setErr(errorText(e));
    } finally {
      setBusy(null);
    }
  };

  const resolveHandoff = async () => {
    setBusy("resolve");
    setErr(null);
    try {
      await postJSON(`/api/admin/escalations/${encodeURIComponent(esc.id)}/resolve`, {
        staff: "nurse_station",
        return_to_ai: true,
      });
    } catch (e) {
      setErr(errorText(e));
    } finally {
      setBusy(null);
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

      {entityPills.length > 0 && (
        <div className="mb-4 flex flex-wrap gap-2 border-y border-black/10 py-3 text-sm">
          {entityPills.map((item) => (
            <span
              key={item.key}
              className="inline-flex items-center gap-1.5 rounded-lg border border-[#DDE6E1] bg-white px-2.5 py-1 text-sm"
            >
              <span className="font-medium text-[#4B615A]">{item.label}:</span>
              <span className="font-semibold text-[#0D1F1B]">{item.value}</span>
            </span>
          ))}
        </div>
      )}

      <div className="flex flex-wrap items-center gap-3">
        {open && (
          <button
            type="button"
            onClick={takeOver}
            disabled={busy !== null}
            className="h-11 cursor-pointer rounded-xl bg-red-600 px-5 text-sm font-semibold text-white transition-colors duration-200 hover:bg-red-700 disabled:cursor-not-allowed disabled:opacity-60"
          >
            {busy === "takeover" ? "Connecting..." : "Take Over Call"}
          </button>
        )}
        {takenOver && <Pill tone="amber">Nurse connected, AI paused</Pill>}
        {(open || takenOver) && (
          <button
            type="button"
            onClick={resolveHandoff}
            disabled={busy !== null}
            className="h-11 cursor-pointer rounded-xl border border-[#CBD7D1] bg-white px-4 text-sm font-semibold text-[#0B2922] transition-colors duration-200 hover:bg-[#EEF3F0] disabled:cursor-not-allowed disabled:opacity-60"
          >
            {busy === "resolve" ? "Resolving..." : "Resolve & Return to AI"}
          </button>
        )}
        {resolved && (
          <Pill tone="green">
            Resolved, returned to AI{esc.resolved_at ? ` · ${fmtTime(esc.resolved_at)}` : ""}
          </Pill>
        )}
      </div>
      {err && <p className="mt-2 text-sm text-red-600">{err}</p>}
    </article>
  );
}
