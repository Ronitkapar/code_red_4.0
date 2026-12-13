"use client";

import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { getJSON } from "@/lib/api";
import { MicRecognizer, bcp47, primeVoices, speechRecognitionSupported } from "@/lib/speech";
import type { AgentReplyFrame, Citation, EmotionTone, LatencyMetric, SafetyBrief, SessionResponse, VoiceFrame } from "@/lib/types";
import { type CallStatus, UtteranceRecorder, VoiceCallClient, mediaRecorderSupported } from "@/lib/voiceClient";
import { fmtMs, latencyTone, latencyTotalMs, latestLatency, useWorkspace } from "@/lib/workspace";
import { Waveform } from "./Waveform";
import { EmptyNote, PaneShell, Pill, StateBadge, Toggle, cx } from "./ui";

interface Turn {
  key: string;
  role: "USER" | "AGENT" | "SYSTEM";
  text: string;
  turnId?: string;
  source?: string;
  bargeIn?: boolean;
  emotion?: string;
  emotionTone?: EmotionTone;
  committed?: string | null;
  method?: string;
  journeyState?: string;
  safety?: SafetyBrief | null;
  citations?: Citation[];
  escalated?: boolean;
}

const EMOTION_BADGE: Record<EmotionTone, string> = {
  neutral: "bg-white/15 text-emerald-100",
  amber: "bg-amber-400/20 text-amber-100",
  red: "bg-red-500/30 text-red-100",
  green: "bg-emerald-400/25 text-emerald-100",
};

const EMOTION_PILL: Record<EmotionTone, string> = {
  neutral: "bg-[#EEF3F0] text-[#4B615A]",
  amber: "bg-amber-100 text-amber-900",
  red: "bg-red-100 text-red-800",
  green: "bg-emerald-100 text-emerald-800",
};

let keySeq = 0;
const nextKey = () => `k${++keySeq}`;

function PhoneIcon() {
  return (
    <svg viewBox="0 0 20 20" fill="currentColor" aria-hidden="true" className="h-4 w-4 shrink-0">
      <path d="M2 3.5A1.5 1.5 0 0 1 3.5 2h1.148a1.5 1.5 0 0 1 1.465 1.175l.716 3.223a1.5 1.5 0 0 1-1.052 1.767l-.933.267c-.41.117-.643.555-.48.95a11.542 11.542 0 0 0 6.254 6.254c.395.163.833-.07.95-.48l.267-.933a1.5 1.5 0 0 1 1.767-1.052l3.223.716A1.5 1.5 0 0 1 18 15.352V16.5a1.5 1.5 0 0 1-1.5 1.5H15c-1.149 0-2.263-.15-3.326-.43A13.022 13.022 0 0 1 2.43 8.326 13.019 13.019 0 0 1 2 5V3.5Z" />
    </svg>
  );
}

function MicIcon() {
  return (
    <svg viewBox="0 0 20 20" fill="currentColor" aria-hidden="true" className="h-4 w-4 shrink-0">
      <path d="M7 4a3 3 0 0 1 6 0v6a3 3 0 1 1-6 0V4Z" />
      <path d="M5.5 9.643a.75.75 0 0 0-1.5 0V10c0 3.06 2.29 5.585 5.25 5.954V17.5h-1.5a.75.75 0 0 0 0 1.5h4.5a.75.75 0 0 0 0-1.5h-1.5v-1.546A6.001 6.001 0 0 0 16 10v-.357a.75.75 0 0 0-1.5 0V10a4.5 4.5 0 0 1-9 0v-.357Z" />
    </svg>
  );
}

function VolumeIcon({ className = "h-4 w-4 shrink-0" }: { className?: string }) {
  return (
    <svg viewBox="0 0 20 20" fill="currentColor" aria-hidden="true" className={className}>
      <path d="M10.75 3.22a.75.75 0 0 0-1.28-.53L5.69 6.47H3.25A1.75 1.75 0 0 0 1.5 8.22v3.56c0 .966.784 1.75 1.75 1.75h2.44l3.78 3.78a.75.75 0 0 0 1.28-.53V3.22ZM14.03 5.47a.75.75 0 0 1 1.06 0 6.25 6.25 0 0 1 0 9.06.75.75 0 1 1-1.06-1.06 4.75 4.75 0 0 0 0-6.94.75.75 0 0 1 0-1.06Z" />
    </svg>
  );
}

export function VoiceCallerPane() {
  const ws = useWorkspace();
  const profile = useMemo(
    () => ws.script?.profiles.find((p) => p.id === ws.activeProfileId) ?? null,
    [ws.script, ws.activeProfileId],
  );

  const [status, setStatus] = useState<CallStatus>("idle");
  const [statusDetail, setStatusDetail] = useState<string | null>(null);
  const [speakingTurn, setSpeakingTurn] = useState<string | null>(null);
  const [turns, setTurns] = useState<Turn[]>([]);
  const [caller, setCaller] = useState<string | null>(null);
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
  const [recorderSupported, setRecorderSupported] = useState(false);
  const [sarvamAvailable, setSarvamAvailable] = useState(false);
  const [ttsProvider, setTtsProvider] = useState<"sarvam" | "browser" | null>(null);
  const [sttMode, setSttMode] = useState<"sarvam" | "browser">("browser");
  const [transcribing, setTranscribing] = useState(false);
  const [showPhrases, setShowPhrases] = useState(true);
  const [callerVoice, setCallerVoice] = useState(true);
  const [playingClip, setPlayingClip] = useState<{
    index: number;
    text: string;
    bargeIn: boolean;
    emotion?: string;
    emotionTone?: EmotionTone;
  } | null>(null);
  const [turnLatency, setTurnLatency] = useState<LatencyMetric | null>(null);

  const clientRef = useRef<VoiceCallClient | null>(null);
  const micRef = useRef<MicRecognizer | null>(null);
  const recorderRef = useRef<UtteranceRecorder | null>(null);
  const userPickedSttRef = useRef(false);
  const callerAudioRef = useRef<HTMLAudioElement | null>(null);
  const pendingClipRef = useRef<{
    text: string;
    index: number;
    playAudio: boolean;
    emotion?: string;
    emotionTone?: EmotionTone;
  } | null>(null);
  const callEscalations = useRef<Set<string>>(new Set());
  const sessionRef = useRef<string | null>(null);
  const patientKnown = useRef(false);
  const autoBargeRef = useRef(autoBarge);
  const scrollRef = useRef<HTMLDivElement | null>(null);
  const handlersRef = useRef<{ onFrame(f: VoiceFrame): void }>({ onFrame: () => undefined });

  useEffect(() => {
    setMicSupported(speechRecognitionSupported());
    setRecorderSupported(mediaRecorderSupported());
    primeVoices();
  }, []);
  useEffect(() => {
    setSarvamAvailable(ws.sarvamSttEnabled);
  }, [ws.sarvamSttEnabled]);
  useEffect(() => {
    if (!userPickedSttRef.current) {
      setSttMode(sarvamAvailable && recorderSupported ? "sarvam" : "browser");
    }
  }, [sarvamAvailable, recorderSupported]);
  useEffect(() => {
    autoBargeRef.current = autoBarge;
  }, [autoBarge]);

  const live = status === "live";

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

  handlersRef.current.onFrame = (f: VoiceFrame) => {
    switch (f.type) {
      case "ready": {
        const hasSarvam = f.sarvam_stt_enabled ?? f.providers?.stt === "sarvam";
        setSarvamAvailable(hasSarvam);
        setTtsProvider(f.providers?.tts === "sarvam" ? "sarvam" : "browser");
        if (!userPickedSttRef.current) {
          setSttMode(hasSarvam && recorderSupported ? "sarvam" : "browser");
        }
        break;
      }
      case "tts_start":
        setTtsProvider(f.provider === "sarvam" ? "sarvam" : "browser");
        break;
      case "started":
        setCaller(f.caller);
        if (pendingClipRef.current) {
          const pending = pendingClipRef.current;
          pendingClipRef.current = null;
          setTimeout(() => {
            if (pending.playAudio) {
              playClipAndSendRef.current(pending.text, pending.index, pending.emotion, pending.emotionTone);
            } else {
              sayRef.current(pending.text, 1, 0, "demo", undefined, pending.emotion, pending.emotionTone);
            }
          }, 0);
        }
        break;
      case "session":
        sessionRef.current = f.session_id;
        ws.setVoiceSessionId(f.session_id);
        ws.setFocusSessionId(f.session_id);
        if (f.resumed) {
          addSystem("Recognized returning caller and resumed prior conversation context.");
        }
        syncPatient(f.session_id);
        break;
      case "transcript":
        setTranscribing(false);
        setTurns((ts) => [
          ...ts,
          { key: nextKey(), role: "USER", text: f.text || "(unclear audio)", source: f.provider },
        ]);
        break;
      case "agent_reply":
        setTranscribing(false);
        onAgentReply(f);
        break;
      case "barge_in_ack":
        if (f.turn_id) {
          setTurns((ts) =>
            ts.map((t) =>
              t.role === "AGENT" && t.turnId === f.turn_id
                ? { ...t, committed: f.committed_text ?? "", method: f.method }
                : t,
            ),
          );
        }
        break;
      case "latency":
        setTurnLatency(f);
        break;
      case "stt_unavailable":
        setTranscribing(false);
        setSttMode("browser");
        setNotice("Server speech recognition unavailable. Switched to browser microphone or typed input.");
        break;
      case "provider_fallback":
        if (f.component === "stt") {
          setTranscribing(false);
          setSttMode("browser");
        } else if (f.component === "tts") {
          setTtsProvider("browser");
        }
        setNotice("Switched to fallback voice engine so the call can continue.");
        break;
      case "error":
        setTranscribing(false);
        setNotice(`${f.code}: ${f.message}`);
        break;
      case "call_ended":
        setTranscribing(false);
        addSystem("Call ended.");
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
        key: nextKey(),
        role: "AGENT",
        text: f.text,
        turnId: f.turn_id,
        journeyState: f.journey_state,
        safety: f.safety,
        citations: f.citations,
        escalated: !!f.escalation,
      },
    ]);
    const sid = sessionRef.current;
    if (sid && (!patientKnown.current || f.whatsapp_events.length)) syncPatient(sid);
  };

  const stopCallerAudio = useCallback(() => {
    const audio = callerAudioRef.current;
    callerAudioRef.current = null;
    if (audio) {
      audio.onended = null;
      audio.onerror = null;
      audio.pause();
      audio.src = "";
    }
    setPlayingClip(null);
  }, []);

  const stopMic = useCallback(() => {
    micRef.current?.stop();
    recorderRef.current?.cancel();
    setInterim("");
    setTranscribing(false);
    setMicStream((s) => {
      s?.getTracks().forEach((t) => t.stop());
      return null;
    });
  }, []);

  const resetCallState = useCallback(
    (clearPending = true) => {
      stopCallerAudio();
      if (clearPending) pendingClipRef.current = null;
      setTurns([]);
      setJourneyState(null);
      setCaller(null);
      setNotice(null);
      setTakenOver(null);
      setSpeakingTurn(null);
      setTurnLatency(null);
      sessionRef.current = null;
      patientKnown.current = false;
      callEscalations.current = new Set();
    },
    [stopCallerAudio],
  );

  useEffect(() => {
    const client = new VoiceCallClient({
      onFrame: (f) => handlersRef.current.onFrame(f),
      onStatus: (s, detail) => {
        setStatus(s);
        setStatusDetail(detail ?? null);
      },
      onSpeaking: (t) => setSpeakingTurn(t),
      onPlaybackBlocked: (reason) => setNotice(reason),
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
        if (c?.speakingTurn && !autoBargeRef.current) return;
        sayRef.current(text, conf, stt, "mic");
      },
      onError: (code) => setNotice(`Microphone: ${code}`),
      onStateChange: (on) => setListening(on),
    });
    recorderRef.current = new UtteranceRecorder(client, {
      onStateChange: (on) => setListening(on),
      onSending: (sending) => setTranscribing(sending),
      onStream: (stream) => setMicStream(stream),
      onError: (reason) => {
        setTranscribing(false);
        if (speechRecognitionSupported()) {
          setSttMode("browser");
          setNotice(`Sarvam mic capture (${reason}); switched to Browser STT fallback.`);
        } else {
          setNotice(`Microphone capture failed (${reason}). Use sample phrases or type below.`);
        }
      },
    });
    return () => {
      stopCallerAudio();
      micRef.current?.stop();
      recorderRef.current?.cancel();
      client.close();
    };
  }, [stopCallerAudio]);

  useEffect(() => {
    if (clientRef.current) clientRef.current.muted = muted;
  }, [muted]);

  const startCall = useCallback(
    (clearPending = true) => {
      if (!profile || !clientRef.current) return;
      clientRef.current.unlockAudio();
      resetCallState(clearPending);
      ws.setWaPatientId(null);
      const sid = `call_${profile.id}_${Date.now().toString(36)}`;
      sessionRef.current = sid;
      clientRef.current.muted = muted;
      clientRef.current.connect(sid, profile.phone, profile.language);
    },
    [profile, muted, ws, resetCallState],
  );

  const endCall = useCallback(() => {
    stopCallerAudio();
    pendingClipRef.current = null;
    clientRef.current?.end();
    stopMic();
  }, [stopCallerAudio, stopMic]);

  const say = (
    text: string,
    confidence = 1,
    sttMs = 0,
    source = "typed",
    explicitBargeIn?: boolean,
    emotion?: string,
    emotionTone?: EmotionTone,
  ) => {
    const c = clientRef.current;
    const clean = text.trim();
    if (!c || !clean || takenOver) return;
    c.unlockAudio();
    if (!c.isOpen) {
      pendingClipRef.current = { text: clean, index: -1, playAudio: false, emotion, emotionTone };
      if (status !== "connecting") startCall(false);
      return;
    }
    const wasSpeaking = explicitBargeIn ?? !!c.speakingTurn;
    if (c.sendTranscript(clean, confidence, sttMs)) {
      setTurns((ts) => [
        ...ts,
        { key: nextKey(), role: "USER", text: clean, source, bargeIn: wasSpeaking, emotion, emotionTone },
      ]);
    }
  };
  const sayRef = useRef(say);
  sayRef.current = say;

  const playClipAndSend = (text: string, index: number, emotion?: string, emotionTone?: EmotionTone) => {
    const c = clientRef.current;
    const clean = text.trim();
    if (!c || !clean || takenOver || !profile) return;
    c.unlockAudio();

    if (!callerVoice || muted || index < 0) {
      stopCallerAudio();
      say(clean, 1, 0, "demo", undefined, emotion, emotionTone);
      return;
    }

    if (playingClip && playingClip.index === index) {
      const barge = playingClip.bargeIn;
      const em = playingClip.emotion;
      const emTone = playingClip.emotionTone;
      stopCallerAudio();
      say(clean, 1, 0, "demo", barge, em, emTone);
      return;
    }

    if (!c.isOpen) {
      pendingClipRef.current = { text: clean, index, playAudio: true, emotion, emotionTone };
      if (status !== "connecting") startCall(false);
      return;
    }

    stopCallerAudio();
    const wasSpeaking = !!c.speakingTurn;
    if (wasSpeaking) c.interrupt();

    const clipUrl = `/audio/demo/${encodeURIComponent(profile.id)}-${index}.mp3`;
    const audio = new Audio(clipUrl);
    callerAudioRef.current = audio;
    setPlayingClip({ index, text: clean, bargeIn: wasSpeaking, emotion, emotionTone });

    const commitClip = () => {
      if (callerAudioRef.current !== audio) return;
      stopCallerAudio();
      sayRef.current(clean, 1, 0, "demo", wasSpeaking, emotion, emotionTone);
    };

    audio.onended = commitClip;
    audio.onerror = commitClip;
    audio.play().catch(commitClip);
  };
  const playClipAndSendRef = useRef(playClipAndSend);
  playClipAndSendRef.current = playClipAndSend;

  const toggleMic = async () => {
    clientRef.current?.unlockAudio();
    if (listening) {
      if (recorderRef.current?.active) {
        recorderRef.current.stop();
        return;
      }
      return stopMic();
    }
    if (!profile) return;
    if (sttMode === "sarvam") {
      const ok = await recorderRef.current?.start();
      if (!ok && micSupported) {
        setSttMode("browser");
      }
      return;
    }
    micRef.current?.start(bcp47(profile.language));
    try {
      const stream = await navigator.mediaDevices.getUserMedia({
        audio: { echoCancellation: true, noiseSuppression: true },
      });
      setMicStream(stream);
    } catch {
      setNotice("Microphone permission denied. Use the sample phrases or type below.");
    }
  };

  const selectSttMode = (mode: "sarvam" | "browser") => {
    if (listening) stopMic();
    userPickedSttRef.current = true;
    setSttMode(mode);
  };

  const micAvailableForMode = sttMode === "sarvam" ? sarvamAvailable && recorderSupported : micSupported;

  useEffect(() => {
    clientRef.current?.close();
    stopMic();
    resetCallState();
    setStatus("idle");
  }, [ws.activeProfileId, stopMic, resetCallState]);

  useEffect(() => {
    if (ws.feed.resetEpoch === 0) return;
    clientRef.current?.close();
    stopMic();
    resetCallState();
    setStatus("idle");
  }, [ws.feed.resetEpoch, stopMic, resetCallState]);

  useEffect(() => {
    const all = [...Object.values(ws.feed.escalationAlerts), ...(ws.opd?.escalations ?? [])];
    if (!takenOver) {
      const hit = all.find((e) => callEscalations.current.has(e.id) && e.status === "TAKEN_OVER");
      if (hit) {
        setTakenOver(hit.id);
        stopCallerAudio();
        addSystem("A nurse has taken over this call with the full handoff summary.");
        clientRef.current?.end();
        stopMic();
      }
      return;
    }
    const resolved = all.find((e) => e.id === takenOver && e.status === "RESOLVED");
    if (resolved) {
      setTakenOver(null);
      addSystem("Escalation resolved. Returned to AI receptionist.");
    }
  }, [ws.feed.escalationAlerts, ws.opd, takenOver, stopCallerAudio, stopMic]);

  useEffect(() => {
    scrollRef.current?.scrollTo({ top: scrollRef.current.scrollHeight, behavior: "smooth" });
  }, [turns]);

  const statusPill =
    status === "connecting" ? (
      <Pill tone="amber">Connecting...</Pill>
    ) : status === "live" ? (
      <Pill tone="green">Live call</Pill>
    ) : status === "ended" ? (
      <Pill>Ended</Pill>
    ) : status === "error" ? (
      <Pill tone="red">Error</Pill>
    ) : null;

  return (
    <PaneShell
      title="Voice Desk"
      subtitle={profile ? `${profile.label}, ${caller ?? profile.phone_masked}` : "Select a caller above"}
      right={
        <div className="flex items-center gap-2">
          {journeyState && <StateBadge state={journeyState} />}
          {statusPill}
        </div>
      }
    >
      {/* Call controls */}
      <div className="space-y-2.5 border-b border-[#DDE6E1] px-5 py-3">
        <div className="flex flex-wrap items-center gap-2.5">
          {live || status === "connecting" ? (
            <button
              type="button"
              onClick={endCall}
              className="inline-flex h-11 cursor-pointer items-center gap-2 rounded-xl bg-red-600 px-5 text-sm font-semibold text-white transition-colors duration-200 hover:bg-red-700"
            >
              <PhoneIcon />
              End Call
            </button>
          ) : (
            <button
              type="button"
              onClick={() => startCall(true)}
              disabled={!profile}
              className="inline-flex h-11 cursor-pointer items-center gap-2 rounded-xl bg-[#0F766E] px-5 text-sm font-semibold text-white transition-colors duration-200 hover:bg-[#115E59] disabled:cursor-not-allowed disabled:opacity-50"
            >
              <PhoneIcon />
              Start Call
            </button>
          )}

          <button
            type="button"
            onClick={toggleMic}
            disabled={!live || !micAvailableForMode || transcribing}
            title={
              sttMode === "sarvam"
                ? sarvamAvailable && recorderSupported
                  ? "Record utterance and send to Sarvam STT"
                  : "Sarvam STT or MediaRecorder unavailable"
                : micSupported
                  ? "Browser speech recognition (Chrome or Edge)"
                  : "Speech recognition is not supported in this browser"
            }
            className={cx(
              "inline-flex h-11 cursor-pointer items-center gap-2 rounded-xl px-4 text-sm font-semibold ring-1 ring-inset transition-colors duration-200 disabled:cursor-not-allowed disabled:opacity-50",
              listening
                ? "bg-[#0369A1] text-white ring-[#0369A1]"
                : "bg-white text-[#0D1F1B] ring-[#CBD7D1] hover:bg-[#EEF3F0]",
            )}
          >
            <MicIcon />
            {sttMode === "sarvam"
              ? listening
                ? "Stop & send"
                : transcribing
                  ? "Transcribing..."
                  : "Record Mic"
              : listening
                ? "Mic active"
                : "Mic"}
          </button>

          <button
            type="button"
            onClick={() => clientRef.current?.interrupt()}
            disabled={!speakingTurn}
            className="inline-flex h-11 cursor-pointer items-center rounded-xl bg-amber-600 px-4 text-sm font-semibold text-white transition-colors duration-200 hover:bg-amber-700 disabled:cursor-not-allowed disabled:bg-[#EEF3F0] disabled:text-[#82978F]"
          >
            Interrupt
          </button>

          <div className="ml-auto flex flex-wrap items-center gap-1.5">
            <div
              role="group"
              aria-label="Speech recognition mode"
              className="inline-flex rounded-lg border border-[#CBD7D1] bg-[#F7F9F8] p-0.5 text-xs font-semibold"
            >
              <button
                type="button"
                disabled={!sarvamAvailable || !recorderSupported}
                title={
                  sarvamAvailable && recorderSupported
                    ? "Stream mic audio to Sarvam Saarika STT"
                    : "Set SARVAM_API_KEY on backend to enable Sarvam STT"
                }
                onClick={() => selectSttMode("sarvam")}
                className={cx(
                  "cursor-pointer rounded-md px-2.5 py-1 transition-colors duration-150 disabled:cursor-not-allowed disabled:opacity-45",
                  sttMode === "sarvam" ? "bg-[#0F766E] text-white" : "text-[#4B615A] hover:text-[#0D1F1B]",
                )}
              >
                Sarvam STT
              </button>
              <button
                type="button"
                disabled={!micSupported}
                title={micSupported ? "Use browser Web Speech API" : "Web Speech API not supported in this browser"}
                onClick={() => selectSttMode("browser")}
                className={cx(
                  "cursor-pointer rounded-md px-2.5 py-1 transition-colors duration-150 disabled:cursor-not-allowed disabled:opacity-45",
                  sttMode === "browser" ? "bg-[#0B2922] text-white" : "text-[#4B615A] hover:text-[#0D1F1B]",
                )}
              >
                Browser STT
              </button>
            </div>
            <Pill tone={sttMode === "sarvam" ? "teal" : "slate"}>
              {sttMode === "sarvam" ? "Sarvam STT" : "Browser STT"}
            </Pill>
            {ttsProvider && (
              <Pill tone={ttsProvider === "sarvam" ? "teal" : "amber"}>
                {ttsProvider === "sarvam" ? "Sarvam Voice" : "Browser TTS"}
              </Pill>
            )}
          </div>
        </div>

        <div className="flex flex-wrap items-center gap-x-6 gap-y-2 text-sm text-[#4B615A]">
          <label
            className="flex cursor-pointer items-center gap-2.5"
            title="Play expressive caller audio clips with live emotion cues"
          >
            <Toggle checked={callerVoice} onChange={setCallerVoice} label="Caller voice & emotion" />
            <span>Caller voice &amp; emotion</span>
          </label>
          <label className="flex cursor-pointer items-center gap-2.5">
            <Toggle
              checked={muted}
              onChange={(v) => {
                if (!v) clientRef.current?.unlockAudio();
                setMuted(v);
              }}
              label="Mute playback"
            />
            <span>Mute playback</span>
          </label>
          <label
            className="flex cursor-pointer items-center gap-2.5"
            title="Speech on the microphone interrupts the receptionist automatically. Best used with headphones."
          >
            <Toggle checked={autoBarge} onChange={setAutoBarge} label="Auto interrupt" tone="amber" />
            <span>Auto interrupt (headphones)</span>
          </label>
        </div>

        <Waveform
          stream={micStream}
          agentSpeaking={!!speakingTurn}
          callerSpeaking={!!playingClip}
          callerTone={playingClip?.emotionTone ?? "neutral"}
          active={live}
        />

        <LatencyBudgetHud metric={turnLatency ?? latestLatency(ws.feed, sessionRef.current)} />

        {(playingClip || speakingTurn || interim || listening) && (
          <div className="flex flex-wrap items-center justify-between gap-2 rounded-xl border border-[#DDE6E1] bg-[#F7F9F8] px-3 py-2 text-sm font-medium" aria-live="polite">
            {playingClip ? (
              <div className="flex min-w-0 flex-1 items-center gap-2 text-[#0B2922]">
                <span
                  className={cx(
                    "h-2.5 w-2.5 shrink-0 animate-pulse rounded-full",
                    playingClip.emotionTone === "red"
                      ? "bg-red-600"
                      : playingClip.emotionTone === "amber"
                        ? "bg-amber-600"
                        : playingClip.emotionTone === "green"
                          ? "bg-emerald-600"
                          : "bg-[#0B2922]",
                  )}
                />
                <span className="shrink-0 font-semibold">
                  {profile?.label.replace(/^New Caller:\s*|^Returning:\s*/i, "") || "Caller"} speaking
                </span>
                {playingClip.emotion && (
                  <span
                    className={cx(
                      "shrink-0 rounded-full px-2 py-0.5 text-xs font-semibold",
                      EMOTION_PILL[playingClip.emotionTone ?? "neutral"],
                    )}
                  >
                    {playingClip.emotion}
                  </span>
                )}
                <span className="truncate text-[#4B615A] italic">&ldquo;{playingClip.text}&rdquo;</span>
              </div>
            ) : (
              <span className="text-[#0369A1]">
                {speakingTurn
                  ? "Receptionist speaking — interrupt anytime."
                  : interim
                    ? `"${interim}"`
                    : "Listening..."}
              </span>
            )}
            {playingClip && (
              <button
                type="button"
                onClick={() => {
                  const p = playingClip;
                  stopCallerAudio();
                  say(p.text, 1, 0, "demo", p.bargeIn, p.emotion, p.emotionTone);
                }}
                className="shrink-0 cursor-pointer rounded-lg border border-[#CBD7D1] bg-white px-2.5 py-1 text-sm font-semibold text-[#0B2922] transition-colors duration-200 hover:bg-[#EEF3F0]"
              >
                Skip & send now
              </button>
            )}
          </div>
        )}

        {statusDetail && <p className="text-sm font-medium text-red-600">{statusDetail}</p>}

        {notice && (
          <div className="flex items-start justify-between gap-3 rounded-xl border border-amber-200 bg-amber-50 px-3.5 py-2.5 text-sm text-amber-900">
            <span>{notice}</span>
            <button
              type="button"
              className="cursor-pointer font-semibold text-amber-700 hover:text-amber-900"
              onClick={() => setNotice(null)}
              aria-label="Dismiss notice"
            >
              Dismiss
            </button>
          </div>
        )}
      </div>

      {/* Live conversation transcript */}
      <div ref={scrollRef} className="console-scroll min-h-20 flex-1 space-y-2.5 overflow-y-auto px-5 py-3">
        {turns.length === 0 ? (
          <EmptyNote>Start a call, use your microphone, or click a sample phrase below to begin.</EmptyNote>
        ) : (
          turns.map((t) => <TurnRow key={t.key} t={t} speaking={t.turnId !== undefined && t.turnId === speakingTurn} />)
        )}
      </div>

      {/* Sample phrases + text composer */}
      {profile && (
        <div className="space-y-2.5 border-t border-[#DDE6E1] bg-[#F7F9F8] px-5 py-3">
          <div className="flex items-center justify-between gap-2">
            <span className="text-sm font-semibold text-[#0D1F1B]">Sample caller phrases</span>
            <button
              type="button"
              onClick={() => setShowPhrases((v) => !v)}
              className="cursor-pointer text-sm font-medium text-[#0F766E] hover:text-[#0B2922]"
            >
              {showPhrases ? "Hide phrases" : "Show phrases"}
            </button>
          </div>

          {showPhrases && (
            <div className="grid grid-cols-1 gap-2 sm:grid-cols-2">
              {profile.utterances.map((u, idx) => {
                const isPlaying = playingClip?.index === idx;
                return (
                  <button
                    key={u.text}
                    type="button"
                    disabled={!!takenOver}
                    onClick={() => playClipAndSend(u.text, idx, u.emotion, u.emotion_tone)}
                    className={cx(
                      "cursor-pointer rounded-xl border px-3 py-2 text-left text-sm leading-snug transition-colors duration-200 disabled:cursor-not-allowed disabled:opacity-50",
                      isPlaying
                        ? "border-[#0B2922] bg-[#E8F1ED] ring-2 ring-[#0F766E]/40"
                        : u.barge_in
                          ? cx(
                              "border-amber-300 bg-amber-50 hover:bg-amber-100",
                              speakingTurn && "ring-2 ring-amber-400",
                            )
                          : "border-[#DDE6E1] bg-white hover:border-[#0F766E] hover:bg-[#EEF3F0]/50",
                    )}
                  >
                    <span className="block font-medium text-[#0D1F1B]">{u.text}</span>
                    {(u.hint || u.emotion || (callerVoice && !muted)) && (
                      <span className="mt-1.5 flex flex-wrap items-center justify-between gap-1.5 text-xs text-[#4B615A]">
                        <span className="flex flex-wrap items-center gap-1.5">
                          {u.emotion && (
                            <span
                              className={cx(
                                "inline-flex items-center rounded-full px-2 py-0.5 font-semibold",
                                EMOTION_PILL[u.emotion_tone ?? "neutral"],
                              )}
                            >
                              {u.emotion}
                            </span>
                          )}
                          {u.hint && <span>{u.hint}</span>}
                        </span>
                        {callerVoice && !muted && (
                          <span
                            className={cx(
                              "inline-flex shrink-0 items-center gap-1 font-medium",
                              isPlaying ? "text-[#0F766E]" : "text-[#4B615A]",
                            )}
                          >
                            <VolumeIcon className="h-3.5 w-3.5" />
                            {isPlaying ? "Speaking..." : "Voice"}
                          </span>
                        )}
                      </span>
                    )}
                  </button>
                );
              })}
            </div>
          )}

          <form
            className="flex gap-2.5"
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
              placeholder="Type what the caller says..."
              className="h-11 min-w-0 flex-1 rounded-xl border border-[#CBD7D1] bg-white px-4 text-sm text-[#0D1F1B] placeholder:text-[#6D827B] focus:border-[#0F766E] focus:outline-none"
            />
            <button
              type="submit"
              disabled={!typed.trim() || !!takenOver}
              className="h-11 cursor-pointer rounded-xl bg-[#0B2922] px-5 text-sm font-semibold text-white transition-colors duration-200 hover:bg-[#143F35] disabled:cursor-not-allowed disabled:opacity-40"
            >
              Send
            </button>
          </form>
        </div>
      )}
    </PaneShell>
  );
}

function LatencyBudgetHud({ metric }: { metric: LatencyMetric | null }) {
  const total = latencyTotalMs(metric);
  const tone = latencyTone(total);
  const demoOrText = metric !== null && (metric.stt_ms ?? 0) === 0;
  const stages: { label: string; value: string }[] = [
    { label: "STT", value: metric ? fmtMs(metric.stt_ms) : "—" },
    { label: "Gate 1", value: metric ? fmtMs(metric.gate1_ms) : "—" },
    { label: "Gate 2", value: metric ? fmtMs(metric.gate2_ms) : "—" },
    { label: "LLM+Tools", value: metric ? fmtMs(metric.llm_tool_ms) : "—" },
    { label: "TTS 1st Byte", value: metric ? fmtMs(metric.tts_first_byte_ms) : "—" },
  ];

  return (
    <div
      aria-label="Live latency budget"
      className="flex flex-wrap items-center justify-between gap-2 rounded-xl border border-[#DDE6E1] bg-[#F7F9F8] px-3 py-2 text-sm"
    >
      <div className="flex flex-wrap items-center gap-x-3 gap-y-1">
        {stages.map((s, idx) => (
          <span key={s.label} className="inline-flex items-center gap-1 tabular-nums">
            {idx > 0 && <span className="text-[#CBD7D1]" aria-hidden="true">|</span>}
            <span className="text-[#4B615A]">{s.label}</span>
            <span className="font-semibold text-[#0D1F1B]">{s.value}</span>
          </span>
        ))}
      </div>
      <div className="flex items-center gap-2">
        {demoOrText && <Pill tone="slate">Demo clip / Text</Pill>}
        <Pill tone={tone} title="Target p95 <= 1,500 ms">
          <span className="tabular-nums">Total: {fmtMs(total)}</span>
        </Pill>
      </div>
    </div>
  );
}

function TurnRow({ t, speaking }: { t: Turn; speaking: boolean }) {
  if (t.role === "SYSTEM") {
    return <p className="py-1 text-center text-sm text-[#4B615A]">{t.text}</p>;
  }
  if (t.role === "USER") {
    return (
      <div className="flex justify-end">
        <div className="max-w-[82%] rounded-2xl rounded-br-sm bg-[#0B2922] px-4 py-3 text-[15px] leading-relaxed text-white">
          {(t.bargeIn || t.emotion) && (
            <div className="mb-1.5 flex flex-wrap items-center gap-1.5">
              {t.bargeIn && (
                <span className="rounded-full bg-amber-400/20 px-2 py-0.5 text-xs font-semibold text-amber-200">
                  Interrupted
                </span>
              )}
              {t.emotion && (
                <span
                  className={cx(
                    "rounded-full px-2 py-0.5 text-xs font-semibold",
                    EMOTION_BADGE[t.emotionTone ?? "neutral"],
                  )}
                >
                  {t.emotion}
                </span>
              )}
            </div>
          )}
          {t.text}
        </div>
      </div>
    );
  }
  const cut = t.committed !== undefined && t.committed !== null;
  const spoken = cut ? (t.committed ?? "") : t.text;
  const dropped = cut ? t.text.slice(spoken.length) : "";
  return (
    <div className="flex justify-start">
      <div
        className={cx(
          "max-w-[88%] rounded-2xl rounded-bl-sm px-4 py-3 text-[15px] leading-relaxed",
          t.escalated ? "border border-red-200 bg-red-50" : "bg-[#EEF3F0]",
        )}
      >
        <div className="mb-1.5 flex flex-wrap items-center gap-2">
          <span className="text-sm font-semibold text-[#0F766E]">Receptionist</span>
          {speaking && <Pill tone="teal">Speaking</Pill>}
          {t.safety && t.safety.action !== "ALLOW" && (
            <Pill tone="red" title={t.safety.reason ?? ""}>
              {t.safety.action === "ESCALATE" ? "Escalated to nurse" : "Policy boundary applied"}
            </Pill>
          )}
        </div>
        <p className="text-[#0D1F1B]">
          {spoken}
          {dropped && (
            <span
              className="text-[#6D827B] line-through decoration-[#6D827B]"
              title="Unspoken portion not saved to history"
            >
              {spoken ? " " : ""}
              {dropped.trimStart()}
            </span>
          )}
        </p>
        {cut && <p className="mt-1.5 text-sm font-medium text-amber-700">Interrupted mid-sentence</p>}
        {!!t.citations?.length && (
          <p className="mt-1.5 text-sm text-[#4B615A]">
            Verified policy: {t.citations.map((c) => c.title || c.doc_id).join(", ")}
          </p>
        )}
      </div>
    </div>
  );
}
