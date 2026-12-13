// Client for /ws/voice/{session_id} (Stage 4 protocol).
//
// Playback: `tts_cue` sentences are spoken with speechSynthesis (boundary events tell us exactly how much
// was said), `tts_chunk` WAV sentences play through <audio>. When the tab is muted or speech synthesis is
// missing, a timer completes each cue. Muted demos advance at a faster reading pace.
//
// Barge-in: stop playback, then send `barge_in{turn_id, audio_played_ms, text_spoken, text_remaining}`.
// The server only ever commits a word-aligned prefix of its own reply (text_remaining is never stored).

import { WS_BASE } from "./api";
import { pickVoice, speechSynthesisSupported } from "./speech";
import type { AgentReplyFrame, BargeAckFrame, TtsFrame, VoiceFrame } from "./types";

export type CallStatus = "idle" | "connecting" | "live" | "ended" | "error";

export interface VoiceCallEvents {
  onFrame(frame: VoiceFrame): void;
  onStatus(status: CallStatus, detail?: string): void;
  onSpeaking(turnId: string | null): void;
  onLocalBargeIn?(info: { turnId: string; spokenChars: number; playedMs: number }): void;
  onPlaybackBlocked?(reason: string): void;
}

interface Cue {
  seq: number;
  text: string;
  charOffset: number;
  durationMs: number;
  lang: string;
  audioB64?: string;
  mime?: string;
}

interface TurnPlayback {
  turnId: string;
  text: string;
  cues: Cue[];
  nextIdx: number;
  ended: boolean; // tts_end received
  interrupted: boolean;
  finished: boolean; // playback_done sent
  playing: Cue | null;
  playedMs: number; // completed cues
  cueStartedAt: number;
  spokenChars: number;
}

const SESSION_RE = /^[A-Za-z0-9_\-:.]{1,80}$/;

export class VoiceCallClient {
  private ws: WebSocket | null = null;
  private turn: TurnPlayback | null = null;
  private gen = 0; // invalidates callbacks of stopped utterances / audio / timers
  private audio: HTMLAudioElement | null = null;
  private audioCtx: AudioContext | null = null;
  private audioSource: AudioBufferSourceNode | null = null;
  private timer: ReturnType<typeof setTimeout> | null = null;
  private watchdog: ReturnType<typeof setTimeout> | null = null;
  private pingTimer: ReturnType<typeof setInterval> | null = null;
  private status: CallStatus = "idle";
  muted = false;

  constructor(private events: VoiceCallEvents) {}

  get speakingTurn(): string | null {
    const t = this.turn;
    return t && !t.interrupted && !t.finished && (t.playing !== null || t.nextIdx < t.cues.length || !t.ended)
      ? t.turnId
      : null;
  }

  get isOpen(): boolean {
    return this.ws?.readyState === WebSocket.OPEN;
  }

  /** Call synchronously inside user click/submit handlers so Chrome/Safari keep Web Audio unlocked. */
  unlockAudio(): void {
    if (typeof window === "undefined") return;
    const w = window as unknown as { AudioContext?: typeof AudioContext; webkitAudioContext?: typeof AudioContext };
    const Ctor = w.AudioContext ?? w.webkitAudioContext;
    if (!Ctor) return;
    if (!this.audioCtx || this.audioCtx.state === "closed") {
      this.audioCtx = new Ctor();
    }
    if (this.audioCtx.state === "suspended") {
      this.audioCtx.resume().catch(() => undefined);
    }
  }

  connect(sessionId: string, callerPhone: string | null, language: string | null): void {
    if (!SESSION_RE.test(sessionId)) throw new Error("bad session id");
    this.close();
    this.setStatus("connecting");
    const ws = new WebSocket(`${WS_BASE}/ws/voice/${encodeURIComponent(sessionId)}`);
    this.ws = ws;
    ws.onopen = () => {
      if (this.ws !== ws) return;
      // Caller ID travels in a frame, never in the URL (keeps raw numbers out of access logs).
      this.send({ type: "start", caller_phone: callerPhone, language });
      this.pingTimer = setInterval(() => this.send({ type: "ping" }), 20000);
    };
    ws.onmessage = (ev) => {
      if (this.ws !== ws || typeof ev.data !== "string") return;
      let frame: VoiceFrame;
      try {
        frame = JSON.parse(ev.data) as VoiceFrame;
      } catch {
        return;
      }
      this.handle(frame);
    };
    ws.onerror = () => {
      if (this.ws === ws) this.setStatus("error", "Voice socket error — is the backend running?");
    };
    ws.onclose = () => {
      if (this.ws !== ws) return;
      this.ws = null;
      this.clearPing();
      this.stopPlayback();
      if (this.status !== "error") this.setStatus("ended");
    };
  }

  /** Send a final transcript (Web Speech, typed or a demo button). Interrupts the agent if it is speaking. */
  sendTranscript(text: string, confidence = 1, sttMs = 0): boolean {
    if (!this.isOpen || !text.trim()) return false;
    if (this.speakingTurn) this.interrupt();
    this.send({ type: "final_transcript", text: text.trim(), confidence, stt_ms: sttMs });
    return true;
  }

  /** Stream one base64-encoded audio chunk for server-side Sarvam STT. */
  sendAudioChunk(base64Data: string, mime?: string): boolean {
    if (!this.isOpen || !base64Data) return false;
    this.send({ type: "audio_chunk", data: base64Data, ...(mime ? { mime } : {}) });
    return true;
  }

  /** Signal end of the spoken utterance so the server runs Sarvam STT. */
  sendAudioEnd(): boolean {
    if (!this.isOpen) return false;
    this.send({ type: "audio_end" });
    return true;
  }

  /** Barge-in: stop speaking now and tell the server exactly how much the caller heard. */
  interrupt(): boolean {
    const t = this.turn;
    if (!t || !this.speakingTurn) return false;
    const now = performance.now();
    let playedMs = t.playedMs;
    let spoken = t.spokenChars;
    if (t.playing) {
      const elapsed = Math.min(Math.max(now - t.cueStartedAt, 0), t.playing.durationMs);
      playedMs += elapsed;
      // Audio / timer cues have no word boundaries: estimate by elapsed share (server snaps to whole words).
      if (spoken <= t.playing.charOffset && t.playing.durationMs > 0) {
        spoken = t.playing.charOffset + Math.floor((t.playing.text.length * elapsed) / t.playing.durationMs);
      }
    }
    spoken = Math.min(Math.max(spoken, 0), t.text.length);
    t.interrupted = true;
    this.stopPlayback();
    this.send({
      type: "barge_in",
      turn_id: t.turnId,
      audio_played_ms: Math.round(playedMs),
      text_spoken: t.text.slice(0, spoken),
      text_remaining: t.text.slice(spoken),
    });
    this.events.onLocalBargeIn?.({ turnId: t.turnId, spokenChars: spoken, playedMs });
    this.events.onSpeaking(null);
    return true;
  }

  end(): void {
    if (!this.ws) return;
    this.stopPlayback();
    this.events.onSpeaking(null);
    if (this.isOpen) this.send({ type: "end_call" });
    const ws = this.ws;
    setTimeout(() => {
      if (ws.readyState === WebSocket.OPEN || ws.readyState === WebSocket.CONNECTING) ws.close();
    }, 800);
  }

  close(): void {
    this.stopPlayback();
    this.clearPing();
    const ws = this.ws;
    this.ws = null;
    if (ws && (ws.readyState === WebSocket.OPEN || ws.readyState === WebSocket.CONNECTING)) ws.close();
    this.turn = null;
  }

  dispose(): void {
    this.close();
    void this.audioCtx?.close().catch(() => undefined);
    this.audioCtx = null;
  }

  setMuted(muted: boolean): void {
    this.muted = muted;
    const turn = this.turn;
    const cue = turn?.playing;
    if (!muted || !turn || !cue) return;
    // Silence the active cue without reporting a caller interruption to the server.
    const remaining = cue.durationMs - (performance.now() - turn.cueStartedAt);
    this.stopPlayback();
    turn.playing = cue;
    this.timer = setTimeout(() => {
      turn.playedMs += cue.durationMs;
      turn.spokenChars = cue.charOffset + cue.text.length;
      turn.playing = null;
      turn.nextIdx += 1;
      this.playNext();
    }, Math.max(0, Math.min(remaining, 1100)));
  }

  // ------------------------------------------------------------------ frames
  private handle(f: VoiceFrame): void {
    switch (f.type) {
      case "ready":
      case "started":
        this.setStatus("live");
        break;
      case "agent_reply":
        this.newTurn(f);
        break;
      case "tts_cue":
      case "tts_chunk":
        this.enqueue(f);
        break;
      case "tts_end": {
        const t = this.turn;
        if (t && t.turnId === f.turn_id) {
          t.ended = true;
          if (!t.playing) this.playNext();
        }
        break;
      }
      case "tts_stop": {
        const t = this.turn;
        if (t && t.turnId === f.turn_id && !t.interrupted) {
          t.interrupted = true;
          this.stopPlayback();
          this.events.onSpeaking(null);
        }
        break;
      }
      case "call_ended":
        this.stopPlayback();
        break;
    }
    this.events.onFrame(f);
  }

  private newTurn(f: AgentReplyFrame): void {
    if (this.turn && this.speakingTurn) this.stopPlayback();
    this.turn = {
      turnId: f.turn_id, text: f.text, cues: [], nextIdx: 0, ended: false, interrupted: false, finished: false,
      playing: null, playedMs: 0, cueStartedAt: 0, spokenChars: 0,
    };
  }

  private enqueue(f: TtsFrame): void {
    const t = this.turn;
    if (!t || t.turnId !== f.turn_id || t.interrupted) return; // late frames of an interrupted turn
    t.cues.push({
      seq: f.seq, text: f.text, charOffset: f.char_offset, durationMs: f.duration_ms, lang: f.lang,
      audioB64: f.type === "tts_chunk" ? f.audio_b64 : undefined, mime: f.mime,
    });
    t.cues.sort((a, b) => a.seq - b.seq);
    if (!t.playing) this.playNext();
  }

  // ------------------------------------------------------------------ playback
  private playNext(): void {
    const t = this.turn;
    if (!t || t.interrupted || t.finished) return;
    const cue = t.cues[t.nextIdx];
    if (!cue) {
      t.playing = null;
      if (t.ended) {
        t.finished = true;
        this.send({ type: "playback_done", turn_id: t.turnId });
        this.events.onSpeaking(null);
      }
      return;
    }
    t.playing = cue;
    t.cueStartedAt = performance.now();
    this.events.onSpeaking(t.turnId);
    const gen = ++this.gen;
    const done = () => {
      if (gen !== this.gen) return;
      this.clearTimers();
      t.playedMs += cue.durationMs;
      t.spokenChars = cue.charOffset + cue.text.length;
      t.playing = null;
      t.nextIdx += 1;
      this.playNext();
    };
    // Some browsers never fire `onend` for speech; never let playback hang.
    this.watchdog = setTimeout(done, cue.durationMs * 2.5 + 2000);

    if (this.muted) {
      this.timer = setTimeout(done, Math.min(cue.durationMs, 1600));
      return;
    }
    if (cue.audioB64) return this.playAudio(cue, gen, t, done);
    if (speechSynthesisSupported()) return this.playSpeech(cue, gen, t, done);
    this.playTimer(cue, done);
  }

  private playTimer(cue: Cue, done: () => void): void {
    this.timer = setTimeout(done, cue.durationMs);
  }

  private playAudio(cue: Cue, gen: number, t: TurnPlayback, done: () => void): void {
    const b64 = cue.audioB64;
    if (!b64) {
      this.playTimer(cue, done);
      return;
    }
    const ctx = this.audioCtx;
    if (ctx && ctx.state !== "closed") {
      const startWebAudio = async () => {
        if (ctx.state === "suspended") await ctx.resume();
        const audioData = base64ToArrayBuffer(b64);
        const buffer = await ctx.decodeAudioData(audioData);
        if (gen !== this.gen) return;
        const src = ctx.createBufferSource();
        src.buffer = buffer;
        src.connect(ctx.destination);
        this.audioSource = src;
        t.cueStartedAt = performance.now();
        src.onended = () => {
          if (this.audioSource === src) this.audioSource = null;
          done();
        };
        src.start(0);
      };
      startWebAudio().catch(() => {
        if (gen === this.gen) this.playAudioElement(cue, gen, t, done);
      });
      return;
    }
    this.playAudioElement(cue, gen, t, done);
  }

  private playAudioElement(cue: Cue, gen: number, t: TurnPlayback, done: () => void): void {
    const audio = new Audio(`data:${cue.mime ?? "audio/wav"};base64,${cue.audioB64}`);
    this.audio = audio;
    audio.onended = done;
    audio.onerror = () => gen === this.gen && this.fallbackOrTimer(cue, gen, t, done);
    audio
      .play()
      .then(() => {
        if (gen === this.gen) t.cueStartedAt = performance.now();
      })
      .catch(() => {
        if (gen !== this.gen) return;
        this.events.onPlaybackBlocked?.("Browser blocked audio autoplay — click anywhere or unmute to hear AI voice.");
        this.fallbackOrTimer(cue, gen, t, done);
      });
  }

  private fallbackOrTimer(cue: Cue, gen: number, t: TurnPlayback, done: () => void): void {
    if (speechSynthesisSupported()) {
      this.playSpeech(cue, gen, t, done);
    } else {
      this.playTimer(cue, done);
    }
  }

  private playSpeech(cue: Cue, gen: number, t: TurnPlayback, done: () => void): void {
    const synth = window.speechSynthesis;
    const u = new SpeechSynthesisUtterance(cue.text);
    u.lang = cue.lang;
    const voice = pickVoice(cue.lang);
    if (voice) u.voice = voice;
    u.rate = 1;
    u.onboundary = (e) => {
      if (gen === this.gen) t.spokenChars = cue.charOffset + e.charIndex;
    };
    u.onend = done;
    u.onerror = (e) => {
      if (gen !== this.gen) return;
      if (e.error === "interrupted" || e.error === "canceled") return;
      this.playTimer(cue, done);
    };
    synth.speak(u);
  }

  private stopPlayback(): void {
    this.gen += 1;
    this.clearTimers();
    if (this.audioSource) {
      this.audioSource.onended = null;
      try {
        this.audioSource.stop();
      } catch {
        /* ignore */
      }
      this.audioSource.disconnect();
      this.audioSource = null;
    }
    if (this.audio) {
      this.audio.onended = null;
      this.audio.onerror = null;
      this.audio.pause();
      this.audio.src = "";
      this.audio = null;
    }
    if (speechSynthesisSupported()) window.speechSynthesis.cancel();
    if (this.turn) this.turn.playing = null;
  }

  private clearTimers(): void {
    if (this.timer) clearTimeout(this.timer);
    if (this.watchdog) clearTimeout(this.watchdog);
    this.timer = this.watchdog = null;
  }

  private clearPing(): void {
    if (this.pingTimer) clearInterval(this.pingTimer);
    this.pingTimer = null;
  }

  private send(obj: Record<string, unknown>): void {
    if (this.ws?.readyState === WebSocket.OPEN) this.ws.send(JSON.stringify(obj));
  }

  private setStatus(s: CallStatus, detail?: string): void {
    this.status = s;
    this.events.onStatus(s, detail);
  }
}

export function mediaRecorderSupported(): boolean {
  return (
    typeof window !== "undefined" &&
    typeof MediaRecorder !== "undefined" &&
    !!navigator.mediaDevices?.getUserMedia
  );
}

export function pickRecorderMime(): string | undefined {
  if (typeof MediaRecorder === "undefined" || typeof MediaRecorder.isTypeSupported !== "function") {
    return undefined;
  }
  const candidates = ["audio/webm;codecs=opus", "audio/webm", "audio/ogg;codecs=opus", "audio/mp4"];
  return candidates.find((m) => MediaRecorder.isTypeSupported(m));
}

function base64ToArrayBuffer(b64: string): ArrayBuffer {
  const bin = atob(b64);
  const ab = new ArrayBuffer(bin.length);
  const bytes = new Uint8Array(ab);
  for (let i = 0; i < bin.length; i += 1) {
    bytes[i] = bin.charCodeAt(i);
  }
  return ab;
}

async function blobToBase64(blob: Blob): Promise<string> {
  const buf = new Uint8Array(await blob.arrayBuffer());
  const chunks: string[] = [];
  for (let i = 0; i < buf.length; i += 8192) {
    chunks.push(String.fromCharCode(...buf.subarray(i, i + 8192)));
  }
  return btoa(chunks.join(""));
}

export interface UtteranceRecorderHandlers {
  onStateChange(recording: boolean): void;
  onSending?(sending: boolean): void;
  onError(reason: string): void;
  onStream?(stream: MediaStream | null): void;
}

/**
 * Captures microphone audio via MediaRecorder and streams audio_chunk + audio_end frames
 * over VoiceCallClient for server-side Sarvam STT.
 */
export class UtteranceRecorder {
  private attempt = 0;
  private recorder: MediaRecorder | null = null;
  private stream: MediaStream | null = null;
  private queue: Promise<void> = Promise.resolve();
  private totalBytes = 0;
  private sentAny = false;
  private cancelled = false;

  constructor(
    private client: VoiceCallClient,
    private handlers: UtteranceRecorderHandlers,
    private maxAudioBytes = 2_000_000,
  ) {}

  get active(): boolean {
    return this.recorder !== null && this.recorder.state !== "inactive";
  }

  async start(): Promise<boolean> {
    if (!mediaRecorderSupported()) {
      this.handlers.onError("MEDIA_RECORDER_UNSUPPORTED");
      return false;
    }
    if (!this.client.isOpen) {
      this.handlers.onError("CALL_NOT_CONNECTED");
      return false;
    }
    this.cancel();
    const attempt = this.attempt;
    if (this.client.speakingTurn) this.client.interrupt();

    let stream: MediaStream;
    try {
      stream = await navigator.mediaDevices.getUserMedia({
        audio: { echoCancellation: true, noiseSuppression: true },
      });
    } catch {
      this.handlers.onError("MIC_PERMISSION_DENIED");
      return false;
    }

    if (attempt !== this.attempt || !this.client.isOpen) {
      stream.getTracks().forEach((t) => t.stop());
      return false;
    }
    const mime = pickRecorderMime();
    let rec: MediaRecorder;
    try {
      rec = new MediaRecorder(stream, mime ? { mimeType: mime } : undefined);
    } catch {
      stream.getTracks().forEach((t) => t.stop());
      this.handlers.onError("MEDIA_RECORDER_INIT_FAILED");
      return false;
    }

    this.stream = stream;
    this.recorder = rec;
    this.queue = Promise.resolve();
    this.totalBytes = 0;
    this.sentAny = false;
    this.cancelled = false;
    this.handlers.onStream?.(stream);
    this.handlers.onStateChange(true);

    const outMime = rec.mimeType || mime || "audio/webm";
    rec.ondataavailable = (ev) => {
      if (this.cancelled || ev.data.size === 0) return;
      const chunk = ev.data;
      this.queue = this.queue.then(async () => {
        if (this.cancelled) return;
        if (this.totalBytes + chunk.size > this.maxAudioBytes) {
          this.cancelled = true;
          this.handlers.onError("AUDIO_TOO_LARGE");
          if (rec.state !== "inactive") {
            try {
              rec.stop();
            } catch {
              /* ignore */
            }
          }
          return;
        }
        this.totalBytes += chunk.size;
        const b64 = await blobToBase64(chunk);
        if (!this.cancelled && this.client.sendAudioChunk(b64, outMime)) {
          this.sentAny = true;
        }
      });
    };

    rec.onerror = () => {
      this.cancelled = true;
      this.handlers.onError("MEDIA_RECORDER_ERROR");
      this.cleanupStream();
      this.handlers.onStateChange(false);
    };

    rec.onstop = async () => {
      await this.queue;
      this.cleanupStream();
      this.handlers.onStateChange(false);
      if (!this.cancelled && this.sentAny) {
        this.handlers.onSending?.(true);
        this.client.sendAudioEnd();
      }
    };

    rec.start(250);
    return true;
  }

  stop(): void {
    if (this.recorder && this.recorder.state !== "inactive") {
      try {
        this.recorder.stop();
      } catch {
        this.cleanupStream();
        this.handlers.onStateChange(false);
      }
    }
  }

  cancel(): void {
    this.attempt++;
    this.cancelled = true;
    if (this.recorder && this.recorder.state !== "inactive") {
      try {
        this.recorder.stop();
      } catch {
        /* ignore */
      }
    }
    this.cleanupStream();
    this.handlers.onStateChange(false);
  }

  private cleanupStream(): void {
    if (this.stream) {
      this.stream.getTracks().forEach((t) => t.stop());
      this.stream = null;
      this.handlers.onStream?.(null);
    }
    this.recorder = null;
  }
}

export type { BargeAckFrame };
