"use client";

import { useEffect, useMemo, useState } from "react";
import { getJSON } from "@/lib/api";
import type { Escalation, SessionPublic, SessionResponse } from "@/lib/types";
import { type SessionView, fmtMs, fmtTime, useWorkspace } from "@/lib/workspace";
import { HandoffCard } from "./HandoffCard";
import { EmptyNote, Pill, StateBadge, cx } from "./ui";

export function LiveSupervisionTab() {
  const ws = useWorkspace();

  // Handoff cards: persisted escalations (OPD snapshot) merged with live alerts.
  const escalations = useMemo(() => {
    const byId = new Map<string, Escalation>();
    for (const e of ws.opd?.escalations ?? []) byId.set(e.id, e);
    for (const e of Object.values(ws.feed.escalationAlerts)) if (!byId.has(e.id)) byId.set(e.id, e);
    return [...byId.values()].sort((a, b) => (a.status === "OPEN" ? 0 : 1) - (b.status === "OPEN" ? 0 : 1) || b.created_at.localeCompare(a.created_at));
  }, [ws.opd, ws.feed.escalationAlerts]);
  const openCount = escalations.filter((e) => e.status === "OPEN").length;

  const sessionMeta = useMemo(() => new Map((ws.opd?.sessions ?? []).map((s) => [s.session_id, s])), [ws.opd]);
  const labelFor = (sid: string) => {
    const m = sessionMeta.get(sid);
    return m ? `${m.patient_name ?? "Unregistered"} · ${m.phone_masked ?? "—"}` : null;
  };

  const calls = useMemo(() => Object.values(ws.feed.sessions).sort((a, b) => b.lastSeq - a.lastSeq), [ws.feed.sessions]);
  const selectedId = ws.focusSessionId && ws.feed.sessions[ws.focusSessionId] ? ws.focusSessionId : calls[0]?.sessionId ?? null;
  const selected = selectedId ? ws.feed.sessions[selectedId] : null;

  return (
    <div className="space-y-3 p-3">
      {escalations.length > 0 && (
        <section aria-label="Warm handoffs" className="space-y-2">
          {openCount > 0 && <p className="text-xs font-semibold text-red-700">{openCount} open escalation{openCount > 1 ? "s" : ""} — a human must respond</p>}
          {escalations.slice(0, 3).map((e) => (
            <HandoffCard key={e.id} esc={e} label={labelFor(e.session_id)?.split(" · ")[0] ?? null} />
          ))}
        </section>
      )}

      <section aria-label="Active calls">
        <h3 className="mb-1.5 text-[11px] font-semibold tracking-wide text-slate-500 uppercase">Active conversations</h3>
        {calls.length === 0 ? (
          <EmptyNote>No live conversations yet. Start a call in the Voice Caller pane.</EmptyNote>
        ) : (
          <div className="flex gap-1.5 overflow-x-auto pb-1">
            {calls.map((c) => (
              <button
                key={c.sessionId}
                type="button"
                onClick={() => ws.setFocusSessionId(c.sessionId)}
                className={cx(
                  "min-w-[150px] shrink-0 rounded-lg border px-2 py-1.5 text-left",
                  c.sessionId === selectedId ? "border-teal-400 bg-teal-50" : "border-slate-200 bg-white hover:bg-slate-50",
                )}
              >
                <div className="flex items-center justify-between gap-1">
                  <span className="truncate text-xs font-medium text-slate-800">{labelFor(c.sessionId)?.split(" · ")[0] ?? "Caller"}</span>
                  <StateBadge state={c.state ?? sessionMeta.get(c.sessionId)?.journey_state} size="xs" />
                </div>
                <div className="truncate text-[10px] text-slate-500">
                  {sessionMeta.get(c.sessionId)?.phone_masked ?? c.sessionId} · {fmtTime(c.lastTs)}
                </div>
              </button>
            ))}
          </div>
        )}
      </section>

      {selected && <SessionDetail view={selected} label={labelFor(selected.sessionId)} />}
    </div>
  );
}

const JOURNEY = ["NEW", "INTAKE", "BOOKED", "PRE_VISIT", "IN_HOSPITAL", "FOLLOW_UP"];

function SessionDetail({ view, label }: { view: SessionView; label: string | null }) {
  const [session, setSession] = useState<SessionPublic | null>(null);

  // Entities live in the journey row; re-read it whenever this session gets a new event.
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
    <section className="space-y-3" aria-label="Selected conversation">
      <div className="rounded-xl border border-slate-200 p-3">
        <div className="mb-2 flex flex-wrap items-center justify-between gap-2">
          <div className="min-w-0">
            <p className="truncate text-sm font-semibold text-slate-900">{label ?? "Caller"}</p>
            <p className="truncate font-mono text-[10px] text-slate-400">{view.sessionId}</p>
          </div>
          <StateBadge state={state} />
        </div>
        <div className="flex flex-wrap items-center gap-1" aria-label="Patient journey">
          {JOURNEY.map((s, i) => (
            <span key={s} className="flex items-center gap-1">
              <span className={cx("rounded px-1.5 py-0.5 text-[10px] font-semibold", s === state ? "bg-teal-600 text-white" : reached.has(s) ? "bg-teal-100 text-teal-800" : "bg-slate-100 text-slate-400")}>
                {s}
              </span>
              {i < JOURNEY.length - 1 && <span className="text-[10px] text-slate-300">→</span>}
            </span>
          ))}
          {state === "ESCALATED" && <span className="ml-1 rounded bg-red-600 px-1.5 py-0.5 text-[10px] font-bold text-white">ESCALATED</span>}
        </div>
      </div>

      <div className="grid gap-3 2xl:grid-cols-2">
        <div className="rounded-xl border border-slate-200">
          <h4 className="border-b border-slate-100 px-3 py-1.5 text-[11px] font-semibold tracking-wide text-slate-500 uppercase">Live transcript (PII-masked)</h4>
          <div className="max-h-72 space-y-1.5 overflow-y-auto p-3">
            {view.transcript.length === 0 && <EmptyNote>Waiting for the first turn…</EmptyNote>}
            {view.transcript.map((t) => (
              <div key={t.key} className="text-xs">
                <span className={cx("mr-1 font-semibold", t.role === "USER" ? "text-sky-700" : "text-teal-700")}>{t.role === "USER" ? "Caller" : "Agent"}</span>
                <span className="text-[10px] text-slate-400">{t.channel}</span>
                {t.status === "INTERRUPTED" && <Pill tone="amber">interrupted −{t.droppedChars ?? 0} chars</Pill>}
                {t.status === "SPEAKING" && <Pill tone="teal">speaking…</Pill>}
                {t.safety && t.safety.action !== "ALLOW" && (
                  <Pill tone="red" title={t.safety.reason ?? ""}>
                    {t.safety.gate_triggered} {t.safety.urgency !== "NONE" ? t.safety.urgency : t.safety.action}
                  </Pill>
                )}
                {t.sttConfidence !== null && t.sttConfidence !== undefined && t.role === "USER" && t.sttConfidence < 1 && (
                  <span className="ml-1 text-[10px] text-slate-400">conf {t.sttConfidence.toFixed(2)}</span>
                )}
                <p className="text-slate-800">{t.text}</p>
              </div>
            ))}
          </div>
        </div>

        <div className="rounded-xl border border-slate-200">
          <h4 className="border-b border-slate-100 px-3 py-1.5 text-[11px] font-semibold tracking-wide text-slate-500 uppercase">Extracted entities</h4>
          <dl className="max-h-72 space-y-1 overflow-y-auto p-3 text-xs">
            {entities.length === 0 && <EmptyNote>Nothing extracted yet.</EmptyNote>}
            {entities.map(([k, v]) => (
              <div key={k} className="grid grid-cols-[110px_1fr] gap-2">
                <dt className="truncate font-medium text-slate-500">{k}</dt>
                <dd className="font-mono text-[11px] break-words text-slate-800">{typeof v === "string" ? v : JSON.stringify(v)}</dd>
              </div>
            ))}
          </dl>
        </div>
      </div>

      <div className="rounded-xl border border-slate-200">
        <h4 className="flex items-center justify-between border-b border-slate-100 px-3 py-1.5 text-[11px] font-semibold tracking-wide text-slate-500 uppercase">
          <span>Tool-call trace</span>
          {view.latency && (
            <span className="font-mono normal-case">
              gate1 {fmtMs(view.latency.gate1_ms)} · llm+tools {fmtMs(view.latency.llm_tool_ms)} · e2e {fmtMs(view.latency.total_e2e_ms ?? view.latency.total_ms)}
            </span>
          )}
        </h4>
        <div className="max-h-80 space-y-1.5 overflow-y-auto p-3">
          {view.toolCalls.length === 0 && <EmptyNote>No HMS tool calls yet.</EmptyNote>}
          {[...view.toolCalls].reverse().map((c) => (
            <details key={c.key} className="rounded-lg bg-slate-50 px-2 py-1 text-xs">
              <summary className="flex cursor-pointer items-center gap-2">
                <span className="font-mono font-semibold text-slate-800">{c.tool}</span>
                <Pill tone={c.status === "OK" ? "green" : c.status === "FAILED" ? "red" : "amber"}>{c.status}</Pill>
                {c.attempts && c.attempts > 1 && <span className="text-[10px] text-slate-500">{c.attempts} attempts</span>}
                <span className="ml-auto font-mono text-[10px] text-slate-500">{fmtMs(c.latency_ms)}</span>
              </summary>
              <pre className="mt-1 max-h-60 overflow-auto rounded bg-slate-900 p-2 text-[10px] leading-snug text-emerald-200">
                {JSON.stringify({ args: c.args, result: c.result, error: c.error ?? undefined }, null, 2)}
              </pre>
            </details>
          ))}
        </div>
      </div>
    </section>
  );
}
