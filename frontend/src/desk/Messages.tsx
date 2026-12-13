import { useEffect, useRef, useState } from "react";
import { MessageCircle, Paperclip, SendHorizontal } from "lucide-react";
import { postJSON, errorText } from "@/lib/api";
import type { WaAction, WaButton, WaThread } from "@/lib/types";
import type { Hospital } from "./useHospital";
import { Empty, ErrorLine, Tag, time, useResource } from "./common";

const commands: Record<string, WaAction> = {
  confirm: "CONFIRM_VISIT",
  cancel: "CANCEL_APPOINTMENT",
  reschedule: "REQUEST_RESCHEDULE",
  accept_offer: "ACCEPT_WAITLIST_OFFER",
  decline_offer: "DECLINE_WAITLIST_OFFER",
  rebook: "BOOK_FOLLOWUP",
  book_followup: "BOOK_FOLLOWUP",
};

export function Messages({
  h,
  selected,
  select,
}: {
  h: Hospital;
  selected: string;
  select: (id: string) => void;
}) {
  const patients = h.opd?.patients ?? [];
  const [query, setQuery] = useState("");
  const visible = patients.filter((p) => p.name.toLowerCase().includes(query.toLowerCase().trim()));
  const id = selected || patients[0]?.id;
  return (
    <div className="panel split">
      <div className="directory">
        <h2>
          <MessageCircle />
          Patients
        </h2>
        <input
          type="search"
          className="field"
          placeholder="Find a patient…"
          aria-label="Find a patient"
          value={query}
          onChange={(e) => setQuery(e.target.value)}
        />
        {visible.map((p) => (
          <button key={p.id} className="entry" aria-pressed={p.id === id} onClick={() => select(p.id)}>
            <span className="avatar">
              {p.name
                .split(" ")
                .slice(0, 2)
                .map((word) => word[0])
                .join("")}
            </span>
            <span>
              <b>{p.name}</b>
              <small>{p.phone_masked}</small>
            </span>
          </button>
        ))}
        {visible.length === 0 && <Empty>No matching patients.</Empty>}
      </div>
      {id ? <Thread h={h} key={id} id={id} /> : <Empty>Select a registered patient to see messages.</Empty>}
    </div>
  );
}

function Thread({ h, id }: { h: Hospital; id: string }) {
  const thread = useResource<WaThread>(
    "/api/whatsapp/messages?limit=100&patient_id=" + encodeURIComponent(id),
    h.revision,
  );
  const session = h.opd?.sessions.find((s) => s.patient_id === id);
  const [draft, setDraft] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const file = useRef<HTMLInputElement>(null);
  const history = useRef<HTMLDivElement>(null);
  const messages = thread.data?.messages;
  const hasVisitActions = messages?.some((m) =>
    m.action_buttons?.some((b) => b.id === "confirm" || b.id === "reschedule"),
  );
  useEffect(() => {
    const node = history.current;
    if (node) node.scrollTop = node.scrollHeight;
  }, [messages?.at(-1)?.id]);
  async function send(action?: WaAction, payload: WaButton["payload"] = {}) {
    if (busy) return;
    if (
      action === "CANCEL_APPOINTMENT" &&
      !window.confirm("Cancel this demo appointment? The slot may go to the waitlist.")
    )
      return;
    setBusy(true);
    setError("");
    try {
      if (action) {
        await postJSON("/api/whatsapp/action", {
          action,
          patient_id: id,
          appointment_id: payload.appointment_id,
          payload,
        });
      } else if (session && draft.trim()) {
        await postJSON("/api/chat/turn", {
          channel: "WHATSAPP",
          session_id: session.session_id,
          text: draft.trim(),
        });
        setDraft("");
      }
      thread.reload();
      h.refresh();
    } catch (e) {
      setError(errorText(e));
    } finally {
      setBusy(false);
    }
  }
  return (
    <section className="review messages">
      <div className="panel-head">
        <div>
          <h2>{thread.data?.patient.name ?? "Patient thread"}</h2>
          <small>{thread.data?.patient.phone_masked} · Simulated chat</small>
        </div>
        {session && <Tag value={session.journey_state} />}
      </div>
      <ErrorLine error={thread.error} retry={thread.reload} />
      <div className="transcript" role="log" aria-label="WhatsApp chat" ref={history}>
        {messages?.map((m) => (
          <div key={m.id} className={"bubble " + (m.sender === "HOSPITAL" ? "desk" : "patient")}>
            <small>
              {m.sender === "HOSPITAL" ? "Hospital" : "Patient"} · {time(m.created_at)}
            </small>
            <p>{m.body}</p>
            {m.action_buttons?.length > 0 && (
              <div className="actions">
                {m.action_buttons.map(
                  (b) =>
                    commands[b.id] && (
                      <button
                        key={b.id}
                        className="button"
                        disabled={busy}
                        onClick={() => send(commands[b.id], b.payload ?? {})}
                      >
                        {b.label}
                      </button>
                    ),
                )}
              </div>
            )}
          </div>
        ))}
        {!messages?.length && !thread.error && (
          <Empty>
            {messages ? "Appointment updates and reminders will appear here." : "Loading messages…"}
          </Empty>
        )}
      </div>
      <ErrorLine error={error} />
      <form
        className="composer"
        onSubmit={(e) => {
          e.preventDefault();
          void send();
        }}
      >
        <div className="compose-inner">
          <input
            hidden
            ref={file}
            type="file"
            accept=".png,.jpg,.jpeg,.pdf"
            aria-label="Choose report"
            onChange={(e) => {
              const report = e.target.files?.[0];
              if (report) void send("UPLOAD_REPORT", { file_name: report.name });
              e.target.value = "";
            }}
          />
          <button
            type="button"
            title="Attach report (file name only)"
            aria-label="Attach report (file name only)"
            className="icon"
            onClick={() => file.current?.click()}
            disabled={busy}
          >
            <Paperclip />
          </button>
          <input
            aria-label="Patient reply"
            maxLength={1000}
            placeholder={session ? "Reply as the patient…" : "A patient session is needed to reply"}
            disabled={!session || busy}
            value={draft}
            onChange={(e) => setDraft(e.target.value)}
          />
          <button
            type="submit"
            className="icon send"
            disabled={!session || busy || !draft.trim()}
            aria-label="Send reply"
          >
            <SendHorizontal />
          </button>
        </div>
        <div className="actions quick">
          {!hasVisitActions && ["BOOKED", "PRE_VISIT"].includes(session?.journey_state ?? "") && (
            <>
              <button type="button" className="link" disabled={busy} onClick={() => send("CONFIRM_VISIT")}>
                Confirm visit
              </button>
              <button
                type="button"
                className="link"
                disabled={busy}
                onClick={() => send("REQUEST_RESCHEDULE")}
              >
                Reschedule
              </button>
            </>
          )}
          <small>Report attachments send only the file name.</small>
        </div>
      </form>
    </section>
  );
}
