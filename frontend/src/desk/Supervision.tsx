import { useEffect, useRef, useState } from "react";
import {
  Activity,
  ArrowRight,
  Headset,
  MessageCircle,
  Radio,
  RefreshCw,
  ScrollText,
  ShieldAlert,
} from "lucide-react";
import { errorText, postJSON } from "@/lib/api";
import type {
  AuditResponse,
  Escalation,
  LatencyMetric,
  SessionResponse,
  SessionRow,
  SupEvent,
} from "@/lib/types";
import type { Navigate } from "./Desk";
import type { Hospital } from "./useHospital";
import { Details, Empty, ErrorLine, Tag, human, ms, stamp, time, useResource } from "./common";

type Props = { h: Hospital; selected: string; select: (id: string) => void };
function name(s?: SessionRow) {
  return s?.patient_name || s?.phone_masked || "Unregistered caller";
}
export function Supervision({ h, selected, select, go }: Props & { go: Navigate }) {
  const sessions = h.opd?.sessions ?? [];
  const alerts = h.opd?.escalations.filter((e) => e.status !== "RESOLVED") ?? [];
  const [filter, setFilter] = useState("");
  const list = sessions.filter((s) => name(s).toLowerCase().includes(filter.trim().toLowerCase()));
  const id = selected || alerts[0]?.session_id || sessions[0]?.session_id;
  const chosen = sessions.find((s) => s.session_id === id);
  return (
    <div className="split panel">
      <div className="directory">
        <h2>
          <Radio />
          Conversations
        </h2>
        <input
          className="field"
          type="search"
          aria-label="Find caller"
          placeholder="Find a caller…"
          value={filter}
          onChange={(e) => setFilter(e.target.value)}
        />
        {alerts.map((e) => (
          <button className="entry alert-entry" key={e.id} onClick={() => select(e.session_id)}>
            <ShieldAlert size={20} />
            <span>
              <b>{human(e.urgency)} handoff</b>
              <small>
                {human(e.status)} · {time(e.created_at)}
              </small>
            </span>
          </button>
        ))}
        {list.map((s) => (
          <button
            className="entry"
            key={s.session_id}
            aria-pressed={id === s.session_id}
            onClick={() => select(s.session_id)}
          >
            <span>
              <b>{name(s)}</b>
              <small>
                {human(s.last_channel)} · {human(s.journey_state)}
              </small>
            </span>
            <small>{time(s.updated_at)}</small>
          </button>
        ))}
        {filter && !list.length && <Empty>No matching callers</Empty>}
      </div>
      {id ? (
        <Review key={id} id={id} row={chosen} h={h} go={go} />
      ) : (
        <Empty icon={Headset}>
          Conversations appear after the first message.
          <button className="link" onClick={() => go("voice")}>
            Open voice desk <ArrowRight size={16} />
          </button>
        </Empty>
      )}
    </div>
  );
}

function Review({ id, row, h, go }: { id: string; row?: SessionRow; h: Hospital; go: Navigate }) {
  const { data, error, reload } = useResource<SessionResponse>(
    "/api/sessions/" + encodeURIComponent(id) + "?turns=100",
    h.revision,
  );
  const events = h.events.filter((e) => e.session_id === id);
  const latest = (type: string) => events.findLast((e) => e.type === type)?.data;
  const latency = latest("LATENCY_METRIC") as LatencyMetric | undefined;
  const speaking = latest("TRANSCRIPT_TURN");
  const tools = events.filter((e) => e.type === "TOOL_CALL");
  const transitions = events.filter((e) => e.type === "STATE_TRANSITION");
  const handoffs = h.opd?.escalations.filter((e) => e.session_id === id) ?? [];
  const [tab, setTab] = useState("Transcript");
  const scroll = useRef<HTMLDivElement>(null);
  useEffect(() => {
    const el = scroll.current;
    if (el && tab === "Transcript") el.scrollTop = el.scrollHeight;
  }, [data?.turns.length, tab, speaking]);
  const person = data?.session.patient_id ?? row?.patient_id;
  return (
    <section className="review">
      <div className="panel-head">
        <div>
          <h2>{name(row)}</h2>
          <small>
            {row?.patient_name && row.phone_masked && row.phone_masked + " · "}
            {human(data?.session.language_mode)} · {human(row?.intent_class || "Intake")}
          </small>
        </div>
        <div className="actions">
          <Tag value={data?.session.journey_state ?? row?.journey_state} />
          {person && (
            <button className="button" onClick={() => go("messages", person)}>
              <MessageCircle />
              WhatsApp
            </button>
          )}
        </div>
      </div>
      {handoffs.map((e) => (
        <Handoff key={e.id} item={e} refresh={h.refresh} />
      ))}
      {latest("WAITLIST_BACKFILL") && (
        <button className="notice good" onClick={() => go("opd")}>
          A freed slot was offered to the waitlist. <b>Open OPD →</b>
        </button>
      )}
      <div className="tabs">
        {["Transcript", "Activity", "Timing"].map((t) => (
          <button key={t} aria-pressed={tab === t} onClick={() => setTab(t)}>
            {t}
          </button>
        ))}
      </div>
      <ErrorLine error={error} retry={reload} />
      {tab === "Transcript" && (
        <div ref={scroll} className="transcript review-log">
          {data?.turns.map((line, i) => (
            <div className={"bubble " + (line.role === "USER" ? "patient" : "desk")} key={i}>
              <small>
                {line.role === "USER" ? "Caller" : "Receptionist"} · {human(line.channel)} ·{" "}
                {time(line.created_at)}
              </small>
              <p>{line.text}</p>
            </div>
          ))}
          {speaking?.status === "SPEAKING" && (
            <div className="bubble desk">
              <small>Receptionist · Speaking</small>
              <p>{String(speaking.text)}</p>
            </div>
          )}
          {data?.turns.length === 0 && !speaking && <Empty>This session has no recorded turns yet.</Empty>}
        </div>
      )}
      {tab === "Activity" && (
        <div className="section">
          <h3>Patient journey</h3>
          <div className="actions path">
            {transitions.length ? (
              <>
                <Tag value={String(transitions[0].data.from)} />
                {transitions.map((e) => (
                  <span className="actions" key={e.seq}>
                    <ArrowRight size={14} />
                    <Tag value={String(e.data.to)} />
                  </span>
                ))}
              </>
            ) : (
              <Tag value={row?.journey_state} />
            )}
          </div>
          {data && <Details label="Session details" data={data.session} />}
          <h3>Live events · {tools.length} tool calls</h3>
          {events.length === 0 && (
            <p>No events in the current feed. Check the audit log for older records.</p>
          )}
          {events
            .slice()
            .reverse()
            .map((e) => (
              <EventRow key={e.seq} event={e} />
            ))}
        </div>
      )}
      {tab === "Timing" &&
        (latency ? (
          <div className="section">
            <h3>Latest response · {human(latency.channel)}</h3>
            {(
              [
                ["Speech recognition", latency.stt_ms],
                ["Safety rules", latency.gate1_ms],
                ["Intent screening", latency.gate2_ms],
                ["Language model and tools", latency.llm_tool_ms],
                ["First audio byte", latency.tts_first_byte_ms],
                ["Total", latency.total_e2e_ms ?? latency.total_ms],
              ] as const
            ).map(([key, v]) => (
              <div className="data-row" key={key}>
                {key}
                <b>{ms(v)}</b>
              </div>
            ))}
            <small>Voice response target · 95% of turns within 1,500 ms</small>
            <Details label="Timing data" data={latency} />
          </div>
        ) : (
          <Empty icon={Activity}>Timing appears after a live response.</Empty>
        ))}
      <div className="bottom-row">
        <span>Masked session history</span>
        <button className="link" onClick={() => go("audit", id)}>
          View audit log <ArrowRight size={15} />
        </button>
      </div>
    </section>
  );
}

function EventRow({ event: e }: { event: SupEvent }) {
  const d = e.data;
  const label = d.tool || d.kind || (e.type === "TRANSCRIPT_TURN" ? d.role : "") || "";
  return (
    <Details
      label={
        <>
          <span>
            {human(e.type)} {label ? " · " + human(String(label)) : ""}
          </span>
          <small>{time(e.ts)}</small>
        </>
      }
      data={d}
    />
  );
}

function Handoff({ item: e, refresh }: { item: Escalation; refresh: () => void }) {
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [note, setNote] = useState("");
  const [resume, setResume] = useState(true);
  const open = e.status === "OPEN";
  async function act() {
    setBusy(true);
    setError("");
    try {
      await postJSON(
        "/api/admin/escalations/" + encodeURIComponent(e.id) + (open ? "/takeover" : "/resolve"),
        open ? {} : { return_to_ai: resume, note: note.trim() || undefined },
      );
    } catch (err) {
      setError(errorText(err));
      setBusy(false);
    } finally {
      refresh();
    }
  }
  useEffect(() => setBusy(false), [e.status]);
  if (e.status === "RESOLVED")
    return <div className="notice good">Handoff resolved{e.resolved_at && " · " + time(e.resolved_at)}</div>;
  return (
    <section className="handoff">
      <div className="row">
        <h3>
          <ShieldAlert />
          {human(e.urgency)} · {open ? "Staff requested" : "Staff in control"}
        </h3>
        <button className="button danger" disabled={busy} onClick={act}>
          {busy ? "Updating…" : open ? "Take over call" : "Resolve handoff"}
        </button>
      </div>
      <p>{e.summary}</p>
      <Details label={human(e.reason)} data={e.entities} />
      {!open && (
        <div className="actions">
          <input
            className="field"
            placeholder="Resolution note (optional)"
            aria-label="Resolution note"
            maxLength={300}
            value={note}
            onChange={(v) => setNote(v.target.value)}
          />
          <label>
            <input type="checkbox" checked={resume} onChange={(v) => setResume(v.target.checked)} /> Return to
            AI
          </label>
        </div>
      )}
      <ErrorLine error={error} />
    </section>
  );
}

export function Audit({ h, selected, select }: Props) {
  const [query, setQuery] = useState("");
  const resource = useResource<AuditResponse>(
    "/api/admin/audit?limit=200" + (selected ? "&session_id=" + encodeURIComponent(selected) : ""),
    h.revision,
  );
  const entries = resource.data?.entries.filter((e) =>
    [e.actor, e.event_type, e.summary]
      .join(" ")
      .toLowerCase()
      .replaceAll("_", " ")
      .includes(query.trim().toLowerCase()),
  );
  const sessions = h.opd?.sessions ?? [];
  return (
    <section className="panel section">
      <div className="row">
        <h2>
          <ScrollText />
          Recent events
        </h2>
        <div className="actions">
          <input
            className="field"
            type="search"
            placeholder="Filter events…"
            aria-label="Filter events"
            value={query}
            onChange={(v) => setQuery(v.target.value)}
          />
          <select aria-label="Filter by session" value={selected} onChange={(v) => select(v.target.value)}>
            <option value="">All sessions</option>
            {selected && !sessions.some((s) => s.session_id === selected) && (
              <option value={selected}>Selected session</option>
            )}
            {sessions.map((s) => (
              <option value={s.session_id} key={s.session_id}>
                {name(s)} · {time(s.updated_at)}
              </option>
            ))}
          </select>
          <button className="icon" onClick={resource.reload} aria-label="Refresh audit">
            <RefreshCw />
          </button>
        </div>
      </div>
      <ErrorLine error={resource.error} retry={resource.reload} />
      {entries?.length
        ? entries.map((e) => (
            <Details
              key={e.id}
              data={{ session: e.session_id, ...e.payload }}
              label={
                <span className="audit-line">
                  <small>{stamp(e.created_at)}</small>
                  <b>{human(e.event_type)}</b>
                  <span>{e.summary || human(e.actor)}</span>
                  <small>
                    {human(e.actor)} · {ms(e.latency_ms)}
                  </small>
                </span>
              }
            />
          ))
        : !resource.error && <Empty>{entries ? "No matching events." : "Loading events…"}</Empty>}
    </section>
  );
}
