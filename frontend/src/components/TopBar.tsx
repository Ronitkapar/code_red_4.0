"use client";

import { useMemo, useState } from "react";
import { API_BASE, errorText, postJSON } from "@/lib/api";
import { fmtMs, percentile, useWorkspace } from "@/lib/workspace";
import { cx } from "./ui";

export function TopBar() {
  const ws = useWorkspace();
  const [resetting, setResetting] = useState(false);
  const [note, setNote] = useState<{ ok: boolean; text: string } | null>(null);

  const stats = useMemo(() => {
    const voice = ws.feed.latency.filter((l) => typeof l.total_e2e_ms === "number");
    const e2e = voice.map((l) => l.total_e2e_ms as number);
    const gate1 = ws.feed.latency.map((l) => l.gate1_ms).filter((v): v is number => typeof v === "number");
    return { p50: percentile(e2e, 50), gate1: percentile(gate1, 50), n: e2e.length };
  }, [ws.feed.latency]);

  const reset = async () => {
    setResetting(true);
    setNote(null);
    try {
      const r = await postJSON<{ status: string; elapsed_ms: number; counts: Record<string, number> }>("/api/admin/seed/reset");
      setNote({ ok: true, text: `Demo data reset in ${Math.round(r.elapsed_ms)} ms · ${r.counts.patients} patients` });
    } catch (e) {
      setNote({ ok: false, text: errorText(e) });
    } finally {
      setResetting(false);
      setTimeout(() => setNote(null), 5000);
    }
  };

  const live = ws.feedStatus === "open";
  return (
    <header className="flex flex-wrap items-center gap-x-4 gap-y-2 border-b border-slate-200 bg-white px-4 py-2.5">
      <div className="flex items-center gap-2">
        <div className="grid h-8 w-8 place-items-center rounded-lg bg-teal-600 text-sm font-bold text-white" aria-hidden>
          A
        </div>
        <div className="leading-tight">
          <h1 className="text-base font-semibold text-slate-900">ArogyaDesk AI</h1>
          <p className="text-[11px] text-slate-500">Voice-first hospital receptionist · operations only, never medical advice</p>
        </div>
      </div>

      <nav aria-label="Demo caller" className="flex flex-wrap items-center gap-1 rounded-xl bg-slate-100 p-1">
        {ws.script?.profiles.map((p) => (
          <button
            key={p.id}
            type="button"
            onClick={() => ws.setActiveProfileId(p.id)}
            title={`${p.description} (${p.phone_masked})`}
            className={cx(
              "rounded-lg px-2.5 py-1 text-xs font-medium transition",
              ws.activeProfileId === p.id ? "bg-white text-teal-800 shadow-sm ring-1 ring-teal-200" : "text-slate-600 hover:bg-white/70",
            )}
          >
            <span className="mr-1 text-[10px] text-slate-400">S{p.scene}</span>
            {p.label}
          </button>
        )) ?? <span className="px-2 py-1 text-xs text-slate-500">{ws.scriptError ? "Waiting for backend…" : "Loading callers…"}</span>}
      </nav>

      <div className="ml-auto flex flex-wrap items-center gap-3">
        <div
          className="flex items-center gap-2 rounded-lg border border-slate-200 px-2.5 py-1 text-xs"
          title={`Median over ${stats.n} voice turns in this feed. Gate 1 = deterministic red-flag circuit breaker.`}
        >
          <span className="text-slate-500">p50 e2e</span>
          <span className={cx("font-mono font-semibold", stats.p50 !== null && stats.p50 < 1000 ? "text-emerald-700" : "text-slate-800")}>
            {fmtMs(stats.p50)}
          </span>
          <span className="text-slate-300">|</span>
          <span className="text-slate-500">Gate 1</span>
          <span className="font-mono font-semibold text-slate-800">{fmtMs(stats.gate1)}</span>
        </div>

        <span className="flex items-center gap-1.5 text-xs text-slate-500" title={`Backend ${API_BASE}`}>
          <span className={cx("h-2 w-2 rounded-full", live ? "bg-emerald-500" : ws.feedStatus === "connecting" ? "bg-amber-400" : "bg-red-500")} />
          {live ? "Live feed" : ws.feedStatus === "connecting" ? "Connecting…" : "Backend offline"}
        </span>

        <button
          type="button"
          onClick={reset}
          disabled={resetting}
          className="rounded-lg bg-slate-900 px-3 py-1.5 text-xs font-semibold text-white hover:bg-slate-700 disabled:opacity-60"
        >
          {resetting ? "Resetting…" : "Reset Demo Data"}
        </button>
      </div>
      {note && (
        <p role="status" className={cx("w-full text-right text-xs", note.ok ? "text-emerald-700" : "text-red-600")}>
          {note.text}
        </p>
      )}
    </header>
  );
}
