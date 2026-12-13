"use client";

import { useMemo, useState } from "react";
import { errorText, postJSON } from "@/lib/api";
import type { LabReportRow } from "@/lib/types";
import { fmtTime, useWorkspace } from "@/lib/workspace";
import { EmptyNote, Pill, StateBadge, Toggle, cx } from "./ui";

const OT_DELAY_MINS = 30;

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

  const recoverNoShow = (appointmentId: string, patientId: string) =>
    run(`ns:${appointmentId}`, async () => {
      await postJSON(`/api/admin/no-shows/${encodeURIComponent(appointmentId)}/recover`, {});
      ws.setWaPatientId(patientId);
    });

  const reportsByPatient = useMemo(() => {
    const m = new Map<string, LabReportRow[]>();
    for (const r of opd?.unclaimed_reports ?? []) m.set(r.patient_id, [...(m.get(r.patient_id) ?? []), r]);
    return [...m.entries()];
  }, [opd]);

  if (!opd) {
    return (
      <div className="p-5">
        <EmptyNote>{ws.opdError ? `Backend unavailable: ${ws.opdError}` : "Loading outpatient operations..."}</EmptyNote>
      </div>
    );
  }

  const hms = opd.faults.hms_timeout;
  const kpis = ws.kpis;
  const noShows = opd.no_shows ?? [];
  return (
    <div className="space-y-5 p-5">
      {error && <p className="rounded-xl border border-red-200 bg-red-50 px-4 py-2.5 text-sm text-red-700">{error}</p>}

      {/* Admin KPI Strip */}
      <section aria-label="Operational KPIs" className="grid grid-cols-2 gap-3 xl:grid-cols-4">
        <div className="rounded-2xl border border-[#DDE6E1] bg-white px-4 py-3.5">
          <p className="text-xs font-semibold uppercase tracking-wide text-[#4B615A]">AI Containment</p>
          <p className="mt-1 text-2xl font-bold text-[#0D1F1B] tabular-nums">
            {kpis ? `${kpis.ai_containment_pct}%` : "—"}
          </p>
          <p className="mt-0.5 text-xs text-[#4B615A] tabular-nums">
            {kpis ? `${kpis.contained_calls}/${kpis.total_calls} sessions` : "Loading..."}
          </p>
        </div>

        <div className="rounded-2xl border border-[#DDE6E1] bg-white px-4 py-3.5">
          <p className="text-xs font-semibold uppercase tracking-wide text-[#4B615A]">Escalations</p>
          <p className="mt-1 text-2xl font-bold text-[#0D1F1B] tabular-nums">
            {kpis ? `${kpis.escalations_active} / ${kpis.escalations_total}` : "—"}
          </p>
          <p className="mt-0.5 text-xs text-[#4B615A] tabular-nums">
            {kpis
              ? `CRITICAL ${kpis.escalations_by_urgency.CRITICAL} · HIGH ${kpis.escalations_by_urgency.HIGH}`
              : "Active / Total"}
          </p>
        </div>

        <div className="rounded-2xl border border-[#DDE6E1] bg-white px-4 py-3.5">
          <p className="text-xs font-semibold uppercase tracking-wide text-[#4B615A]">Slots Recovered</p>
          <p className="mt-1 text-2xl font-bold text-[#0D1F1B] tabular-nums">
            {kpis ? kpis.slots_recovered : "—"}
          </p>
          <p className="mt-0.5 text-xs text-[#4B615A] tabular-nums">
            {kpis
              ? `Waitlist ${kpis.waitlist_recovered} · No-shows ${kpis.no_shows_recovered}`
              : "Waitlist & no-show"}
          </p>
        </div>

        <div className="rounded-2xl border border-emerald-200 bg-emerald-50/70 px-4 py-3.5">
          <p className="text-xs font-semibold uppercase tracking-wide text-emerald-900">Revenue Protected</p>
          <p className="mt-1 text-2xl font-bold text-emerald-950 tabular-nums">
            {kpis ? `₹${kpis.revenue_protected_inr.toLocaleString("en-IN")}` : "—"}
          </p>
          <p className="mt-0.5 text-xs text-emerald-800 tabular-nums">
            {kpis ? `${kpis.no_shows_pending} no-show pending` : "OPD consult recovery"}
          </p>
        </div>
      </section>

      <section className={cx("rounded-2xl border p-4", hms ? "border-red-300 bg-red-50" : "border-[#DDE6E1] bg-white")}>
        <div className="flex items-center justify-between gap-4">
          <div>
            <h3 className="text-base font-semibold text-[#0D1F1B]">Simulate HMS timeout</h3>
            <p className="mt-0.5 text-sm text-[#4B615A]">
              When enabled, schedule lookups return unavailable so the receptionist offers a human handoff instead of guessing slots.
            </p>
          </div>
          <Toggle checked={hms} onChange={setTimeoutFault} disabled={busy === "hms"} label="Simulate HMS timeout" tone="red" />
        </div>
        {hms && (
          <p className="mt-2.5 text-sm font-semibold text-red-700">
            Timeout simulation active. Schedule requests will fall back to human verification.
          </p>
        )}
      </section>

      <section className="overflow-hidden rounded-2xl border border-[#DDE6E1] bg-white">
        <h3 className="border-b border-[#DDE6E1] px-5 py-3.5 text-base font-semibold text-[#0D1F1B]">
          Doctor schedule and {OT_DELAY_MINS}-minute OT delay
        </h3>
        <ul className="divide-y divide-[#EEF3F0]">
          {opd.doctors.map((d) => {
            const delayed = d.delay_mins > 0;
            return (
              <li key={d.id} className={cx("flex items-center gap-4 px-5 py-3.5", delayed && "bg-amber-50")}>
                <div className="min-w-0 flex-1">
                  <p className="truncate text-sm font-semibold text-[#0D1F1B]">{d.name}</p>
                  <p className="truncate text-sm text-[#4B615A]">
                    {d.department}, {d.room_no}
                  </p>
                </div>
                <Pill tone={delayed ? "amber" : "green"}>{delayed ? `+${d.delay_mins} min delay` : "On time"}</Pill>
                <Toggle
                  checked={delayed}
                  onChange={(on) => setDelay(d.id, d.name, on)}
                  disabled={busy === `delay:${d.id}`}
                  label={`${OT_DELAY_MINS}-minute delay for ${d.name}`}
                  tone="amber"
                />
              </li>
            );
          })}
        </ul>
        {affected && (
          <div className="border-t border-amber-200 bg-amber-50 px-5 py-3.5 text-sm">
            <p className="font-semibold text-amber-950">
              {affected.rows.length
                ? `WhatsApp delay alert and alternate doctor option sent to ${affected.rows.length} patient(s) of ${affected.doctor}:`
                : `No booked patients affected for ${affected.doctor}.`}
            </p>
            {affected.rows.length > 0 && (
              <ul className="mt-1.5 space-y-1 text-amber-900 tabular-nums">
                {affected.rows.map((a) => (
                  <li key={a.patient_id}>
                    {a.patient_name}: {fmtTime(a.slot_time)} updated to {fmtTime(a.expected_start)}
                  </li>
                ))}
              </ul>
            )}
          </div>
        )}
      </section>

      <section className="overflow-hidden rounded-2xl border border-[#DDE6E1] bg-white">
        <h3 className="border-b border-[#DDE6E1] px-5 py-3.5 text-base font-semibold text-[#0D1F1B]">
          Waitlist backfill queue
        </h3>
        <div className="space-y-3 p-5">
          {ws.feed.backfills.map((b, i) => {
            const name = opd.patients.find((p) => p.id === b.patient_id)?.name ?? "Patient";
            return (
              <div
                key={b.key}
                className={cx(
                  "rounded-xl border border-emerald-300 bg-emerald-50 p-3.5 text-sm",
                  i === 0 && "backfill-flash",
                )}
              >
                <p className="font-semibold text-emerald-950">
                  Backfill triggered: {name} offered the newly freed slot
                </p>
                <p className="mt-1 whitespace-pre-line text-emerald-900">{b.body}</p>
                <p className="mt-1 text-sm text-emerald-800 tabular-nums">{fmtTime(b.ts)}</p>
              </div>
            );
          })}
          {opd.waitlist.length === 0 ? (
            <EmptyNote>Waitlist is empty.</EmptyNote>
          ) : (
            <div className="overflow-x-auto">
              <table className="w-full text-left text-sm">
                <thead className="border-b border-[#DDE6E1] text-sm font-semibold text-[#4B615A]">
                  <tr>
                    <th className="py-2 pr-3">Priority</th>
                    <th className="py-2 pr-3">Patient</th>
                    <th className="py-2 pr-3">Requested window</th>
                    <th className="py-2">Status</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-[#EEF3F0]">
                  {opd.waitlist.map((w) => (
                    <tr key={w.id}>
                      <td className="py-3 pr-3 text-[#4B615A] tabular-nums">{w.priority}</td>
                      <td className="py-3 pr-3 font-semibold text-[#0D1F1B]">{w.patient_name}</td>
                      <td className="py-3 pr-3 text-[#4B615A]">
                        {w.department}, {w.preferred_window}
                      </td>
                      <td className="py-3">
                        <Pill tone={w.status === "OFFERED" ? "green" : w.status === "BOOKED" ? "teal" : "slate"}>
                          {w.status}
                          {w.offered_slot_time ? ` · ${fmtTime(w.offered_slot_time)}` : ""}
                        </Pill>
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </div>
      </section>

      <section className="overflow-hidden rounded-2xl border border-[#DDE6E1] bg-white">
        <h3 className="border-b border-[#DDE6E1] px-5 py-3.5 text-base font-semibold text-[#0D1F1B]">
          Unclaimed lab reports
        </h3>
        <ul className="divide-y divide-[#EEF3F0]">
          {reportsByPatient.length === 0 && (
            <li className="p-5">
              <EmptyNote>No unclaimed ready lab reports.</EmptyNote>
            </li>
          )}
          {reportsByPatient.map(([pid, rows]) => {
            const sent = rows.map((r) => r.follow_up_sent_at).filter(Boolean).sort().pop();
            const session = opd.sessions.find((s) => s.patient_id === pid);
            return (
              <li key={pid} className="flex flex-wrap items-center gap-4 px-5 py-3.5">
                <div className="min-w-0 flex-1">
                  <div className="flex items-center gap-2">
                    <span className="text-sm font-semibold text-[#0D1F1B]">{rows[0].patient_name}</span>
                    {session && <StateBadge state={session.journey_state} />}
                  </div>
                  <p className="mt-0.5 text-sm text-[#4B615A]">
                    {rows.map((r) => r.test_name).join(", ")} · Ready since {rows[0].ready_at?.slice(0, 10)}
                  </p>
                  {sent && (
                    <p className="mt-1 text-sm font-medium text-emerald-700 tabular-nums">
                      Follow-up reminder sent on WhatsApp at {fmtTime(sent)}
                    </p>
                  )}
                </div>
                <button
                  type="button"
                  onClick={() => followUp(pid)}
                  disabled={busy === `fu:${pid}`}
                  className="h-10 shrink-0 cursor-pointer rounded-xl bg-[#0F766E] px-4 text-sm font-semibold text-white transition-colors duration-200 hover:bg-[#115E59] disabled:cursor-not-allowed disabled:opacity-50"
                >
                  {sent ? "Resend Follow-Up" : "Trigger AI Follow-Up"}
                </button>
              </li>
            );
          })}
        </ul>
      </section>

      <section className="overflow-hidden rounded-2xl border border-[#DDE6E1] bg-white">
        <div className="flex items-center justify-between border-b border-[#DDE6E1] px-5 py-3.5">
          <h3 className="text-base font-semibold text-[#0D1F1B]">No-show recovery</h3>
          <Pill tone={noShows.some((n) => !n.recovery_sent_at) ? "amber" : "green"}>
            {noShows.filter((n) => !n.recovery_sent_at).length} pending
          </Pill>
        </div>
        <ul className="divide-y divide-[#EEF3F0]">
          {noShows.length === 0 && (
            <li className="p-5">
              <EmptyNote>No missed appointments requiring outreach.</EmptyNote>
            </li>
          )}
          {noShows.map((ns) => {
            const sent = !!ns.recovery_sent_at;
            return (
              <li key={ns.id} className="flex flex-wrap items-center gap-4 px-5 py-3.5">
                <div className="min-w-0 flex-1">
                  <div className="flex flex-wrap items-center gap-2">
                    <span className="text-sm font-semibold text-[#0D1F1B]">{ns.patient_name}</span>
                    <Pill tone={sent ? "green" : "amber"}>{sent ? "Recovery sent" : "Pending outreach"}</Pill>
                    <Pill tone="slate">₹{ns.estimated_fee_inr}</Pill>
                  </div>
                  <p className="mt-0.5 text-sm text-[#4B615A] tabular-nums">
                    {ns.doctor_name} ({ns.department}) · Missed {ns.slot_time.slice(0, 10)} {fmtTime(ns.slot_time)} · {ns.opd_token}
                  </p>
                  {ns.recovery_sent_at && (
                    <p className="mt-1 text-sm font-medium text-emerald-700 tabular-nums">
                      WhatsApp recovery sent at {fmtTime(ns.recovery_sent_at)}
                    </p>
                  )}
                </div>
                <button
                  type="button"
                  onClick={() => recoverNoShow(ns.id, ns.patient_id)}
                  disabled={busy === `ns:${ns.id}`}
                  className="h-10 shrink-0 cursor-pointer rounded-xl bg-[#0B2922] px-4 text-sm font-semibold text-white transition-colors duration-200 hover:bg-[#143F35] disabled:cursor-not-allowed disabled:opacity-50"
                >
                  {sent ? "Resend Recovery Outreach" : "Send Recovery Outreach"}
                </button>
              </li>
            );
          })}
        </ul>
      </section>
    </div>
  );
}
