"use client";

import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { ApiError, errorText, getJSON, postJSON } from "@/lib/api";
import type { WaAction, WaButton, WaMessage, WaThread } from "@/lib/types";
import { fmtTime, useWorkspace } from "@/lib/workspace";
import { EmptyNote, StateBadge, cx } from "./ui";

const BUTTON_ACTIONS: Record<string, WaAction> = {
  confirm: "CONFIRM_VISIT",
  reschedule: "REQUEST_RESCHEDULE",
  accept_offer: "ACCEPT_WAITLIST_OFFER",
  cancel: "CANCEL_APPOINTMENT",
  decline_offer: "DECLINE_WAITLIST_OFFER",
  book_followup: "BOOK_FOLLOWUP",
  rebook: "BOOK_FOLLOWUP",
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

  const version = patientId ? (ws.feed.waVersion[patientId] ?? 0) : 0;
  const session = useMemo(
    () => (patientId ? (ws.opd?.sessions.find((s) => s.patient_id === patientId) ?? null) : null),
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

  const act = async (
    action: WaAction,
    key: string,
    extra: { appointment_id?: string; payload?: Record<string, unknown> } = {},
  ) => {
    if (!patientId) return;
    setBusy(key);
    try {
      const r = await postJSON<{ journey_state: string; previous_state: string }>("/api/whatsapp/action", {
        action,
        patient_id: patientId,
        ...extra,
      });
      flash(
        true,
        r.previous_state !== r.journey_state
          ? `Patient status updated to ${r.journey_state.toLowerCase().replaceAll("_", " ")}`
          : `${action.replaceAll("_", " ").toLowerCase()} completed`,
      );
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
  const initials = thread
    ? thread.patient.name
        .split(/\s+/)
        .slice(0, 2)
        .map((w) => w[0])
        .join("")
        .toUpperCase()
    : "AD";

  return (
    <div className="flex h-full min-h-[520px] flex-col bg-white">
      {/* Desktop patient header */}
      <div className="flex flex-wrap items-center justify-between gap-4 border-b border-[#DDE6E1] px-6 py-3.5">
        <div className="flex min-w-0 items-center gap-3">
          <div className="grid h-10 w-10 shrink-0 place-items-center rounded-full bg-[#0B2922] text-sm font-semibold text-white">
            {initials}
          </div>
          <div className="min-w-0">
            <div className="flex items-center gap-2.5">
              <p className="truncate text-base font-semibold text-[#0D1F1B]">
                {thread ? thread.patient.name : "ArogyaDesk WhatsApp"}
              </p>
              {session && <StateBadge state={session.journey_state} />}
            </div>
            <p className="truncate text-sm text-[#4B615A] tabular-nums">
              {thread ? thread.patient.phone_masked : "Select or register a patient to view messages"}
            </p>
          </div>
        </div>

        <select
          aria-label="Select patient"
          value={patientId ?? ""}
          onChange={(e) => ws.setWaPatientId(e.target.value || null)}
          className="h-10 max-w-xs rounded-xl border border-[#CBD7D1] bg-white px-3 py-2 text-sm leading-normal text-[#0D1F1B] focus:border-[#0F766E] focus:outline-none"
        >
          <option value="">Choose patient</option>
          {patients.map((p) => (
            <option key={p.id} value={p.id}>
              {p.name} ({p.phone_masked})
            </option>
          ))}
        </select>
      </div>

      {/* Messages area */}
      <div
        ref={scrollRef}
        className="console-scroll flex-1 space-y-3 overflow-y-auto bg-[#F4F7F5] px-6 py-5"
        aria-live="polite"
      >
        {!patientId ? (
          <EmptyNote>
            No patient linked yet. The WhatsApp thread appears automatically as soon as a caller is identified or
            registered.
          </EmptyNote>
        ) : loading && !thread ? (
          <p className="py-6 text-center text-sm text-[#4B615A]">Loading messages...</p>
        ) : thread && thread.messages.length === 0 ? (
          <EmptyNote>No WhatsApp messages for {thread.patient.name} yet.</EmptyNote>
        ) : (
          thread?.messages.map((m) => (
            <Bubble
              key={m.id}
              m={m}
              busy={busy}
              onButton={(b) => {
                const action = BUTTON_ACTIONS[b.id];
                if (!action) return;
                const p = b.payload ?? {};
                const payload =
                  action === "ACCEPT_WAITLIST_OFFER" || action === "DECLINE_WAITLIST_OFFER"
                    ? { waitlist_id: p.waitlist_id }
                    : action === "BOOK_FOLLOWUP"
                      ? { lab_report_ids: p.lab_report_ids }
                      : undefined;
                act(action, `${m.id}:${b.id}`, {
                  appointment_id: typeof p.appointment_id === "string" ? p.appointment_id : undefined,
                  payload,
                });
              }}
            />
          ))
        )}
      </div>

      {toast && (
        <p
          role="status"
          className={cx(
            "border-t px-6 py-2.5 text-center text-sm font-medium",
            toast.ok
              ? "border-emerald-200 bg-emerald-50 text-emerald-900"
              : "border-red-200 bg-red-50 text-red-700",
          )}
        >
          {toast.text}
        </p>
      )}

      {/* Quick actions + desktop composer */}
      <div className="space-y-3 border-t border-[#DDE6E1] bg-white px-6 py-4">
        <div className="grid grid-cols-3 gap-2.5">
          <QuickAction label="Confirm visit" disabled={!patientId || !!busy} onClick={() => act("CONFIRM_VISIT", "q:confirm")} />
          <QuickAction
            label="Request evening slot"
            disabled={!patientId || !!busy}
            onClick={() => act("REQUEST_RESCHEDULE", "q:resched")}
          />
          <QuickAction
            label="Upload report"
            disabled={!patientId || !!busy}
            onClick={() => fileRef.current?.click()}
          />
          <input
            ref={fileRef}
            type="file"
            accept=".pdf,image/*"
            className="hidden"
            onChange={(e) => {
              const f = e.target.files?.[0];
              e.target.value = "";
              if (f) act("UPLOAD_REPORT", "q:upload", { payload: { file_name: f.name } });
            }}
          />
        </div>

        <form
          className="flex gap-2.5"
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
            placeholder={session ? "Reply as patient (e.g. 4 baje kar do)" : "Link a patient to send a reply"}
            className="h-11 min-w-0 flex-1 rounded-xl border border-[#CBD7D1] bg-white px-4 text-sm text-[#0D1F1B] placeholder:text-[#6D827B] focus:border-[#0F766E] focus:outline-none disabled:bg-[#F7F9F8] disabled:opacity-60"
          />
          <button
            type="submit"
            disabled={!reply.trim() || !session || busy === "reply"}
            className="h-11 cursor-pointer rounded-xl bg-[#0F766E] px-5 text-sm font-semibold text-white transition-colors duration-200 hover:bg-[#115E59] disabled:cursor-not-allowed disabled:opacity-40"
          >
            Send
          </button>
        </form>
      </div>
    </div>
  );
}

function QuickAction({ label, onClick, disabled }: { label: string; onClick(): void; disabled: boolean }) {
  return (
    <button
      type="button"
      onClick={onClick}
      disabled={disabled}
      className="h-10 cursor-pointer rounded-xl border border-[#DDE6E1] bg-[#F7F9F8] px-3 text-sm font-medium text-[#0D1F1B] transition-colors duration-200 hover:bg-[#EEF3F0] disabled:cursor-not-allowed disabled:opacity-45"
    >
      {label}
    </button>
  );
}

const TOKEN_RE = /OPD Token:\s*(OPD-[A-Z]\d+)/;

function Bubble({ m, busy, onButton }: { m: WaMessage; busy: string | null; onButton(b: WaButton): void }) {
  const mine = m.sender === "PATIENT";
  const token = !mine ? TOKEN_RE.exec(m.body)?.[1] : undefined;
  const lines = m.body.split("\n");
  return (
    <div className={cx("flex", mine ? "justify-end" : "justify-start")}>
      <div
        className={cx(
          "max-w-[78%] rounded-2xl px-4 py-3 text-[15px] leading-relaxed shadow-sm",
          mine
            ? "rounded-tr-sm bg-[#D9F2E6] text-[#0D1F1B]"
            : "rounded-tl-sm border border-[#DDE6E1] bg-white text-[#0D1F1B]",
        )}
      >
        {token && (
          <div className="mb-2.5 flex items-center justify-between rounded-xl bg-[#0B2922] px-4 py-2.5 text-white">
            <span className="text-sm text-white/80">OPD Token</span>
            <span className="text-lg font-bold tabular-nums">{token}</span>
          </div>
        )}
        <div className="space-y-1 text-[#0D1F1B]">
          {lines.map((l, i) => (
            <p key={i} className={cx(i === 0 && !mine && "font-semibold")}>
              {l || " "}
            </p>
          ))}
        </div>
        <p className="mt-1.5 text-right text-sm text-[#4B615A] tabular-nums">
          {fmtTime(m.created_at)}
          {mine ? " · Read" : ""}
        </p>
        {!!m.action_buttons.length && (
          <div className="mt-2.5 flex flex-wrap gap-2 border-t border-[#DDE6E1] pt-2.5">
            {m.action_buttons.map((b) => {
              const actionable = b.id in BUTTON_ACTIONS;
              return (
                <button
                  key={b.id}
                  type="button"
                  disabled={!actionable || !!busy}
                  title={actionable ? undefined : "Handled by the front desk in this demo"}
                  onClick={() => onButton(b)}
                  className={cx(
                    "h-10 rounded-xl border px-4 text-sm font-semibold transition-colors duration-200",
                    actionable
                      ? "cursor-pointer border-[#DDE6E1] bg-[#F7F9F8] text-[#0F766E] hover:bg-[#EEF3F0]"
                      : "cursor-not-allowed border-[#DDE6E1] bg-[#F7F9F8] text-[#82978F]",
                  )}
                >
                  {busy === `${m.id}:${b.id}` ? "Working..." : b.label}
                </button>
              );
            })}
          </div>
        )}
      </div>
    </div>
  );
}
