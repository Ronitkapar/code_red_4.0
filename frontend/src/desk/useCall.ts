import { useEffect, useRef, useState } from "react";
import { MicRecognizer, bcp47, primeVoices } from "@/lib/speech";
import { VoiceCallClient, UtteranceRecorder, type CallStatus } from "@/lib/voiceClient";
import type { DemoProfile, LatencyMetric, VoiceFrame, AgentReplyFrame } from "@/lib/types";
import type { Hospital } from "./useHospital";

type Input = { text: string; index?: number; confidence?: number; delay?: number };
type Line = {
  text: string;
  role: "patient" | "desk";
  turn?: string;
  interrupted?: boolean;
  sources?: string[];
  emotion?: string;
};
type Phase = "ready" | "clip" | "waiting" | "reply";
const initial = {
  status: "idle" as CallStatus,
  phase: "ready" as Phase,
  session: "",
  started: 0,
  lines: [] as Line[],
  next: 0,
  playing: -1,
  sent: [] as number[],
  auto: false,
  listening: false,
  interim: "",
  notice: "",
  resumed: false,
  reply: undefined as AgentReplyFrame | undefined,
  latency: undefined as LatencyMetric | undefined,
};

export function useCall(hospital: Hospital) {
  const [selected, setSelected] = useState("");
  const profile = hospital.profiles.find((p) => p.id === selected) ?? hospital.profiles[0];
  const [state, set] = useState(initial);
  const patch = (changes: Partial<typeof initial>) => set((s) => ({ ...s, ...changes }));
  const [muted, setMuted] = useState(false);
  const [clips, setClips] = useState(true);
  const [interrupt, setInterrupt] = useState(false);
  const [provider, setProvider] = useState<"browser" | "sarvam" | null>(null);
  const [language, setLanguage] = useState("");
  const serverSpeech = !!hospital.health?.sarvam_stt_enabled;
  const mode = serverSpeech ? (provider ?? "sarvam") : "browser";
  const client = useRef<VoiceCallClient | null>(null);
  const clip = useRef<HTMLAudioElement | null>(null);
  const mic = useRef<MicRecognizer | null>(null);
  const recorder = useRef<UtteranceRecorder | null>(null);
  const connecting = state.status === "connecting";
  const live = state.status === "live";
  const active = live || connecting;
  const session = hospital.opd?.sessions.find((s) => s.session_id === state.session);
  const escalation =
    hospital.opd?.escalations.find((e) => e.session_id === state.session) ?? state.reply?.escalation;
  const held = escalation?.status === "TAKEN_OVER" || escalation?.status === "OPEN";
  const accepting = !connecting && !held && state.phase !== "waiting" && state.phase !== "clip";

  function stopMic() {
    mic.current?.stop();
    mic.current = null;
    recorder.current?.cancel();
    recorder.current = null;
    patch({ listening: false, interim: "" });
  }
  function silence() {
    if (clip.current) {
      clip.current.onended = clip.current.onerror = null;
      clip.current.pause();
      clip.current = null;
    }
    stopMic();
  }
  function finish(status: CallStatus = "ended", notice = "") {
    const socket = client.current;
    client.current = null;
    silence();
    socket?.end();
    socket?.dispose();
    patch({ status, phase: "ready", playing: -1, auto: false, notice });
    hospital.refresh();
  }
  function choose(p: DemoProfile) {
    if (active) return;
    setSelected(p.id);
    set(initial);
  }
  function fail(notice: string) {
    patch({ notice, auto: false, phase: "ready", playing: -1 });
  }
  function add(line: Line) {
    set((s) => ({ ...s, lines: [...s.lines, line] }));
  }
  function receive(frame: VoiceFrame) {
    switch (frame.type) {
      case "session":
        patch({ session: frame.session_id, resumed: frame.resumed });
        break;
      case "transcript":
        add({ role: "patient", text: frame.text || "Audio unclear" });
        break;
      case "agent_reply":
        add({
          role: "desk",
          text: frame.text,
          turn: frame.turn_id,
          sources: frame.citations.map((c) => c.doc_id),
        });
        patch({ reply: frame, phase: "reply" });
        if (frame.escalation) {
          stopMic();
          patch({ auto: false });
        }
        hospital.refresh();
        break;
      case "latency":
        patch({ latency: frame });
        break;
      case "barge_in_ack":
        set((s) => ({
          ...s,
          lines: s.lines.map((line) =>
            line.turn === frame.turn_id && line.role === "desk"
              ? { ...line, text: frame.committed_text ?? "", interrupted: true }
              : line,
          ),
        }));
        break;
      case "error":
        fail(frame.message);
        break;
      case "call_ended":
        finish();
        break;
      case "provider_fallback":
        if (frame.component === "tts") patch({ notice: "Using browser audio for this reply." });
        break;
      case "stt_unavailable":
        setProvider("browser");
        fail("Server recognition is unavailable. Try the browser microphone or type your message.");
        break;
    }
  }

  // A line is submitted exactly once, on clip completion or immediate text fallback.
  function submit(input: Input, socket: VoiceCallClient, withAudio = false) {
    const { text, index, confidence, delay } = input;
    const line = index == null ? undefined : profile.utterances[index];
    if (socket.speakingTurn) socket.interrupt();
    const send = () => {
      if (socket !== client.current) return;
      if (!socket.sendTranscript(text, confidence, delay))
        return finish("error", "Call disconnected. Start again to retry.");
      add({ role: "patient", text, emotion: line?.emotion });
      patch({ phase: "waiting", playing: -1, interim: "" });
      if (index != null) set((s) => ({ ...s, next: index + 1, sent: [...s.sent, index] }));
    };
    if (!withAudio || !line) return send();
    patch({ phase: "clip", playing: index });
    const audio = new Audio("/audio/demo/" + encodeURIComponent(profile.id) + "-" + index + ".mp3");
    clip.current = audio;
    const complete = (failed: boolean) => {
      if (clip.current !== audio) return;
      audio.pause();
      clip.current = null;
      if (failed) patch({ notice: "Caller audio couldn’t play. Sent the line as text." });
      send();
    };
    audio.onended = () => complete(false);
    audio.onerror = () => complete(true);
    audio.onstalled = () => complete(true);
    audio.play().catch(() => complete(true));
  }

  function start(input?: Input, auto = false) {
    if (!profile || client.current) return;
    primeVoices();
    set({ ...initial, status: "connecting", auto });
    const socket: VoiceCallClient = new VoiceCallClient({
      onStatus: (status, detail) => {
        if (socket !== client.current) return;
        if (status === "error" || status === "ended")
          finish(status, detail ?? "The connection closed. Start a new call.");
      },
      onFrame: (frame) => {
        if (socket !== client.current) return;
        if (frame.type === "started") {
          patch({ status: "live", started: Date.now() });
          if (input) submit(input, socket, clips && !muted && input.index != null);
        } else receive(frame);
      },
      onSpeaking: (id) => {
        if (!id && client.current === socket)
          set((s) => (s.phase === "reply" ? { ...s, phase: "ready" } : s));
      },
      onPlaybackBlocked: () => patch({ notice: "Playback unavailable. Follow the written transcript." }),
    });
    client.current = socket;
    socket.muted = muted;
    socket.unlockAudio();
    try {
      socket.connect("demo-" + crypto.randomUUID(), profile.phone, language || profile.language);
    } catch {
      finish("error", "Couldn’t open a call. Use localhost or HTTPS and check the API connection.");
    }
  }

  function send(input: Input, auto = false) {
    if (!profile || !accepting) return;
    if (!live || !client.current) return start(input, auto);
    stopMic();
    patch({ notice: "", auto });
    client.current.unlockAudio();
    submit(input, client.current, clips && !muted && input.index != null);
  }
  function play(index: number, auto = false) {
    const line = profile?.utterances[index];
    if (line) send({ text: line.text, index }, auto);
  }
  function playAll() {
    if (state.auto) return patch({ auto: false });
    if (!active) return play(0, true);
    patch({ auto: true, next: state.next >= profile.utterances.length ? 0 : state.next });
  }

  function toggleMic() {
    const socket = client.current;
    if (recorder.current?.active) {
      recorder.current.stop();
      return;
    }
    if (state.listening) return stopMic();
    if (!socket || !live || !accepting) return;
    socket.interrupt();
    patch({ notice: "", auto: false, listening: true });
    const onError = (code: string) => {
      if (socket !== client.current) return;
      stopMic();
      fail(
        "Microphone unavailable (" +
          code.toLowerCase().replaceAll("_", " ") +
          "). Try Chrome or Edge, or type a message.",
      );
    };
    const onStateChange = (listening: boolean) => patch({ listening });
    if (mode === "sarvam") {
      const capture = new UtteranceRecorder(socket, {
        onError,
        onStateChange,
        onSending: () => patch({ phase: "waiting" }),
      });
      recorder.current = capture;
      void capture.start();
      return;
    }
    const recognition = new MicRecognizer({
      onStateChange,
      onError,
      onInterim: (text) => {
        if (recognition !== mic.current) return;
        if (socket.speakingTurn && interrupt) socket.interrupt();
        if (!socket.speakingTurn) patch({ interim: text });
      },
      onFinal: (text, confidence, delay) => {
        if (recognition !== mic.current || (socket.speakingTurn && !interrupt)) return;
        if (!interrupt) stopMic();
        submit({ text, confidence, delay }, socket);
      },
    });
    mic.current = recognition;
    recognition.start(bcp47(language || profile.language));
  }

  const nextAction = useRef(play);
  useEffect(() => {
    nextAction.current = play;
  });
  const count = profile?.utterances.length ?? 0;
  const barge = profile?.utterances[state.next]?.barge_in;
  useEffect(() => {
    if (!live || !state.auto || held) return;
    if (state.next >= count) {
      set((s) => ({ ...s, auto: false }));
      return;
    }
    const bargeNow = state.phase === "reply" && barge;
    if (!bargeNow && state.phase !== "ready") return;
    const timer = setTimeout(() => nextAction.current(state.next, true), bargeNow ? 2400 : 650);
    return () => clearTimeout(timer);
  }, [live, held, state.auto, state.phase, state.next, count, barge]);

  useEffect(() => {
    if (state.phase !== "waiting") return;
    const timer = setTimeout(
      () => finish("error", "No response received. Check Live monitor before retrying."),
      35000,
    );
    return () => clearTimeout(timer);
  }, [state.phase]);

  useEffect(() => {
    if (escalation?.status === "TAKEN_OVER") {
      client.current?.interrupt();
      silence();
      patch({ auto: false, phase: "ready", playing: -1 });
    }
  }, [escalation?.status]);
  useEffect(() => {
    if (!connecting) return;
    const timeout = setTimeout(
      () => finish("error", "Call timed out. Check the connection and try again."),
      10000,
    );
    return () => clearTimeout(timeout);
  }, [connecting]);
  useEffect(
    () => () => {
      client.current?.dispose();
      client.current = null;
      mic.current?.stop();
      recorder.current?.cancel();
      clip.current?.pause();
      clip.current = null;
    },
    [],
  );

  return {
    ...state,
    selected: profile,
    live,
    active,
    connecting,
    accepting,
    held,
    sessionInfo: session,
    escalation,
    muted,
    clips,
    setClips,
    serverSpeech,
    mode,
    setProvider,
    language,
    setLanguage,
    interrupt,
    setInterrupt,
    choose,
    start,
    send,
    play,
    playAll,
    toggleMic,
    stopMic,
    end: () => finish(),
    dismiss: () => patch({ notice: "" }),
    cut: () => client.current?.interrupt(),
    toggleSound: () => {
      if (clip.current) clip.current.muted = !muted;
      client.current?.setMuted(!muted);
      setMuted(!muted);
    },
  };
}
export type Call = ReturnType<typeof useCall>;
