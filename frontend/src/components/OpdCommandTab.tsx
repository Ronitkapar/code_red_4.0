"use client";

import { useMemo, useState } from "react";
import { errorText, postJSON } from "@/lib/api";
import type { LabReportRow } from "@/lib/types";
import { fmtTime, useWorkspace } from "@/lib/workspace";
import { EmptyNote, Pill, StateBadge, Toggle, cx } from "./ui";

const OT_DELAY_MINS = 30; // demo control: the size of the simulated OT overrun

interface Affected {
  patient_id: string;
  patient_name: string;
  slot_time: string;
  expected_start: string;
}

export function OpdCommandTab() {
  const ws = useWorkspace();
  const opd = ws.opd;
  const [busy, setBusy] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [affected, setAffected] = useState<{ doctor: string; rows: Affected[] } | null>(null);

  const run = async (key: string, fn: () => Promise<void>) => {
    setBusy(key);
    setError(null);
    try {
      await fn();
    } catch (e) {
      setError(errorText(e));
    } finally {
      setBusy(null);
      ws.refreshOpd();
    }
  };

  const setTimeoutFault = (on: boolean) =>
    run("hms", async () => {
      await postJSON("/api/admin/faults", { hms_timeout: on });
    });

  const setDelay = (doctorId: string, name: string, on: boolean) =>
    run(`delay:${doctorId}`, async () => {
      const r = await postJSON<{ affected_patients: Affected[] }>("/api/admin/faults", {
        doctor_delay: { doctor_id: doctorId, delay_mins: on ? OT_DELAY_MINS : 0, reason: "an emergency OT case" },
      });
      setAffected(on ? { doctor: name, rows: r.affected_patients } : null);
    });

  const followUp = (patientId: string) =>
    run(`fu:${patientId}`, async () => {
      await postJSON("/api/admin/followups/trigger", { type: "UNCLAIMED_LAB_REPORT", patient_id: patientId });
    });

  const reportsByPatient = useMemo(() => {
    const m = new Map<string, LabReportRow[]>();
    for (const r of opd?.unclaimed_reports ?? []) m.set(r.patient_id, [...(m.get(r.patient_id) ?? []), r]);
    return [...m.entries()];
  }, [opd]);

  if (!opd) return <div className="p-3"><EmptyNote>{ws.opdError ? `Backend unavailable: ${ws.opdError}` : "Loading OPD snapshot…"}</EmptyNote></div>;

  const hms = opd.faults.hms_timeout;
  return (
    <div className="space-y-3 p-3">
      {error && <p className="rounded-md bg-red-50 px-2 py-1 text-xs text-red-700">{error}</p>}

      <section className={cx("rounded-xl border p-3", hms ? "border-red-300 bg-red-50" : "border-slate-200")}>
        <div className="flex items-center justify-between gap-3">
          <div>
            <h3 className="text-sm font-semibold text-slate-900">Simulate HMS Timeout</h3>
            <p className="text-xs text-slate-500">Every HMS tool returns 503. The agent must refuse honestly and offer a human — never guess a slot.</p>
          </div>
          <Toggle checked={hms} onChange={setTimeoutFault} disabled={busy === "hms"} label="Simulate HMS timeout" tone="red" />
        </div>
        {hms && <p className="mt-2 text-xs font-semibold text-red-700">Fault active — TOOL_FAILURE events will appear in the trace.</p>}
      </section>

      <section className="rounded-xl border border-slate-200">
        <h3 className="border-b border-slate-100 px-3 py-2 text-sm font-semibold text-slate-900">Doctors · {OT_DELAY_MINS}-min OT delay</h3>
        <ul className="divide-y divide-slate-100">
          {opd.doctors.map((d) => {
            const delayed = d.delay_mins > 0;
            return (
              <li key={d.id} className={cx("flex items-center gap-3 px-3 py-2", delayed && "bg-amber-50")}>
                <div className="min-w-0 flex-1">
                  <p className="truncate text-xs font-medium text-slate-900">{d.name}</p>
                  <p className="truncate text-[11px] text-slate-500">{d.department} · {d.room_no}</p>
                </div>
                <Pill tone={delayed ? "amber" : "green"}>{delayed ? `+${d.delay_mins} min` : "On time"}</Pill>
                <Toggle checked={delayed} onChange={(on) => setDelay(d.id, d.name, on)} disabled={busy === `delay:${d.id}`} label={`${OT_DELAY_MINS}-minute delay for ${d.name}`} tone="amber" />
              </li>
            );
          })}
        </ul>
        {affected && (
          <div className="border-t border-amber-200 bg-amber-50 px-3 py-2 text-xs">
            <p className="font-semibold text-amber-900">
              {affected.rows.length ? `WhatsApp delay alert + alternate-doctor option sent to ${affected.rows.length} patient(s) of ${affected.doctor}:` : `No booked patients affected for ${affected.doctor}.`}
            </p>
            <ul className="mt-1 space-y-0.5 text-amber-900">
              {affected.rows.map((a) => (
                <li key={a.patient_id}>
                  {a.patient_name}: {fmtTime(a.slot_time)} → expected {fmtTime(a.expected_start)}
                </li>
              ))}
            </ul>
          </div>
        )}
      </section>

      <section className="rounded-xl border border-slate-200">
        <h3 className="border-b border-slate-100 px-3 py-2 text-sm font-semibold text-slate-900">Waitlist Backfill Feed</h3>
        <div className="space-y-2 p-3">
          {ws.feed.backfills.map((b, i) => {
            const name = opd.patients.find((p) => p.id === b.patient_id)?.name ?? b.patient_id;
            return (
              <div key={b.key} className={cx("rounded-lg border border-emerald-300 bg-emerald-50 p-2 text-xs", i === 0 && "backfill-flash")}>
                <p className="font-semibold text-emerald-900">⚡ Backfill triggered · {name} offered the freed slot</p>
                <p className="mt-0.5 whitespace-pre-line text-emerald-900/80">{b.body}</p>
                <p className="mt-0.5 text-[10px] text-emerald-700">{fmtTime(b.ts)} · from session {b.triggered_by_session}</p>
              </div>
            );
          })}
          {opd.waitlist.length === 0 ? (
            <EmptyNote>Waitlist is empty.</EmptyNote>
          ) : (
            <table className="w-full text-left text-xs">
              <thead className="text-[10px] tracking-wide text-slate-500 uppercase">
                <tr>
                  <th className="py-1">#</th>
                  <th>Patient</th>
                  <th>Wants</th>
                  <th>Status</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-100">
                {opd.waitlist.map((w) => (
                  <tr key={w.id}>
                    <td className="py-1.5 text-slate-500">{w.priority}</td>
                    <td className="font-medium text-slate-800">{w.patient_name}</td>
                    <td className="text-slate-600">{w.department} {w.preferred_window}</td>
                    <td>
                      <Pill tone={w.status === "OFFERED" ? "green" : w.status === "BOOKED" ? "teal" : "slate"}>
                        {w.status}
                        {w.offered_slot_time ? ` · ${fmtTime(w.offered_slot_time)}` : ""}
                      </Pill>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          )}
        </div>
      </section>

      <section className="rounded-xl border border-slate-200">
        <h3 className="border-b border-slate-100 px-3 py-2 text-sm font-semibold text-slate-900">Unclaimed Lab Reports · revenue leakage</h3>
        <ul className="divide-y divide-slate-100">
          {reportsByPatient.length === 0 && <li className="p-3"><EmptyNote>No unclaimed ready reports.</EmptyNote></li>}
          {reportsByPatient.map(([pid, rows]) => {
            const sent = rows.map((r) => r.follow_up_sent_at).filter(Boolean).sort().pop();
            const session = opd.sessions.find((s) => s.patient_id === pid);
            return (
              <li key={pid} className="flex items-center gap-3 px-3 py-2">
                <div className="min-w-0 flex-1">
                  <p className="flex items-center gap-1.5 text-xs font-medium text-slate-900">
                    {rows[0].patient_name}
                    {session && <StateBadge state={session.journey_state} size="xs" />}
                  </p>
                  <p className="text-[11px] text-slate-500">
                    {rows.map((r) => r.test_name).join(", ")} · ready since {rows[0].ready_at?.slice(0, 10)}
                  </p>
                  {sent && <p className="text-[11px] text-emerald-700">✓ AI follow-up sent on WhatsApp at {fmtTime(sent)}</p>}
                </div>
                <button
                  type="button"
                  onClick={() => followUp(pid)}
                  disabled={busy === `fu:${pid}`}
                  className="shrink-0 rounded-lg bg-teal-600 px-2.5 py-1.5 text-xs font-semibold text-white hover:bg-teal-500 disabled:opacity-50"
                >
                  {sent ? "Resend Follow-Up" : "Trigger AI Follow-Up"}
                </button>
              </li>
            );
          })}
        </ul>
      </section>
    </div>
  );
}
