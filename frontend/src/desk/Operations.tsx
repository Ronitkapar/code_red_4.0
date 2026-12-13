import { useState } from "react";
import {
  ArrowRight,
  BellRing,
  CalendarClock,
  Hospital as HospitalIcon,
  ListOrdered,
  RadioTower,
} from "lucide-react";
import type { AdminKpis, LabReportRow } from "@/lib/types";
import { errorText, postJSON } from "@/lib/api";
import type { Navigate } from "./Desk";
import type { Hospital } from "./useHospital";
import { Empty, ErrorLine, Tag, Toggle, human, stamp, time, useResource } from "./common";

interface Affected {
  patient_id: string;
  patient_name: string;
  expected_start: string;
  slot_time: string;
}

export function Operations({ h, go }: { h: Hospital; go: Navigate }) {
  const stats = useResource<AdminKpis>("/api/admin/kpis", h.revision);
  const k = stats.data;
  const data = h.opd;
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [sent, setSent] = useState("");
  const [affected, setAffected] = useState<Affected[]>([]);
  if (!data) return <Empty>Waiting for hospital data…</Empty>;
  async function update(path: string, body: unknown, patient = "") {
    if (busy) return;
    setError("");
    setSent("");
    setBusy(true);
    try {
      const result = await postJSON<{ affected_patients?: Affected[] }>("/api/admin/" + path, body);
      if (result.affected_patients) setAffected(result.affected_patients);
      setSent(patient);
    } catch (e) {
      setError(errorText(e));
    } finally {
      h.refresh();
      setBusy(false);
    }
  }
  const groups = new Map<string, LabReportRow[]>();
  for (const row of data.unclaimed_reports)
    groups.set(row.patient_id, [...(groups.get(row.patient_id) ?? []), row]);
  const show = (patient: string) => (
    <button className="link" onClick={() => go("messages", patient)}>
      WhatsApp <ArrowRight size={14} />
    </button>
  );
  return (
    <div className="stack">
      <ErrorLine error={stats.error} retry={stats.reload} />
      <div className="metrics panel">
        <div>
          <small>Handled by AI</small>
          <strong>{k ? k.ai_containment_pct + "%" : "—"}</strong>
          <small>{k && k.contained_calls + " of " + k.total_calls + " sessions"}</small>
        </div>
        <div>
          <small>Active handoffs</small>
          <strong>{k?.escalations_active ?? "—"}</strong>
          <button className="link" onClick={() => go("monitor")}>
            Live monitor →
          </button>
        </div>
        <div>
          <small>Slots recovered</small>
          <strong>{k?.slots_recovered ?? "—"}</strong>
          <small>{k && k.waitlist_recovered + " from waitlist"}</small>
        </div>
        <div>
          <small>Protected revenue</small>
          <strong>{k ? "₹" + k.revenue_protected_inr.toLocaleString("en-IN") : "—"}</strong>
          <small>Demo estimate</small>
        </div>
      </div>
      <section className="panel row section">
        <div>
          <h3>
            <RadioTower />
            Simulate a hospital system timeout
          </h3>
          <p>Test how the receptionist handles unavailable booking tools.</p>
        </div>
        <Toggle
          label="Simulate hospital system timeout"
          value={data.faults.hms_timeout}
          disabled={busy}
          onChange={(v) => update("faults", { hms_timeout: v })}
        />
      </section>
      <ErrorLine error={error} />
      {sent && (
        <div className="notice good" role="status">
          Follow-up sent to the simulated chat. {show(sent)}
        </div>
      )}
      {affected.length > 0 && (
        <div className="notice warn">
          Delay notices sent
          {affected.map((a) => (
            <span className="actions" key={a.patient_id}>
              {a.patient_name} · {time(a.slot_time)} → {time(a.expected_start)} {show(a.patient_id)}
            </span>
          ))}
        </div>
      )}
      <div className="opd-grid">
        <section className="panel section">
          <h2>
            <HospitalIcon />
            Doctor schedule
          </h2>
          <p>Simulate a 30-minute delay and notify affected patients.</p>
          {data.doctors.map((d) => (
            <div className="data-row" key={d.id} role="group" aria-label={d.name}>
              <span>
                <b>{d.name}</b>
                <small>
                  {d.department} · Room {d.room_no} ·{" "}
                  {d.delay_mins ? "+" + d.delay_mins + " min" : human(d.status)}
                </small>
              </span>
              <button
                className="button"
                disabled={busy}
                onClick={() =>
                  update("faults", {
                    doctor_delay: {
                      doctor_id: d.id,
                      delay_mins: d.delay_mins ? 0 : 30,
                      reason: "an OT delay",
                    },
                  })
                }
              >
                {d.delay_mins ? "Clear delay" : "Delay 30 min"}
              </button>
            </div>
          ))}
        </section>
        <div className="stack">
          <section className="panel section">
            <h2>
              <ListOrdered />
              Waitlist
            </h2>
            {data.waitlist.map((w) => (
              <div className="data-row" key={w.id}>
                <span>
                  <b>{w.patient_name}</b>
                  <small>
                    {w.department} ·{" "}
                    {w.offered_slot_time ? stamp(w.offered_slot_time) : human(w.preferred_window)}
                  </small>
                </span>
                <span className="actions">
                  <Tag value={w.status} />
                  {show(w.patient_id)}
                </span>
              </div>
            ))}
            {!data.waitlist.length && <p>The waitlist is empty.</p>}
          </section>
          <section className="panel section">
            <h2>
              <BellRing />
              Unclaimed reports
            </h2>
            {[...groups].map(([id, rows]) => (
              <div className="data-row" key={id}>
                <span>
                  <b>{rows[0].patient_name}</b>
                  <small>{rows.map((r) => r.test_name).join(", ")}</small>
                </span>
                {rows.every((r) => r.follow_up_sent_at) ? (
                  show(id)
                ) : (
                  <button
                    disabled={busy}
                    className="button"
                    onClick={() =>
                      update("followups/trigger", { type: "UNCLAIMED_LAB_REPORT", patient_id: id }, id)
                    }
                  >
                    Send follow-up
                  </button>
                )}
              </div>
            ))}
            {!groups.size && <p>No reports awaiting follow-up.</p>}
          </section>
          <section className="panel section">
            <h2>
              <CalendarClock />
              Missed visits
            </h2>
            {data.no_shows?.map((n) => (
              <div key={n.id} className="data-row">
                <span>
                  <b>{n.patient_name}</b>
                  <small>
                    {n.doctor_name} · {stamp(n.slot_time)} · {n.opd_token}
                  </small>
                </span>
                {n.recovery_sent_at ? (
                  show(n.patient_id)
                ) : (
                  <button
                    disabled={busy}
                    className="button"
                    onClick={() =>
                      update("no-shows/" + encodeURIComponent(n.id) + "/recover", {}, n.patient_id)
                    }
                  >
                    Offer rebooking
                  </button>
                )}
              </div>
            ))}
            {!data.no_shows?.length && <p>No missed appointments.</p>}
          </section>
        </div>
      </div>
    </div>
  );
}
