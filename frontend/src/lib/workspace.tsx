"use client";

// Shared workspace state for all three panes:
//  - the live /ws/supervisor feed (auto-reconnect, HELLO replay) folded into per-session views,
//  - the OPD snapshot (GET /api/admin/opd), refreshed whenever an event says it changed,
//  - demo caller presets (GET /api/admin/demo/script),
//  - the active caller profile, voice session and WhatsApp patient.

import { createContext, useCallback, useContext, useEffect, useMemo, useReducer, useRef, useState } from "react";
import { WS_BASE, getJSON } from "./api";
import type {
  AdminKpis,
  Citation,
  DemoScript,
  Escalation,
  EvalProgress,
  HealthResponse,
  JourneyState,
  LatencyMetric,
  OpdSnapshot,
  SafetyBrief,
  SupEvent,
} from "./types";

export interface TranscriptItem {
  key: string;
  role: "USER" | "AGENT";
  text: string;
  channel: string;
  status?: string; // AGENT: SPEAKING | COMMITTED | INTERRUPTED
  turnId?: string | null;
  droppedChars?: number;
  sttConfidence?: number | null;
  safety?: SafetyBrief | null;
  engine?: string | null;
  guard?: string | null;
  citations?: string[];
  ts: string;
}
export interface ToolCallItem {
  key: string;
  tool: string;
  status: string;
  attempts?: number;
  latency_ms?: number;
  args?: unknown;
  result?: unknown;
  error?: unknown;
  ts: string;
}
export interface SessionView {
  sessionId: string;
  state: JourneyState | null;
  path: JourneyState[];
  transcript: TranscriptItem[];
  toolCalls: ToolCallItem[];
  latency: LatencyMetric | null;
  lastTs: string;
  lastSeq: number;
}
export interface BackfillItem {
  key: string;
  patient_id: string;
  body: string;
  triggered_by_session: string | null;
  ts: string;
}
export interface LatencySample extends LatencyMetric {
  session_id: string | null;
  ts: string;
}

interface FeedState {
  sessions: Record<string, SessionView>;
  escalationAlerts: Record<string, Escalation>; // live alerts by escalation id (status merged from updates)
  backfills: BackfillItem[];
  latency: LatencySample[];
  waVersion: Record<string, number>; // patient_id -> bump counter
  opdTick: number;
  resetEpoch: number;
  lastSeq: number;
  /** Eval suite progress (runs on an isolated DB, so it survives DEMO_RESET / HELLO). */
  evalProgress: EvalProgress | null;
  evalCompletedRunId: string | null;
}

const EMPTY_FEED: FeedState = {
  sessions: {}, escalationAlerts: {}, backfills: [], latency: [], waVersion: {}, opdTick: 0, resetEpoch: 0, lastSeq: 0,
  evalProgress: null, evalCompletedRunId: null,
};

type FeedAction = { kind: "hello"; recent: SupEvent[] } | { kind: "event"; ev: SupEvent };

function ensureSession(s: FeedState, sid: string): SessionView {
  return (
    s.sessions[sid] ?? {
      sessionId: sid, state: null, path: [], transcript: [], toolCalls: [], latency: null, lastTs: "", lastSeq: 0,
    }
  );
}

function num(v: unknown): number | undefined {
  return typeof v === "number" ? v : undefined;
}

function applyEvent(s: FeedState, ev: SupEvent): FeedState {
  if (ev.type === "DEMO_RESET") {
    return {
      ...EMPTY_FEED, resetEpoch: s.resetEpoch + 1, opdTick: s.opdTick + 1, lastSeq: ev.seq,
      evalProgress: s.evalProgress, evalCompletedRunId: s.evalCompletedRunId,
    };
  }
  if (ev.seq && ev.seq <= s.lastSeq) return s; // duplicate (replay overlap)
  const d = (ev.data ?? {}) as Record<string, unknown>;
  const next: FeedState = { ...s, lastSeq: ev.seq || s.lastSeq };
  const sid = ev.session_id;
  const touch = (fn: (v: SessionView) => SessionView) => {
    if (!sid) return;
    const v = ensureSession(next, sid);
    next.sessions = { ...next.sessions, [sid]: { ...fn(v), lastTs: ev.ts, lastSeq: ev.seq } };
  };
  const bumpOpd = () => (next.opdTick = s.opdTick + 1);

  switch (ev.type) {
    case "TRANSCRIPT_TURN": {
      const role = d.role === "AGENT" ? "AGENT" : "USER";
      const item: TranscriptItem = {
        key: `${ev.seq}`,
        role,
        text: String(d.text ?? ""),
        channel: String(d.channel ?? ""),
        status: d.status ? String(d.status) : undefined,
        turnId: (d.turn_id as string | null | undefined) ?? null,
        droppedChars: num(d.dropped_chars),
        sttConfidence: num(d.stt_confidence) ?? null,
        safety: (d.safety as SafetyBrief | null | undefined) ?? null,
        engine: (d.engine as string | null | undefined) ?? null,
        guard: (d.guard as string | null | undefined) ?? null,
        citations: Array.isArray(d.citations) ? (d.citations as string[]).filter(Boolean) : [],
        ts: ev.ts,
      };
      touch((v) => {
        // Voice AGENT turns arrive twice (SPEAKING, then COMMITTED / INTERRUPTED): replace in place.
        if (role === "AGENT" && item.turnId) {
          const i = v.transcript.findIndex((t) => t.role === "AGENT" && t.turnId === item.turnId && t.channel === item.channel);
          if (i >= 0) {
            const prev = v.transcript[i];
            const merged = { ...prev, ...item, key: prev.key, citations: item.citations?.length ? item.citations : prev.citations, engine: item.engine ?? prev.engine };
            const transcript = v.transcript.slice();
            transcript[i] = merged;
            return { ...v, transcript };
          }
        }
        return { ...v, transcript: [...v.transcript, item].slice(-200) };
      });
      break;
    }
    case "TOOL_CALL":
      touch((v) => ({
        ...v,
        toolCalls: [
          ...v.toolCalls,
          {
            key: `${ev.seq}`, tool: String(d.tool ?? "?"), status: String(d.status ?? ""), attempts: num(d.attempts),
            latency_ms: num(d.latency_ms), args: d.args, result: d.result, error: d.error, ts: ev.ts,
          },
        ].slice(-100),
      }));
      break;
    case "STATE_TRANSITION": {
      const from = d.from as JourneyState | undefined;
      const to = d.to as JourneyState;
      touch((v) => {
        const path = v.path.length ? v.path : from ? [from] : [];
        return { ...v, state: to, path: path[path.length - 1] === to ? path : [...path, to] };
      });
      bumpOpd();
      break;
    }
    case "ESCALATION_ALERT": {
      const esc = d as unknown as Escalation;
      if (esc.id) next.escalationAlerts = { ...s.escalationAlerts, [esc.id]: esc };
      touch((v) => ({ ...v, state: "ESCALATED", path: v.path[v.path.length - 1] === "ESCALATED" ? v.path : [...v.path, "ESCALATED"] }));
      bumpOpd();
      break;
    }
    case "ESCALATION_UPDATE": {
      const id = String(d.escalation_id ?? "");
      const prev = s.escalationAlerts[id];
      if (prev) next.escalationAlerts = { ...s.escalationAlerts, [id]: { ...prev, status: String(d.status ?? prev.status) } };
      bumpOpd();
      break;
    }
    case "WHATSAPP_SYNC": {
      const pid = d.patient_id ? String(d.patient_id) : null;
      if (pid) next.waVersion = { ...s.waVersion, [pid]: (s.waVersion[pid] ?? 0) + 1 };
      bumpOpd();
      break;
    }
    case "WAITLIST_BACKFILL":
      next.backfills = [
        {
          key: `${ev.seq}`, patient_id: String(d.patient_id ?? ""), body: String(d.body ?? ""),
          triggered_by_session: (d.triggered_by_session as string | null) ?? sid, ts: ev.ts,
        },
        ...s.backfills,
      ].slice(0, 20);
      bumpOpd();
      break;
    case "LATENCY_METRIC": {
      const m = d as LatencyMetric;
      next.latency = [...s.latency, { ...m, session_id: sid, ts: ev.ts }].slice(-100);
      touch((v) => ({ ...v, latency: m }));
      break;
    }
    case "OPD_UPDATE":
      bumpOpd();
      break;
    case "EVAL_PROGRESS":
      next.evalProgress = { ...(d as unknown as EvalProgress), running: true };
      break;
    case "EVAL_COMPLETED": {
      const runId = String(d.run_id ?? "");
      next.evalCompletedRunId = runId;
      next.evalProgress = s.evalProgress ? { ...s.evalProgress, running: false } : null;
      break;
    }
  }
  return next;
}

function feedReducer(s: FeedState, a: FeedAction): FeedState {
  if (a.kind === "hello") {
    let st: FeedState = {
      ...EMPTY_FEED, resetEpoch: s.resetEpoch, opdTick: s.opdTick + 1,
      evalProgress: s.evalProgress, evalCompletedRunId: s.evalCompletedRunId,
    };
    for (const ev of a.recent) st = ev.type === "DEMO_RESET" ? { ...st, lastSeq: ev.seq } : applyEvent(st, ev);
    return st;
  }
  return applyEvent(s, a.ev);
}

export type FeedStatus = "connecting" | "open" | "closed";

export interface Workspace {
  feed: FeedState;
  feedStatus: FeedStatus;
  opd: OpdSnapshot | null;
  opdError: string | null;
  kpis: AdminKpis | null;
  sarvamSttEnabled: boolean;
  refreshOpd(): void;
  script: DemoScript | null;
  scriptError: string | null;
  activeProfileId: string | null;
  setActiveProfileId(id: string): void;
  voiceSessionId: string | null;
  setVoiceSessionId(id: string | null): void;
  waPatientId: string | null;
  setWaPatientId(id: string | null): void;
  focusSessionId: string | null;
  setFocusSessionId(id: string | null): void;
}

const Ctx = createContext<Workspace | null>(null);

export function useWorkspace(): Workspace {
  const v = useContext(Ctx);
  if (!v) throw new Error("useWorkspace outside WorkspaceProvider");
  return v;
}

export function WorkspaceProvider({ children }: { children: React.ReactNode }) {
  const [feed, dispatch] = useReducer(feedReducer, EMPTY_FEED);
  const [feedStatus, setFeedStatus] = useState<FeedStatus>("connecting");
  const [opd, setOpd] = useState<OpdSnapshot | null>(null);
  const [opdError, setOpdError] = useState<string | null>(null);
  const [kpis, setKpis] = useState<AdminKpis | null>(null);
  const [sarvamSttEnabled, setSarvamSttEnabled] = useState(false);
  const [script, setScript] = useState<DemoScript | null>(null);
  const [scriptError, setScriptError] = useState<string | null>(null);
  const [activeProfileId, setActiveProfileId] = useState<string | null>(null);
  const [voiceSessionId, setVoiceSessionId] = useState<string | null>(null);
  const [waPatientId, setWaPatientId] = useState<string | null>(null);
  const [focusSessionId, setFocusSessionId] = useState<string | null>(null);
  const [manualTick, setManualTick] = useState(0);

  // ---- supervisor feed with reconnect
  useEffect(() => {
    let ws: WebSocket | null = null;
    let stopped = false;
    let retry: ReturnType<typeof setTimeout> | null = null;
    let ping: ReturnType<typeof setInterval> | null = null;
    let attempt = 0;
    const connect = () => {
      setFeedStatus("connecting");
      ws = new WebSocket(`${WS_BASE}/ws/supervisor`);
      ws.onopen = () => {
        attempt = 0;
        setFeedStatus("open");
        ping = setInterval(() => ws?.readyState === WebSocket.OPEN && ws.send('{"type":"ping"}'), 20000);
      };
      ws.onmessage = (m) => {
        let msg: { type: string; recent?: SupEvent[] } & Partial<SupEvent>;
        try {
          msg = JSON.parse(String(m.data));
        } catch {
          return;
        }
        if (msg.type === "HELLO") dispatch({ kind: "hello", recent: msg.recent ?? [] });
        else if (msg.type !== "pong") dispatch({ kind: "event", ev: msg as SupEvent });
      };
      ws.onclose = () => {
        if (ping) clearInterval(ping);
        if (stopped) return;
        setFeedStatus("closed");
        attempt += 1;
        retry = setTimeout(connect, Math.min(1000 * attempt, 5000));
      };
    };
    connect();
    return () => {
      stopped = true;
      if (retry) clearTimeout(retry);
      if (ping) clearInterval(ping);
      ws?.close();
    };
  }, []);

  // ---- demo script (retry until the backend is up)
  useEffect(() => {
    let cancelled = false;
    let t: ReturnType<typeof setTimeout> | null = null;
    const load = () =>
      getJSON<DemoScript>("/api/admin/demo/script")
        .then((s) => {
          if (cancelled) return;
          setScript(s);
          setScriptError(null);
          setActiveProfileId((cur) => cur ?? s.profiles[0]?.id ?? null);
        })
        .catch((e: Error) => {
          if (cancelled) return;
          setScriptError(e.message);
          t = setTimeout(load, 3000);
        });
    load();
    return () => {
      cancelled = true;
      if (t) clearTimeout(t);
    };
  }, []);

  // ---- backend health / STT capability (retry until backend is up)
  useEffect(() => {
    let cancelled = false;
    let t: ReturnType<typeof setTimeout> | null = null;
    const loadHealth = () =>
      getJSON<HealthResponse>("/health")
        .then((h) => {
          if (!cancelled) setSarvamSttEnabled(!!h.sarvam_stt_enabled);
        })
        .catch(() => {
          if (!cancelled) t = setTimeout(loadHealth, 3000);
        });
    loadHealth();
    return () => {
      cancelled = true;
      if (t) clearTimeout(t);
    };
  }, []);

  // ---- OPD snapshot + KPIs: refetch (debounced) whenever the feed says something changed
  const inflight = useRef(false);
  const again = useRef(false);
  const fetchOpd = useCallback(() => {
    if (inflight.current) {
      again.current = true;
      return;
    }
    inflight.current = true;
    Promise.allSettled([getJSON<OpdSnapshot>("/api/admin/opd"), getJSON<AdminKpis>("/api/admin/kpis")])
      .then(([opdRes, kpiRes]) => {
        if (opdRes.status === "fulfilled") {
          setOpd(opdRes.value);
          setOpdError(null);
        } else {
          setOpdError((opdRes.reason as Error)?.message ?? "OPD fetch failed");
        }
        if (kpiRes.status === "fulfilled") {
          setKpis(kpiRes.value);
        }
      })
      .finally(() => {
        inflight.current = false;
        if (again.current) {
          again.current = false;
          fetchOpd();
        }
      });
  }, []);
  useEffect(() => {
    const t = setTimeout(fetchOpd, 60);
    return () => clearTimeout(t);
  }, [feed.opdTick, manualTick, feedStatus, fetchOpd]);

  // ---- demo reset clears per-pane selections
  useEffect(() => {
    if (feed.resetEpoch === 0) return;
    setVoiceSessionId(null);
    setWaPatientId(null);
    setFocusSessionId(null);
  }, [feed.resetEpoch]);

  const value = useMemo<Workspace>(
    () => ({
      feed, feedStatus, opd, opdError, kpis, sarvamSttEnabled, refreshOpd: () => setManualTick((n) => n + 1),
      script, scriptError, activeProfileId, setActiveProfileId, voiceSessionId, setVoiceSessionId,
      waPatientId, setWaPatientId, focusSessionId, setFocusSessionId,
    }),
    [feed, feedStatus, opd, opdError, kpis, sarvamSttEnabled, script, scriptError, activeProfileId, voiceSessionId, waPatientId, focusSessionId],
  );
  return <Ctx.Provider value={value}>{children}</Ctx.Provider>;
}

// ------------------------------------------------------------------ small shared helpers
export function percentile(values: number[], p: number): number | null {
  if (!values.length) return null;
  const s = [...values].sort((a, b) => a - b);
  const idx = Math.min(s.length - 1, Math.max(0, Math.ceil((p / 100) * s.length) - 1));
  return s[idx];
}

export function fmtMs(v: number | null | undefined): string {
  if (v === null || v === undefined || Number.isNaN(v)) return "—";
  return v < 10 ? `${v.toFixed(2)} ms` : `${Math.round(v)} ms`;
}

export function latencyTotalMs(m: LatencyMetric | null | undefined): number | null {
  if (!m) return null;
  const v = m.total_e2e_ms ?? m.total_ms ?? m.pipeline_ms;
  return typeof v === "number" && !Number.isNaN(v) ? v : null;
}

export function latencyTone(ms: number | null | undefined): "slate" | "green" | "amber" | "red" {
  if (ms === null || ms === undefined || Number.isNaN(ms)) return "slate";
  if (ms < 1000) return "green";
  if (ms <= 1500) return "amber";
  return "red";
}

export function latestLatency(feed: FeedState, sessionId?: string | null): LatencyMetric | null {
  if (sessionId && feed.sessions[sessionId]?.latency) {
    return feed.sessions[sessionId].latency;
  }
  return feed.latency.length ? feed.latency[feed.latency.length - 1] : null;
}

export function fmtTime(iso: string | null | undefined): string {
  if (!iso) return "";
  const m = /T(\d{2}):(\d{2})/.exec(iso);
  if (!m) return iso;
  let h = Number(m[1]);
  const ap = h >= 12 ? "PM" : "AM";
  h = h % 12 || 12;
  return `${h}:${m[2]} ${ap}`;
}

export type { Citation };
