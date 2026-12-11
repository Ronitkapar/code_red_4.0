// Browser speech helpers: Web Speech recognition (Chrome/Edge) + a female hi-IN / en-IN voice picker.
// The default demo path needs no API keys: the server sends `tts_cue`s and we speak them here.

interface RecognitionAlternative {
  transcript: string;
  confidence: number;
}
interface RecognitionResult {
  isFinal: boolean;
  length: number;
  [i: number]: RecognitionAlternative;
}
interface RecognitionEvent {
  resultIndex: number;
  results: { length: number; [i: number]: RecognitionResult };
}
interface Recognition {
  lang: string;
  continuous: boolean;
  interimResults: boolean;
  maxAlternatives: number;
  onresult: ((e: RecognitionEvent) => void) | null;
  onerror: ((e: { error: string }) => void) | null;
  onend: (() => void) | null;
  start(): void;
  stop(): void;
  abort(): void;
}
type RecognitionCtor = new () => Recognition;

function recognitionCtor(): RecognitionCtor | null {
  if (typeof window === "undefined") return null;
  const w = window as unknown as { SpeechRecognition?: RecognitionCtor; webkitSpeechRecognition?: RecognitionCtor };
  return w.SpeechRecognition ?? w.webkitSpeechRecognition ?? null;
}

export function speechRecognitionSupported(): boolean {
  return recognitionCtor() !== null;
}

export function speechSynthesisSupported(): boolean {
  return typeof window !== "undefined" && "speechSynthesis" in window && "SpeechSynthesisUtterance" in window;
}

/** Map a backend language code (en | hi | hinglish) to a BCP-47 tag. Hinglish is recognised best as hi-IN. */
export function bcp47(lang: string | null | undefined): string {
  return (lang ?? "").toLowerCase() === "en" ? "en-IN" : "hi-IN";
}

export interface MicHandlers {
  onInterim(text: string): void;
  onFinal(text: string, confidence: number, sttMs: number): void;
  onError(code: string): void;
  onStateChange(listening: boolean): void;
}

/**
 * Continuous recognition that restarts itself (Chrome stops after silence).
 * `sttMs` = time from the last interim result to the final one, i.e. the recogniser's finalisation delay.
 */
export class MicRecognizer {
  private rec: Recognition | null = null;
  private wanted = false;
  private lastInterimAt = 0;

  constructor(private handlers: MicHandlers) {}

  get supported(): boolean {
    return recognitionCtor() !== null;
  }

  start(lang: string): void {
    const Ctor = recognitionCtor();
    if (!Ctor) {
      this.handlers.onError("SPEECH_RECOGNITION_UNSUPPORTED");
      return;
    }
    this.stop();
    const rec = new Ctor();
    rec.lang = lang;
    rec.continuous = true;
    rec.interimResults = true;
    rec.maxAlternatives = 1;
    rec.onresult = (e) => {
      for (let i = e.resultIndex; i < e.results.length; i++) {
        const r = e.results[i];
        const alt = r[0];
        if (!alt) continue;
        if (r.isFinal) {
          const now = performance.now();
          const stt = this.lastInterimAt ? Math.max(0, now - this.lastInterimAt) : 0;
          this.lastInterimAt = 0;
          const text = alt.transcript.trim();
          // Chrome reports 0 confidence for some final results; treat that as "unknown" (1.0).
          if (text) this.handlers.onFinal(text, alt.confidence > 0 ? alt.confidence : 1, Math.round(stt));
        } else {
          this.lastInterimAt = performance.now();
          this.handlers.onInterim(alt.transcript);
        }
      }
    };
    rec.onerror = (e) => {
      if (e.error === "no-speech" || e.error === "aborted") return;
      if (e.error === "not-allowed" || e.error === "service-not-allowed") this.wanted = false;
      this.handlers.onError(e.error);
    };
    rec.onend = () => {
      if (this.wanted && this.rec === rec) {
        try {
          rec.start();
          return;
        } catch {
          /* fall through */
        }
      }
      if (this.rec === rec) {
        this.rec = null;
        this.handlers.onStateChange(false);
      }
    };
    this.rec = rec;
    this.wanted = true;
    try {
      rec.start();
      this.handlers.onStateChange(true);
    } catch {
      this.handlers.onError("MIC_START_FAILED");
    }
  }

  stop(): void {
    this.wanted = false;
    const rec = this.rec;
    this.rec = null;
    if (rec) {
      rec.onend = null;
      try {
        rec.abort();
      } catch {
        /* ignore */
      }
      this.handlers.onStateChange(false);
    }
  }
}

const FEMALE_HINTS = ["female", "woman", "lekha", "swara", "kalpana", "veena", "heera", "neerja", "aditi", "raveena", "google हिन्दी", "zira", "samantha"];

/** Best-effort female voice for the language; falls back to any voice for that language, then the default. */
export function pickVoice(lang: string): SpeechSynthesisVoice | null {
  if (!speechSynthesisSupported()) return null;
  const voices = window.speechSynthesis.getVoices();
  if (!voices.length) return null;
  const base = lang.slice(0, 2).toLowerCase();
  const exact = voices.filter((v) => v.lang.replace("_", "-").toLowerCase() === lang.toLowerCase());
  const sameBase = voices.filter((v) => v.lang.toLowerCase().startsWith(base));
  const pool = exact.length ? exact : sameBase;
  const female = pool.find((v) => FEMALE_HINTS.some((h) => v.name.toLowerCase().includes(h)));
  return female ?? pool[0] ?? null;
}

/** Chrome loads voices asynchronously; touch the list early so the first reply gets the right voice. */
export function primeVoices(): void {
  if (!speechSynthesisSupported()) return;
  window.speechSynthesis.getVoices();
  window.speechSynthesis.addEventListener?.("voiceschanged", () => window.speechSynthesis.getVoices(), { once: true });
}
