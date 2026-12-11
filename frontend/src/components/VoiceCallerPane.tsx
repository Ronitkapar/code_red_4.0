"use client";

import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { getJSON } from "@/lib/api";
import { MicRecognizer, bcp47, primeVoices, speechRecognitionSupported } from "@/lib/speech";
import type { AgentReplyFrame, Citation, LatencyMetric, SafetyBrief, SessionResponse, VoiceFrame } from "@/lib/types";
import { type CallStatus, VoiceCallClient } from "@/lib/voiceClient";
import { fmtMs, useWorkspace } from "@/lib/workspace";
import { Waveform } from "./Waveform";
import { EmptyNote, PaneShell, Pill, StateBadge, Toggle, cx } from "./ui";

interface Turn {
  key: string;
  role: "USER" | "AGENT" | "SYSTEM";
  text: string;
  turnId?: string;
  source?: string;
  bargeIn?: boolean;
  committed?: string | null; // AGENT after barge-in: what was actually spoken & saved
  method?: string;
  journeyState?: string;
  engine?: string;
  safety?: SafetyBrief | null;
  citations?: Citation[];
  escalated?: boolean;
}

let keySeq = 0;
const nextKey = () => `k${++keySeq}`;

export function VoiceCallerPane() {
  const ws = useWorkspace();
  const profile = useMemo(() => ws.script?.profiles.find((p) => p.id === ws.activeProfileId) ?? null, [ws.script, ws.activeProfileId]);

  const [status, setStatus] = useState<CallStatus>("idle");
  const [statusDetail, setStatusDetail] = useState<string | null>(null);
  const [speakingTurn, setSpeakingTurn] = useState<string | null>(null);
  const [turns, setTurns] = useState<Turn[]>([]);
  const [latency, setLatency] = useState<LatencyMetric | null>(null);
  const [providers, setProviders] = useState<{ stt: string; tts: string } | null>(null);
  const [caller, setCaller] = useState<string | null>(null);
  const [sessionId, setSessionId] = useState<string | null>(null);
  const [journeyState, setJourneyState] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);
  const [typed, setTyped] = useState("");
  const [muted, setMuted] = useState(false);
  const [autoBarge, setAutoBarge] = useState(false);
  const [listening, setListening] = useState(false);
  const [interim, setInterim] = useState("");
  const [micStream, setMicStream] = useState<MediaStream | null>(null);
  const [takenOver, setTakenOver] = useState<string | null>(null);
  const [micSupported, setMicSupported] = useState(false);

  const clientRef = useRef<VoiceCallClient | null>(null);
  const micRef = useRef<MicRecognizer | null>(null);
  const pendingUtterance = useRef<string | null>(null);
  const callEscalations = useRef<Set<string>>(new Set());
  const sessionRef = useRef<string | null>(null);
  const patientKnown = useRef(false);
  const autoBargeRef = useRef(autoBarge);
  const scrollRef = useRef<HTMLDivElement | null>(null);
  const handlersRef = useRef<{ onFrame(f: VoiceFrame): void }>({ onFrame: () => undefined });

  useEffect(() => {
    setMicSupported(speechRecognitionSupported());
    primeVoices();
  }, []);
  useEffect(() => {
    autoBargeRef.current = autoBarge;
  }, [autoBarge]);

  const live = status === "live";

  // ------------------------------------------------------------------ patient lookup -> WhatsApp pane
  const syncPatient = useCallback(
    (sid: string) => {
      getJSON<SessionResponse>(`/api/sessions/${encodeURIComponent(sid)}`, { turns: 1 })
        .then((r) => {
          if (sessionRef.current !== sid) return;
          setJourneyState(r.session.journey_state);
          if (r.session.patient_id) {
            patientKnown.current = true;
            ws.setWaPatientId(r.session.patient_id);
          }
        })
        .catch(() => undefined);
    },
    [ws],
  );

  // ------------------------------------------------------------------ frames
  handlersRef.current.onFrame = (f: VoiceFrame) => {
    switch (f.type) {
      case "ready":
        setProviders(f.providers);
        break;
      case "started":
        setCaller(f.caller);
        if (pendingUtterance.current) {
          const text = pendingUtterance.current;
          pendingUtterance.current = null;
          setTimeout(() => say(text, 1, 0, "demo"), 0);
        }
        break;
      case "session":
        sessionRef.current = f.session_id;
        setSessionId(f.session_id);
        ws.setVoiceSessionId(f.session_id);
        ws.setFocusSessionId(f.session_id);
        if (f.resumed) addSystem(`Recognised returning caller — resumed journey ${f.session_id} (last channel: ${f.previous_channel ?? "—"})`);
        syncPatient(f.session_id);
        break;
      case "agent_reply":
        onAgentReply(f);
        break;
      case "barge_in_ack":
        if (f.turn_id)
          setTurns((ts) => ts.map((t) => (t.role === "AGENT" && t.turnId === f.turn_id ? { ...t, committed: f.committed_text ?? "", method: f.method } : t)));
        break;
      case "latency":
        setLatency(f);
        break;
      case "stt_unavailable":
        setNotice("Server speech-to-text unavailable — using browser speech recognition / typed input.");
        break;
      case "provider_fallback":
        setNotice(`${f.component.toUpperCase()} provider ${f.from} unavailable → ${f.to} fallback (call continues).`);
        break;
      case "error":
        setNotice(`${f.code}: ${f.message}`);
        break;
      case "call_ended":
        addSystem("Call ended — the agent's last reply was committed up to what was heard.");
        break;
    }
  };

  const addSystem = (text: string) => setTurns((ts) => [...ts, { key: nextKey(), role: "SYSTEM", text }]);

  const onAgentReply = (f: AgentReplyFrame) => {
    setJourneyState(f.journey_state);
    if (f.escalation?.id) callEscalations.current.add(f.escalation.id);
    setTurns((ts) => [
      ...ts,
      {
        key: nextKey(), role: "AGENT", text: f.text, turnId: f.turn_id, journeyState: f.journey_state, engine: f.engine,
        safety: f.safety, citations: f.citations, escalated: !!f.escalation,
      },
    ]);
    const sid = sessionRef.current;
    if (sid && (!patientKnown.current || f.whatsapp_events.length)) syncPatient(sid);
  };

  // ------------------------------------------------------------------ client lifecycle
  useEffect(() => {
    const client = new VoiceCallClient({
      onFrame: (f) => handlersRef.current.onFrame(f),
      onStatus: (s, detail) => {
        setStatus(s);
        setStatusDetail(detail ?? null);
      },
      onSpeaking: (t) => setSpeakingTurn(t),
    });
    clientRef.current = client;
    micRef.current = new MicRecognizer({
      onInterim: (text) => {
        setInterim(text);
        const c = clientRef.current;
        if (autoBargeRef.current && c?.speakingTurn && text.trim().split(/\s+/).length >= 2) c.interrupt();
      },
      onFinal: (text, conf, stt) => {
        setInterim("");
        const c = clientRef.current;
        // Without headphones the mic hears our own TTS: ignore results while speaking unless auto barge-in is on.
        if (c?.speakingTurn && !autoBargeRef.current) return;
        sayRef.current(text, conf, stt, "mic");
      },
      onError: (code) => setNotice(`Microphone: ${code}`),
      onStateChange: (on) => setListening(on),
    });
    return () => {
      micRef.current?.stop();
      client.close();
    };
  }, []);

  useEffect(() => {
    if (clientRef.current) clientRef.current.muted = muted;
  }, [muted]);

  const stopMic = useCallback(() => {
    micRef.current?.stop();
    setInterim("");
    setMicStream((s) => {
      s?.getTracks().forEach((t) => t.stop());
      return null;
    });
  }, []);

  const resetCallState = () => {
    setTurns([]);
    setLatency(null);
    setSessionId(null);
    setJourneyState(null);
    setCaller(null);
    setNotice(null);
    setTakenOver(null);
    setSpeakingTurn(null);
    sessionRef.current = null;
    patientKnown.current = false;
    callEscalations.current = new Set();
  };

  const startCall = useCallback(() => {
    if (!profile || !clientRef.current) return;
    resetCallState();
    ws.setWaPatientId(null);
    const sid = `call_${profile.id}_${Date.now().toString(36)}`;
    sessionRef.current = sid;
    setSessionId(sid);
    clientRef.current.muted = muted;
    clientRef.current.connect(sid, profile.phone, profile.language);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [profile, muted, ws]);

  const endCall = useCallback(() => {
    clientRef.current?.end();
    stopMic();
  }, [stopMic]);

  // ------------------------------------------------------------------ speaking
  const say = (text: string, confidence = 1, sttMs = 0, source = "typed") => {
    const c = clientRef.current;
    const clean = text.trim();
    if (!c || !clean || takenOver) return;
    if (!c.isOpen) {
      pendingUtterance.current = clean;
      if (status !== "connecting") startCall();
      return;
    }
    const wasSpeaking = !!c.speakingTurn;
    if (c.sendTranscript(clean, confidence, sttMs)) {
      setTurns((ts) => [...ts, { key: nextKey(), role: "USER", text: clean, source, bargeIn: wasSpeaking }]);
    }
  };
  const sayRef = useRef(say);
  sayRef.current = say;

  const toggleMic = async () => {
    if (listening) return stopMic();
    if (!profile) return;
    micRef.current?.start(bcp47(profile.language));
    try {
      const stream = await navigator.mediaDevices.getUserMedia({ audio: { echoCancellation: true, noiseSuppression: true } });
      setMicStream(stream);
    } catch {
      setNotice("Microphone permission denied — use the demo utterance buttons or type instead.");
    }
  };

  // ------------------------------------------------------------------ external events
  // Switching caller profile ends the current call.
  useEffect(() => {
    clientRef.current?.close();
    stopMic();
    resetCallState();
    setStatus("idle");
  }, [ws.activeProfileId, stopMic]);

  // Demo reset clears the call.
  useEffect(() => {
    if (ws.feed.resetEpoch === 0) return;
    clientRef.current?.close();
    stopMic();
    resetCallState();
    setStatus("idle");
  }, [ws.feed.resetEpoch, stopMic]);

  // Nurse took over this call's escalation -> AI leaves the call, context is already on the handoff card.
  useEffect(() => {
    if (takenOver) return;
    const all = [...Object.values(ws.feed.escalationAlerts), ...(ws.opd?.escalations ?? [])];
    const hit = all.find((e) => callEscalations.current.has(e.id) && e.status === "TAKEN_OVER");
    if (hit) {
      setTakenOver(hit.id);
      addSystem("A nurse has taken over this call with the full handoff summary — the AI has left the line.");
      clientRef.current?.end();
      stopMic();
    }
  }, [ws.feed.escalationAlerts, ws.opd, takenOver, stopMic]);

  useEffect(() => {
    scrollRef.current?.scrollTo({ top: scrollRef.current.scrollHeight, behavior: "smooth" });
  }, [turns]);

  // ------------------------------------------------------------------ render
  const statusPill = {
    idle: <Pill>Idle</Pill>,
    connecting: <Pill tone="amber">Connecting…</Pill>,
    live: <Pill tone="green">● Live</Pill>,
    ended: <Pill>Ended</Pill>,
    error: <Pill tone="red">Error</Pill>,
  }[status];

  return (
    <PaneShell
      title="Voice Caller"
      subtitle={profile ? `${profile.label} · ${caller ?? profile.phone_masked}` : "Choose a caller in the top bar"}
      right={
        <div className="flex items-center gap-1.5">
          {journeyState && <StateBadge state={journeyState} size="xs" />}
          {statusPill}
        </div>
      }
    >
      <div className="space-y-3 border-b border-slate-100 p-4">
        {profile && <p className="text-xs text-slate-500">{profile.description}</p>}
        <div className="flex flex-wrap items-center gap-2">
          {live || status === "connecting" ? (
            <button type="button" onClick={endCall} className="rounded-lg bg-red-600 px-3 py-1.5 text-sm font-semibold text-white hover:bg-red-500">
              End Call
            </button>
          ) : (
            <button
              type="button"
              onClick={startCall}
              disabled={!profile}
              className="rounded-lg bg-teal-600 px-3 py-1.5 text-sm font-semibold text-white hover:bg-teal-500 disabled:opacity-50"
            >
              Start Call
            </button>
          )}
          <button
            type="button"
            onClick={toggleMic}
            disabled={!live || !micSupported}
            title={micSupported ? "Web Speech recognition (Chrome / Edge)" : "Web Speech recognition is not supported in this browser"}
            className={cx(
              "rounded-lg px-3 py-1.5 text-sm font-medium ring-1 ring-inset disabled:opacity-50",
              listening ? "bg-sky-600 text-white ring-sky-600" : "bg-white text-slate-700 ring-slate-300 hover:bg-slate-50",
            )}
          >
            {listening ? "● Mic on" : "Mic"}
          </button>
          <button
            type="button"
            onClick={() => clientRef.current?.interrupt()}
            disabled={!speakingTurn}
            className="rounded-lg bg-amber-500 px-3 py-1.5 text-sm font-semibold text-white hover:bg-amber-400 disabled:bg-slate-200 disabled:text-slate-400"
          >
            Interrupt / Barge-In
          </button>
        </div>
        <div className="flex flex-wrap items-center gap-x-4 gap-y-1 text-xs text-slate-600">
          <label className="flex items-center gap-2">
            <Toggle checked={muted} onChange={setMuted} label="Silent playback" />
            Silent playback
          </label>
          <label className="flex items-center gap-2" title="Speech on the mic interrupts the agent. Use headphones, or the mic will hear the agent's own voice.">
            <Toggle checked={autoBarge} onChange={setAutoBarge} label="Auto barge-in" tone="amber" />
            Auto barge-in (headphones)
          </label>
          {providers && (
            <span className="text-slate-400">
              STT {providers.stt} · TTS {providers.tts}
            </span>
          )}
        </div>
        <Waveform stream={micStream} agentSpeaking={!!speakingTurn} active={live} />
        <p className="min-h-4 text-xs italic text-sky-700" aria-live="polite">
          {speakingTurn ? "Agent speaking… interrupt any time." : interim ? `“${interim}”` : listening ? "Listening…" : ""}
        </p>
        {statusDetail && <p className="text-xs text-red-600">{statusDetail}</p>}
        {notice && (
          <p className="flex items-start justify-between gap-2 rounded-md bg-amber-50 px-2 py-1 text-xs text-amber-800">
            <span>{notice}</span>
            <button type="button" className="text-amber-600" onClick={() => setNotice(null)} aria-label="Dismiss">
              ×
            </button>
          </p>
        )}
      </div>

      {profile && (
        <div className="border-b border-slate-100 px-4 py-3">
          <p className="mb-1.5 text-[11px] font-semibold tracking-wide text-slate-500 uppercase">Quick Hinglish utterances (noisy hall backup)</p>
          <div className="flex flex-col gap-1.5">
            {profile.utterances.map((u) => (
              <button
                key={u.text}
                type="button"
                disabled={!!takenOver}
                onClick={() => say(u.text, 1, 0, "demo")}
                className={cx(
                  "rounded-lg border px-2.5 py-1.5 text-left text-xs transition disabled:opacity-50",
                  u.barge_in
                    ? cx("border-amber-300 bg-amber-50 hover:bg-amber-100", speakingTurn && "ring-2 ring-amber-400")
                    : "border-slate-200 bg-slate-50 hover:bg-slate-100",
                )}
              >
                <span className="block text-slate-800">“{u.text}”</span>
                {u.hint && <span className="text-[10px] text-slate-500">{u.barge_in ? "⚡ " : ""}{u.hint}</span>}
              </button>
            ))}
          </div>
          <form
            className="mt-2 flex gap-2"
            onSubmit={(e) => {
              e.preventDefault();
              say(typed);
              setTyped("");
            }}
          >
            <input
              value={typed}
              onChange={(e) => setTyped(e.target.value)}
              maxLength={1000}
              placeholder="Or type what the caller says…"
              className="min-w-0 flex-1 rounded-lg border border-slate-300 px-2.5 py-1.5 text-sm focus:border-teal-500 focus:outline-none"
            />
            <button type="submit" disabled={!typed.trim() || !!takenOver} className="rounded-lg bg-slate-800 px-3 text-sm text-white disabled:opacity-40">
              Say
            </button>
          </form>
        </div>
      )}

      <div ref={scrollRef} className="min-h-40 flex-1 space-y-2 overflow-y-auto px-4 py-3">
        {turns.length === 0 ? (
          <EmptyNote>Start the call, then speak, tap an utterance or type. Each turn streams here live.</EmptyNote>
        ) : (
          turns.map((t) => <TurnRow key={t.key} t={t} speaking={t.turnId !== undefined && t.turnId === speakingTurn} />)
        )}
      </div>

      <LatencyHud latency={latency} />
    </PaneShell>
  );
}

function TurnRow({ t, speaking }: { t: Turn; speaking: boolean }) {
  if (t.role === "SYSTEM") return <p className="text-center text-[11px] text-slate-500">{t.text}</p>;
  if (t.role === "USER")
    return (
      <div className="flex justify-end">
        <div className="max-w-[85%] rounded-2xl rounded-br-sm bg-sky-600 px-3 py-2 text-sm text-white">
          {t.bargeIn && <span className="mb-0.5 block text-[10px] font-semibold text-amber-200">⚡ BARGE-IN</span>}
          {t.text}
        </div>
      </div>
    );
  const cut = t.committed !== undefined && t.committed !== null;
  const spoken = cut ? t.committed ?? "" : t.text;
  const dropped = cut ? t.text.slice(spoken.length) : "";
  return (
    <div className="flex justify-start">
      <div className={cx("max-w-[90%] rounded-2xl rounded-bl-sm px-3 py-2 text-sm", t.escalated ? "bg-red-50 ring-1 ring-red-200" : "bg-slate-100")}>
        <div className="mb-1 flex flex-wrap items-center gap-1">
          <span className="text-[10px] font-semibold text-teal-700">AROGYADESK</span>
          {speaking && <Pill tone="teal">speaking</Pill>}
          {t.safety && t.safety.action !== "ALLOW" && (
            <Pill tone="red" title={t.safety.reason ?? ""}>
              {t.safety.gate_triggered} · {t.safety.action}
            </Pill>
          )}
          {t.engine && <span className="text-[10px] text-slate-400">{t.engine}</span>}
        </div>
        <p className="text-slate-800">
          {spoken}
          {dropped && (
            <span className="text-slate-400 line-through decoration-slate-400" title="Never heard by the caller — not saved to history">
              {spoken ? " " : ""}
              {dropped.trimStart()}
            </span>
          )}
        </p>
        {cut && (
          <p className="mt-1 text-[10px] text-amber-700">
            Interrupted · saved {spoken.length} chars, dropped {dropped.length} ({t.method})
          </p>
        )}
        {!!t.citations?.length && (
          <div className="mt-1 flex flex-wrap gap-1">
            {t.citations.map((c) => (
              <Pill key={c.doc_id} tone="violet" title={c.title}>
                {c.doc_id}
              </Pill>
            ))}
          </div>
        )}
      </div>
    </div>
  );
}

function LatencyHud({ latency }: { latency: LatencyMetric | null }) {
  const cells: [string, number | undefined][] = [
    ["STT", latency?.stt_ms],
    ["Gate 1", latency?.gate1_ms],
    ["Gate 2", latency?.gate2_ms],
    ["LLM + tools", latency?.llm_tool_ms],
    ["TTS 1st byte", latency?.tts_first_byte_ms],
    ["Total e2e", latency?.total_e2e_ms],
  ];
  return (
    <div className="grid grid-cols-3 gap-px border-t border-slate-100 bg-slate-100 text-center sm:grid-cols-6">
      {cells.map(([label, v]) => (
        <div key={label} className="bg-white px-1 py-1.5">
          <div className="text-[10px] text-slate-500">{label}</div>
          <div className={cx("font-mono text-xs font-semibold", label === "Total e2e" && v !== undefined && v < 1000 ? "text-emerald-700" : "text-slate-800")}>
            {fmtMs(v)}
          </div>
        </div>
      ))}
    </div>
  );
}
