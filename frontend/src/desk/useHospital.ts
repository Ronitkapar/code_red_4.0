import { useEffect, useState, useCallback, useRef } from "react";
import { WS_BASE } from "@/lib/api";
import type { DemoScript, HealthResponse, OpdSnapshot, SupEvent, EvalProgress } from "@/lib/types";
import { useResource } from "./common";

export function useHospital() {
  const [connected, setConnected] = useState(false);
  const [events, setEvents] = useState<SupEvent[]>([]);
  const [revision, setRevision] = useState(0);
  const [connection, setConnection] = useState(0);
  const [epoch, setEpoch] = useState(0);
  const [progress, setProgress] = useState<EvalProgress>();
  const [finished, setFinished] = useState(0);
  const pending = useRef<ReturnType<typeof setTimeout> | null>(null);
  const refresh = useCallback(() => {
    if (pending.current) return;
    pending.current = setTimeout(() => {
      pending.current = null;
      setRevision((r) => r + 1);
    }, 120);
  }, []);
  const reset = useCallback(() => {
    setEvents([]);
    setEpoch((e) => e + 1);
    refresh();
  }, [refresh]);
  const retry = useCallback(() => {
    setConnection((n) => n + 1);
    refresh();
  }, [refresh]);
  useEffect(() => {
    let active = true;
    let ws: WebSocket;
    let timer: ReturnType<typeof setTimeout>;
    let failures = 0;
    let lastReset = "";
    function connect() {
      ws = new WebSocket(WS_BASE + "/ws/supervisor");
      ws.onmessage = (message) => {
        if (!active) return;
        const event = JSON.parse(message.data);
        switch (event.type) {
          case "HELLO": {
            const last = (event.recent as SupEvent[]).findLast((e) => e.type === "DEMO_RESET");
            if (last && last.ts !== lastReset) {
              lastReset = last.ts;
              reset();
            }
            setEvents(event.recent);
            setConnected(true);
            failures = 0;
            retry();
            break;
          }
          case "DEMO_RESET":
            lastReset = event.ts;
            reset();
            break;
          case "EVAL_PROGRESS":
            setProgress(event.data);
            break;
          case "EVAL_COMPLETED":
            setProgress(undefined);
            setFinished((n) => n + 1);
            break;
          case "pong":
            break;
          default:
            setEvents((old) => [...old.slice(-249), event]);
            refresh();
        }
      };
      ws.onclose = () => {
        if (!active) return;
        setConnected(false);
        setProgress(undefined);
        timer = setTimeout(connect, Math.min(1000 * 2 ** failures++, 10000));
      };
    }
    connect();
    const update = () => {
      if (!document.hidden) retry();
    };
    document.addEventListener("visibilitychange", update);
    const poll = setInterval(() => {
      if (ws.readyState === WebSocket.OPEN) ws.send("ping");
      else update();
    }, 15000);
    return () => {
      active = false;
      document.removeEventListener("visibilitychange", update);
      clearInterval(poll);
      clearTimeout(timer);
      if (pending.current) clearTimeout(pending.current);
      pending.current = null;
      ws.close();
    };
  }, [refresh, reset, retry]);

  const script = useResource<DemoScript>("/api/admin/demo/script", connection);
  const health = useResource<HealthResponse>("/health", connection);
  const snapshot = useResource<OpdSnapshot>("/api/admin/opd", revision);
  const opd = snapshot.data;
  const error = script.error || health.error || snapshot.error;
  return {
    connected,
    opd,
    error,
    retry,
    refresh,
    reset,
    revision,
    epoch,
    events,
    progress,
    finished,
    profiles: script.data?.profiles ?? [],
    health: health.data,
  };
}
export type Hospital = ReturnType<typeof useHospital>;
