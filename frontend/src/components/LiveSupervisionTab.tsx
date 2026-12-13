"use client";

import { useEffect, useMemo, useState } from "react";
import { getJSON } from "@/lib/api";
import type { AuditEntry, AuditResponse, Escalation, SessionPublic, SessionResponse } from "@/lib/types";
import { type SessionView, fmtMs, fmtTime, useWorkspace } from "@/lib/workspace";
import { HandoffCard } from "./HandoffCard";
import { EmptyNote, Pill, StateBadge, cx } from "./ui";

const JOURNEY: { key: string; label: string }[] = [
  { key: "NEW", label: "New" },
  { key: "INTAKE", label: "Intake" },
  { key: "BOOKED", label: "Booked" },
  { key: "PRE_VISIT", label: "Pre-visit" },
  { key: "IN_HOSPITAL", label: "In clinic" },
  { key: "FOLLOW_UP", label: "Follow-up" },
];

const TOOL_LABELS: Record<string, string> = {
  patient_lookup: "Look up patient",
  register_patient: "Register patient",
  check_availability: "Check doctor slots",
  book_appointment: "Book appointment",
  reschedule_appointment: "Reschedule appointment",
  cancel_appointment: "Cancel appointment",
  get_queue_status: "Check queue status",
  get_billing_and_report_status: "Check billing & reports",
  retrieve_hospital_policy: "Verify hospital policy",
  escalate_to_staff: "Escalate to staff",
};

function toolStatusBadge(status: string): { tone: "green" | "red" | "amber" | "slate"; label: string } {
  switch (status) {
    case "OK":
      return { tone: "green", label: "Completed" };
    case "FAILED":
      return { tone: "red", label: "Failed" };
    case "ERROR":
      return { tone: "red", label: "Error" };
    case "REJECTED":
      return { tone: "amber", label: "Rejected" };
    default:
      return { tone: "slate", label: status || "Unknown" };
  }
}

function auditEventTone(eventType: string): "red" | "amber" | "green" | "teal" | "sky" | "slate" {
  if (eventType.includes("BLOCKED") || eventType.includes("FAILURE") || eventType === "ESCALATION_CREATED") return "red";
  if (eventType.includes("FALLBACK") || eventType === "ESCALATION_TAKEN_OVER") return "amber";
  if (eventType === "ESCALATION_RESOLVED" || eventType === "APPOINTMENT_CANCELLED") return "green";
  if (eventType === "SAFETY_DECISION" || eventType === "STATE_TRANSITION") return "teal";
  if (eventType === "TOOL_CALL" || eventType === "WHATSAPP_ACTION") return "sky";
  return "slate";
}

function humanizeTool(name: string): string {
  if (TOOL_LABELS[name]) return TOOL_LABELS[name];
  const s = name.replaceAll("_", " ").trim();
  return s ? s[0].toUpperCase() + s.slice(1) : name;
}

function humanizeKey(key: string): string {
  const s = key.replaceAll("_", " ").trim();
  return s ? s[0].toUpperCase() + s.slice(1) : key;
}

function formatEntityValue(v: unknown): string {
  if (v === null || v === undefined) return "";
  if (typeof v === "string" || typeof v === "number" || typeof v === "boolean") return String(v);
  if (Array.isArray(v)) return v.map(formatEntityValue).filter(Boolean).join(", ");
  if (typeof v === "object") {
    return Object.entries(v as Record<string, unknown>)
      .filter(([, val]) => val !== null && val !== undefined && val !== "")
      .map(([k, val]) => `${humanizeKey(k)}: ${formatEntityValue(val)}`)
      .join(" · ");
  }
  return String(v);
}

export function LiveSupervisionTab() {
  const ws = useWorkspace();

  const escalations = useMemo(() => {
    const byId = new Map<string, Escalation>();
    for (const e of ws.opd?.escalations ?? []) byId.set(e.id, e);
    for (const e of Object.values(ws.feed.escalationAlerts)) if (!byId.has(e.id)) byId.set(e.id, e);
    return [...byId.values()].sort(
      (a, b) =>
        (a.status === "OPEN" ? 0 : 1) - (b.status === "OPEN" ? 0 : 1) || b.created_at.localeCompare(a.created_at),
    );
  }, [ws.opd, ws.feed.escalationAlerts]);

  const openCount = escalations.filter((e) => e.status === "OPEN").length;

  const sessionMeta = useMemo(
    () => new Map((ws.opd?.sessions ?? []).map((s) => [s.session_id, s])),
    [ws.opd],
  );
  const labelFor = (sid: string) => {
    const m = sessionMeta.get(sid);
    return m ? `${m.patient_name ?? "Unregistered caller"}, ${m.phone_masked ?? "masked"}` : null;
  };

  const calls = useMemo(
    () => Object.values(ws.feed.sessions).sort((a, b) => b.lastSeq - a.lastSeq),
    [ws.feed.sessions],
  );
  const selectedId =
    ws.focusSessionId && ws.feed.sessions[ws.focusSessionId] ? ws.focusSessionId : (calls[0]?.sessionId ?? null);
  const selected = selectedId ? ws.feed.sessions[selectedId] : null;

  return (
    <div className="space-y-5 p-5">
      {escalations.length > 0 && (
        <section aria-label="Warm handoffs" className="space-y-3">
          {openCount > 0 && (
            <p className="text-sm font-semibold text-red-700">
              {openCount} open escalation{openCount > 1 ? "s" : ""} requiring nurse takeover
            </p>
          )}
          {escalations.slice(0, 3).map((e) => (
            <HandoffCard key={e.id} esc={e} label={labelFor(e.session_id)?.split(", ")[0] ?? null} />
          ))}
        </section>
      )}

      <section aria-label="Active conversations">
        <h3 className="mb-2.5 text-sm font-semibold text-[#0D1F1B]">Active conversations</h3>
        {calls.length === 0 ? (
          <EmptyNote>No live conversations yet. Start a call in the Voice Desk on the left.</EmptyNote>
        ) : (
          <div className="console-scroll flex gap-2.5 overflow-x-auto pb-1">
            {calls.map((c) => {
              const meta = sessionMeta.get(c.sessionId);
              const active = c.sessionId === selectedId;
              return (
                <button
                  key={c.sessionId}
                  type="button"
                  onClick={() => ws.setFocusSessionId(c.sessionId)}
                  className={cx(
                    "min-w-[200px] shrink-0 cursor-pointer rounded-xl border px-4 py-3 text-left transition-colors duration-200",
                    active
                      ? "border-[#0F766E] bg-teal-50/70"
                      : "border-[#DDE6E1] bg-white hover:bg-[#F7F9F8]",
                  )}
                >
                  <div className="flex items-center justify-between gap-2">
                    <span className="truncate text-sm font-semibold text-[#0D1F1B]">
                      {meta?.patient_name ?? "Caller"}
                    </span>
                    <StateBadge state={c.state ?? meta?.journey_state} />
                  </div>
                  <div className="mt-1 truncate text-sm text-[#4B615A] tabular-nums">
                    {meta?.phone_masked ?? "In progress"} · {fmtTime(c.lastTs)}
                  </div>
                </button>
              );
            })}
          </div>
        )}
      </section>

      {selected && <SessionDetail view={selected} label={labelFor(selected.sessionId)} />}

      <AuditHistoryPanel
        selectedSessionId={selectedId}
        refreshSignal={ws.feed.lastSeq + ws.feed.opdTick + ws.feed.resetEpoch}
      />
    </div>
  );
}

function SessionDetail({ view, label }: { view: SessionView; label: string | null }) {
  const [session, setSession] = useState<SessionPublic | null>(null);

  useEffect(() => {
    let cancelled = false;
    const t = setTimeout(() => {
      getJSON<SessionResponse>(`/api/sessions/${encodeURIComponent(view.sessionId)}`, { turns: 1 })
        .then((r) => !cancelled && setSession(r.session))
        .catch(() => !cancelled && setSession(null));
    }, 120);
    return () => {
      cancelled = true;
      clearTimeout(t);
    };
  }, [view.sessionId, view.lastSeq]);

  const state = view.state ?? session?.journey_state ?? null;
  const reached = new Set([...view.path, state ?? ""]);
  const entities = Object.entries(session?.extracted_entities ?? {}).filter(([k]) => !k.startsWith("_"));

  return (
    <section className="space-y-4" aria-label="Selected conversation">
      <div className="rounded-2xl border border-[#DDE6E1] bg-white p-4">
        <div className="mb-3 flex flex-wrap items-center justify-between gap-3">
          <p className="truncate text-base font-semibold text-[#0D1F1B]">{label ?? "Active caller"}</p>
          <StateBadge state={state} />
        </div>
        <div className="flex flex-wrap items-center gap-1.5" aria-label="Patient journey">
          {JOURNEY.map((s, i) => (
            <span key={s.key} className="flex items-center gap-1.5">
              <span
                className={cx(
                  "rounded-lg px-2.5 py-1 text-sm font-medium",
                  s.key === state
                    ? "bg-[#0F766E] font-semibold text-white"
                    : reached.has(s.key)
                      ? "bg-teal-50 font-semibold text-[#0F766E]"
                      : "bg-[#EEF3F0] text-[#6D827B]",
                )}
              >
                {s.label}
              </span>
              {i < JOURNEY.length - 1 && <span className="text-sm text-[#CBD7D1]">→</span>}
            </span>
          ))}
          {state === "ESCALATED" && (
            <span className="ml-1 rounded-lg bg-red-600 px-2.5 py-1 text-sm font-semibold text-white">
              Escalated
            </span>
          )}
        </div>
      </div>

      <div className="grid grid-cols-1 gap-4 2xl:grid-cols-[1.25fr_0.75fr]">
        <div className="min-w-0 rounded-2xl border border-[#DDE6E1] bg-white">
          <h4 className="border-b border-[#DDE6E1] px-4 py-3 text-sm font-semibold text-[#0D1F1B]">
            Conversation transcript
          </h4>
          <div className="console-scroll max-h-72 space-y-3 overflow-y-auto p-4">
            {view.transcript.length === 0 && <EmptyNote>Waiting for the first turn...</EmptyNote>}
            {view.transcript.map((t) => (
              <div key={t.key} className="text-sm leading-relaxed">
                <div className="mb-0.5 flex flex-wrap items-center gap-2">
                  <span className={cx("font-semibold", t.role === "USER" ? "text-[#0369A1]" : "text-[#0F766E]")}>
                    {t.role === "USER" ? "Caller" : "Receptionist"}
                  </span>
                  {t.status === "INTERRUPTED" && <Pill tone="amber">Interrupted</Pill>}
                  {t.status === "SPEAKING" && <Pill tone="teal">Speaking</Pill>}
                  {t.safety && t.safety.action !== "ALLOW" && (
                    <Pill tone="red" title={t.safety.reason ?? ""}>
                      {t.safety.action === "ESCALATE" ? "Escalated" : "Boundary applied"}
                    </Pill>
                  )}
                </div>
                <p className="text-[#0D1F1B]">{t.text}</p>
              </div>
            ))}
          </div>
        </div>

        <div className="min-w-0 rounded-2xl border border-[#DDE6E1] bg-white">
          <h4 className="border-b border-[#DDE6E1] px-4 py-3 text-sm font-semibold text-[#0D1F1B]">
            Captured details
          </h4>
          <dl className="console-scroll max-h-72 space-y-2.5 overflow-y-auto p-4 text-sm">
            {entities.length === 0 && <EmptyNote>No details captured yet.</EmptyNote>}
            {entities.map(([k, v]) => (
              <div key={k} className="grid grid-cols-[155px_1fr] gap-3 border-b border-[#EEF3F0] pb-2 last:border-b-0 last:pb-0">
                <dt className="font-medium text-[#4B615A]">{humanizeKey(k)}</dt>
                <dd className="min-w-0 break-words font-semibold text-[#0D1F1B]">{formatEntityValue(v)}</dd>
              </div>
            ))}
          </dl>
        </div>
      </div>

      <div className="rounded-2xl border border-[#DDE6E1] bg-white">
        <h4 className="border-b border-[#DDE6E1] px-4 py-3 text-sm font-semibold text-[#0D1F1B]">
          Hospital system actions
        </h4>
        <div className="console-scroll max-h-72 space-y-2 overflow-y-auto p-4">
          {view.toolCalls.length === 0 && <EmptyNote>No hospital schedule actions yet.</EmptyNote>}
          {[...view.toolCalls].reverse().map((c) => {
            const badge = toolStatusBadge(c.status);
            return (
              <details key={c.key} className="rounded-xl border border-[#DDE6E1] bg-[#F7F9F8] px-3.5 py-2.5 text-sm">
                <summary className="flex cursor-pointer items-center gap-3">
                  <span className="font-semibold text-[#0D1F1B]">{humanizeTool(c.tool)}</span>
                  <Pill tone={badge.tone}>{badge.label}</Pill>
                  <span className="ml-auto flex items-center gap-3 text-sm text-[#4B615A] tabular-nums">
                    {c.latency_ms !== undefined && <span>{fmtMs(c.latency_ms)}</span>}
                    <span>{fmtTime(c.ts)}</span>
                  </span>
                </summary>
                <pre className="mt-2.5 max-h-56 overflow-auto rounded-xl bg-[#0B2922] p-3 text-sm leading-snug text-emerald-100">
                  {JSON.stringify({ args: c.args, result: c.result, error: c.error ?? undefined }, null, 2)}
                </pre>
              </details>
            );
          })}
        </div>
      </div>
    </section>
  );
}

function AuditHistoryPanel({
  selectedSessionId,
  refreshSignal,
}: {
  selectedSessionId: string | null;
  refreshSignal: number;
}) {
  const [scope, setScope] = useState<"session" | "all">(selectedSessionId ? "session" : "all");
  const [entries, setEntries] = useState<AuditEntry[]>([]);
  const [loading, setLoading] = useState(false);

  const effectiveScope = scope === "session" && selectedSessionId ? "session" : "all";

  useEffect(() => {
    let cancelled = false;
    setLoading(true);
    const t = setTimeout(() => {
      getJSON<AuditResponse>("/api/admin/audit", {
        session_id: effectiveScope === "session" ? (selectedSessionId ?? undefined) : undefined,
        limit: 50,
      })
        .then((r) => {
          if (!cancelled) setEntries(r.entries);
        })
        .catch(() => {
          if (!cancelled) setEntries([]);
        })
        .finally(() => {
          if (!cancelled) setLoading(false);
        });
    }, 150);
    return () => {
      cancelled = true;
      clearTimeout(t);
    };
  }, [effectiveScope, selectedSessionId, refreshSignal]);

  return (
    <section aria-label="Audit history" className="rounded-2xl border border-[#DDE6E1] bg-white">
      <div className="flex flex-wrap items-center justify-between gap-3 border-b border-[#DDE6E1] px-4 py-3">
        <div className="flex items-center gap-2.5">
          <h4 className="text-sm font-semibold text-[#0D1F1B]">Audit history</h4>
          <span className="text-sm text-[#4B615A] tabular-nums">({entries.length})</span>
        </div>
        <div role="tablist" aria-label="Audit scope" className="inline-flex rounded-xl bg-[#EEF3F0] p-1">
          <button
            type="button"
            role="tab"
            aria-selected={effectiveScope === "session"}
            disabled={!selectedSessionId}
            onClick={() => setScope("session")}
            className={cx(
              "cursor-pointer rounded-lg px-3 py-1 text-sm font-medium transition-colors duration-200 disabled:cursor-not-allowed disabled:opacity-45",
              effectiveScope === "session"
                ? "bg-white text-[#0D1F1B] shadow-sm ring-1 ring-[#DDE6E1]"
                : "text-[#4B615A] hover:text-[#0D1F1B]",
            )}
          >
            Selected session
          </button>
          <button
            type="button"
            role="tab"
            aria-selected={effectiveScope === "all"}
            onClick={() => setScope("all")}
            className={cx(
              "cursor-pointer rounded-lg px-3 py-1 text-sm font-medium transition-colors duration-200",
              effectiveScope === "all"
                ? "bg-white text-[#0D1F1B] shadow-sm ring-1 ring-[#DDE6E1]"
                : "text-[#4B615A] hover:text-[#0D1F1B]",
            )}
          >
            All recent
          </button>
        </div>
      </div>

      <div className="console-scroll max-h-80 space-y-2 overflow-y-auto p-4">
        {loading && entries.length === 0 ? (
          <p className="py-4 text-center text-sm text-[#4B615A]">Loading audit trail...</p>
        ) : entries.length === 0 ? (
          <EmptyNote>No audit entries recorded yet for this scope.</EmptyNote>
        ) : (
          entries.map((entry) => (
            <details key={entry.id} className="rounded-xl border border-[#DDE6E1] bg-[#F7F9F8] px-3.5 py-2.5 text-sm">
              <summary className="flex cursor-pointer flex-wrap items-center gap-2.5">
                <Pill tone={auditEventTone(entry.event_type)}>{entry.event_type}</Pill>
                <span className="min-w-0 flex-1 truncate font-medium text-[#0D1F1B]">{entry.summary}</span>
                <span className="text-sm text-[#4B615A]">{entry.actor}</span>
                {entry.latency_ms !== null && (
                  <span className="text-sm text-[#4B615A] tabular-nums">{fmtMs(entry.latency_ms)}</span>
                )}
                <span className="text-sm text-[#4B615A] tabular-nums">{fmtTime(entry.created_at)}</span>
              </summary>
              <pre className="mt-2.5 max-h-56 overflow-auto rounded-xl bg-[#0B2922] p-3 text-sm leading-snug text-emerald-100">
                {JSON.stringify(entry.payload, null, 2)}
              </pre>
            </details>
          ))
        )}
      </div>
    </section>
  );
}
