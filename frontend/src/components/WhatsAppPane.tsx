"use client";

import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { ApiError, errorText, getJSON, postJSON } from "@/lib/api";
import type { WaAction, WaButton, WaMessage, WaThread } from "@/lib/types";
import { fmtTime, useWorkspace } from "@/lib/workspace";
import { EmptyNote, StateBadge, cx } from "./ui";

// Message buttons the backend can act on (POST /api/whatsapp/action). Others are staff/voice-handled.
const BUTTON_ACTIONS: Record<string, WaAction> = {
  confirm: "CONFIRM_VISIT",
  reschedule: "REQUEST_RESCHEDULE",
  accept_offer: "ACCEPT_WAITLIST_OFFER",
};

export function WhatsAppPane() {
  const ws = useWorkspace();
  const patientId = ws.waPatientId;
  const [thread, setThread] = useState<WaThread | null>(null);
  const [loading, setLoading] = useState(false);
  const [busy, setBusy] = useState<string | null>(null);
  const [toast, setToast] = useState<{ ok: boolean; text: string } | null>(null);
  const [reply, setReply] = useState("");
  const fileRef = useRef<HTMLInputElement | null>(null);
  const scrollRef = useRef<HTMLDivElement | null>(null);

  const version = patientId ? ws.feed.waVersion[patientId] ?? 0 : 0;
  const session = useMemo(
    () => (patientId ? ws.opd?.sessions.find((s) => s.patient_id === patientId) ?? null : null),
    [ws.opd, patientId],
  );

  const load = useCallback(() => {
    if (!patientId) {
      setThread(null);
      return;
    }
    setLoading(true);
    getJSON<WaThread>("/api/whatsapp/messages", { patient_id: patientId, limit: 60 })
      .then((t) => setThread(t.patient.id === patientId ? t : null))
      .catch((e) => {
        setThread(null);
        if (!(e instanceof ApiError && e.status === 404)) flash(false, errorText(e));
      })
      .finally(() => setLoading(false));
  }, [patientId]);

  useEffect(load, [load, version, ws.feed.resetEpoch]);
  useEffect(() => {
    scrollRef.current?.scrollTo({ top: scrollRef.current.scrollHeight, behavior: "smooth" });
  }, [thread?.messages.length]);

  const flash = (ok: boolean, text: string) => {
    setToast({ ok, text });
    setTimeout(() => setToast(null), 4500);
  };

  const act = async (action: WaAction, key: string, extra: { appointment_id?: string; payload?: Record<string, unknown> } = {}) => {
    if (!patientId) return;
    setBusy(key);
    try {
      const r = await postJSON<{ journey_state: string; previous_state: string }>("/api/whatsapp/action", {
        action, patient_id: patientId, ...extra,
      });
      flash(true, r.previous_state !== r.journey_state ? `Journey ${r.previous_state} → ${r.journey_state}` : `${action.replaceAll("_", " ").toLowerCase()} ✓`);
      load();
    } catch (e) {
      flash(false, errorText(e));
    } finally {
      setBusy(null);
    }
  };

  const sendReply = async () => {
    const text = reply.trim();
    if (!text || !session) return;
    setBusy("reply");
    try {
      await postJSON("/api/chat/turn", { session_id: session.session_id, text, channel: "WHATSAPP" });
      setReply("");
      load();
    } catch (e) {
      flash(false, errorText(e));
    } finally {
      setBusy(null);
    }
  };

  const patients = ws.opd?.patients ?? [];

  return (
    <section className="flex min-h-0 flex-col items-center overflow-hidden rounded-2xl border border-slate-200 bg-slate-100 p-3 shadow-sm">
      <div className="mb-2 flex w-full max-w-[380px] items-center justify-between gap-2">
        <h2 className="text-sm font-semibold text-slate-900">WhatsApp Companion</h2>
        <select
          aria-label="Patient phone"
          value={patientId ?? ""}
          onChange={(e) => ws.setWaPatientId(e.target.value || null)}
          className="max-w-[60%] rounded-md border border-slate-300 bg-white px-1.5 py-1 text-xs"
        >
          <option value="">— choose patient —</option>
          {patients.map((p) => (
            <option key={p.id} value={p.id}>
              {p.name} · {p.phone_masked}
            </option>
          ))}
        </select>
      </div>

      {/* phone frame */}
      <div className="flex min-h-[520px] w-full max-w-[380px] flex-1 flex-col overflow-hidden rounded-[2rem] border-[6px] border-slate-800 bg-[#efeae2] shadow-xl">
        <div className="flex items-center gap-2 bg-[#075e54] px-3 py-2.5 text-white">
          <div className="grid h-8 w-8 place-items-center rounded-full bg-white/20 text-xs font-bold">AD</div>
          <div className="min-w-0 flex-1 leading-tight">
            <p className="truncate text-sm font-semibold">ArogyaDesk Hospital ✓</p>
            <p className="truncate text-[11px] text-white/80">
              {thread ? `to ${thread.patient.name} · ${thread.patient.phone_masked}` : "Business account"}
            </p>
          </div>
          {session && <StateBadge state={session.journey_state} size="xs" />}
        </div>

        <div ref={scrollRef} className="flex-1 space-y-2 overflow-y-auto px-3 py-3" aria-live="polite">
          {!patientId ? (
            <EmptyNote>No patient linked yet. The thread appears as soon as the caller is identified or registered.</EmptyNote>
          ) : loading && !thread ? (
            <p className="text-center text-xs text-slate-500">Loading…</p>
          ) : thread && thread.messages.length === 0 ? (
            <EmptyNote>No messages for {thread.patient.name} yet.</EmptyNote>
          ) : (
            thread?.messages.map((m) => <Bubble key={m.id} m={m} busy={busy} onButton={(b) => {
              const action = BUTTON_ACTIONS[b.id];
              if (!action) return;
              const p = b.payload ?? {};
              act(action, `${m.id}:${b.id}`, {
                appointment_id: typeof p.appointment_id === "string" ? p.appointment_id : undefined,
                payload: action === "ACCEPT_WAITLIST_OFFER" ? { waitlist_id: p.waitlist_id } : undefined,
              });
            }} />)
          )}
        </div>

        {toast && (
          <p role="status" className={cx("mx-3 mb-1 rounded-md px-2 py-1 text-center text-[11px]", toast.ok ? "bg-emerald-100 text-emerald-800" : "bg-red-100 text-red-700")}>
            {toast.text}
          </p>
        )}

        {/* 1-tap actions */}
        <div className="grid grid-cols-3 gap-1 border-t border-black/5 bg-[#f0f2f5] px-2 pt-2">
          <QuickAction label="Confirm Visit" disabled={!patientId || !!busy} onClick={() => act("CONFIRM_VISIT", "q:confirm")} />
          <QuickAction label="Request Evening Slot" disabled={!patientId || !!busy} onClick={() => act("REQUEST_RESCHEDULE", "q:resched")} />
          <QuickAction label="Mark Report Uploaded" disabled={!patientId || !!busy} onClick={() => fileRef.current?.click()} />
          <input
            ref={fileRef}
            type="file"
            accept=".pdf,image/*"
            className="hidden"
            onChange={(e) => {
              const f = e.target.files?.[0];
              e.target.value = "";
              // Only the file name is sent: the demo never uploads document contents.
              if (f) act("UPLOAD_REPORT", "q:upload", { payload: { file_name: f.name } });
            }}
          />
        </div>
        <form
          className="flex gap-1.5 bg-[#f0f2f5] p-2"
          onSubmit={(e) => {
            e.preventDefault();
            sendReply();
          }}
        >
          <input
            value={reply}
            onChange={(e) => setReply(e.target.value)}
            disabled={!session}
            maxLength={1000}
            placeholder={session ? "Reply as patient (e.g. 4 baje kar do)" : "Link a patient to reply"}
            className="min-w-0 flex-1 rounded-full bg-white px-3 py-1.5 text-sm focus:outline-none disabled:opacity-60"
          />
          <button type="submit" disabled={!reply.trim() || !session || busy === "reply"} className="grid h-8 w-8 place-items-center rounded-full bg-[#00a884] text-white disabled:opacity-40" aria-label="Send">
            ➤
          </button>
        </form>
      </div>
    </section>
  );
}

function QuickAction({ label, onClick, disabled }: { label: string; onClick(): void; disabled: boolean }) {
  return (
    <button
      type="button"
      onClick={onClick}
      disabled={disabled}
      className="rounded-lg bg-white px-1 py-1.5 text-[11px] leading-tight font-medium text-[#008069] shadow-sm hover:bg-emerald-50 disabled:opacity-40"
    >
      {label}
    </button>
  );
}

// Only messages that issue a token ("OPD Token: OPD-C12") get the token card, not ones that mention one.
const TOKEN_RE = /OPD Token:\s*(OPD-[A-Z]\d+)/;

function Bubble({ m, busy, onButton }: { m: WaMessage; busy: string | null; onButton(b: WaButton): void }) {
  const mine = m.sender === "PATIENT";
  const token = !mine ? TOKEN_RE.exec(m.body)?.[1] : undefined;
  const lines = m.body.split("\n");
  return (
    <div className={cx("flex", mine ? "justify-end" : "justify-start")}>
      <div className={cx("max-w-[88%] rounded-lg px-2.5 py-1.5 text-[13px] shadow-sm", mine ? "rounded-tr-none bg-[#d9fdd3]" : "rounded-tl-none bg-white")}>
        {token && (
          <div className="mb-1.5 flex items-center justify-between rounded-md bg-teal-600 px-2 py-1.5 text-white">
            <span className="text-[10px] tracking-wide uppercase opacity-80">OPD Token</span>
            <span className="font-mono text-base font-bold">{token}</span>
          </div>
        )}
        <div className="space-y-0.5 text-slate-800">
          {lines.map((l, i) => (
            <p key={i} className={cx(i === 0 && !mine && "font-medium", /^(Prep|Bring|Please bring|•|-)/i.test(l) && "text-slate-700")}>
              {l || " "}
            </p>
          ))}
        </div>
        <p className="mt-0.5 text-right text-[10px] text-slate-400">{fmtTime(m.created_at)}{mine ? " ✓✓" : ""}</p>
        {!!m.action_buttons.length && (
          <div className="mt-1 grid gap-1 border-t border-slate-100 pt-1">
            {m.action_buttons.map((b) => {
              const actionable = b.id in BUTTON_ACTIONS;
              return (
                <button
                  key={b.id}
                  type="button"
                  disabled={!actionable || !!busy}
                  title={actionable ? undefined : "Handled by the front desk / voice agent in this demo"}
                  onClick={() => onButton(b)}
                  className={cx("rounded py-1 text-xs font-medium", actionable ? "text-[#008069] hover:bg-emerald-50" : "cursor-not-allowed text-slate-400")}
                >
                  {busy === `${m.id}:${b.id}` ? "…" : b.label}
                </button>
              );
            })}
          </div>
        )}
      </div>
    </div>
  );
}
