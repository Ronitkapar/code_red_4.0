// Client for /ws/voice/{session_id} (Stage 4 protocol).
//
// Playback: `tts_cue` sentences are spoken with speechSynthesis (boundary events tell us exactly how much
// was said), `tts_chunk` WAV sentences play through <audio>. When the tab is muted or speech synthesis is
// missing, a timer plays each cue for its `duration_ms`, so commit/barge-in timing still works silently.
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

  connect(sessionId: string, callerPhone: string | null, language: string | null): void {
    if (!SESSION_RE.test(sessionId)) throw new Error("bad session id");
    this.close();
    this.setStatus("connecting");
    const ws = new WebSocket(`${WS_BASE}/ws/voice/${encodeURIComponent(sessionId)}`);
    this.ws = ws;
    ws.onopen = () => {
      // Caller ID travels in a frame, never in the URL (keeps raw numbers out of access logs).
      this.send({ type: "start", caller_phone: callerPhone, language });
      this.pingTimer = setInterval(() => this.send({ type: "ping" }), 20000);
    };
    ws.onmessage = (ev) => {
      if (typeof ev.data !== "string") return;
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

    if (this.muted) return this.playTimer(cue, done);
    if (cue.audioB64) return this.playAudio(cue, gen, done);
    if (speechSynthesisSupported()) return this.playSpeech(cue, gen, t, done);
    this.playTimer(cue, done);
  }

  private playTimer(cue: Cue, done: () => void): void {
    this.timer = setTimeout(done, cue.durationMs);
  }

  private playAudio(cue: Cue, gen: number, done: () => void): void {
    const audio = new Audio(`data:${cue.mime ?? "audio/wav"};base64,${cue.audioB64}`);
    this.audio = audio;
    audio.onended = done;
    audio.onerror = () => gen === this.gen && this.playTimer(cue, done);
    audio.play().catch(() => gen === this.gen && this.playTimer(cue, done)); // autoplay blocked -> silent timing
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
    if (this.audio) {
      this.audio.onended = null;
      this.audio.pause();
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

export type { BargeAckFrame };
