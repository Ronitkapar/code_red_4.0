"use client";

import Link from "next/link";
import { useState } from "react";
import { errorText, postJSON } from "@/lib/api";
import { fmtMs, latencyTone, latencyTotalMs, latestLatency, percentile, useWorkspace } from "@/lib/workspace";
import { Pill, cx } from "./ui";

export function TopBar() {
  const ws = useWorkspace();
  const [resetting, setResetting] = useState(false);
  const [note, setNote] = useState<{ ok: boolean; text: string } | null>(null);

  const reset = async () => {
    setResetting(true);
    setNote(null);
    try {
      await postJSON<{ status: string; elapsed_ms: number; counts: Record<string, number> }>("/api/admin/seed/reset");
      setNote({ ok: true, text: "Demo data reset" });
    } catch (e) {
      setNote({ ok: false, text: errorText(e) });
    } finally {
      setResetting(false);
      setTimeout(() => setNote(null), 4000);
    }
  };

  return (
    <header className="flex min-h-16 flex-wrap items-center gap-4 border-b border-[#DDE6E1] bg-white px-5 py-2.5">
      <div className="flex items-center gap-4">
        <Link href="/" className="flex items-center gap-2.5 whitespace-nowrap">
          <svg viewBox="0 0 32 32" fill="none" aria-hidden="true" className="h-8 w-8 shrink-0">
            <rect width="32" height="32" rx="9" fill="#0B2922" />
            <path
              d="M8.5 16.5H11.5L13.5 11.5L16.2 21L18.8 14L20.6 16.5H23.5"
              stroke="#FFFFFF"
              strokeWidth="2.2"
              strokeLinecap="round"
              strokeLinejoin="round"
            />
          </svg>
          <span className="font-display text-xl font-bold tracking-tight text-[#0D1F1B]">ArogyaDesk</span>
        </Link>
        <Link
          href="/"
          className="text-sm font-medium text-[#4B615A] transition-colors duration-200 hover:text-[#0D1F1B]"
        >
          Overview
        </Link>
      </div>

      <nav
        aria-label="Caller profile"
        className="flex flex-1 items-center gap-1 overflow-x-auto rounded-xl bg-[#EEF3F0] p-1 lg:flex-initial"
      >
        {ws.script?.profiles.map((p) => {
          const active = ws.activeProfileId === p.id;
          return (
            <button
              key={p.id}
              type="button"
              onClick={() => ws.setActiveProfileId(p.id)}
              title={`${p.description} (${p.phone_masked})`}
              className={cx(
                "cursor-pointer rounded-lg px-3.5 py-2 text-sm font-medium whitespace-nowrap transition-colors duration-200 ease-[cubic-bezier(0.22,1,0.36,1)]",
                active
                  ? "bg-white text-[#0D1F1B] shadow-sm ring-1 ring-[#DDE6E1]"
                  : "text-[#4B615A] hover:bg-white/60 hover:text-[#0D1F1B]",
              )}
            >
              {p.label}
            </button>
          );
        }) ?? (
          <span className="px-3 py-2 text-sm text-[#4B615A]">
            {ws.scriptError ? "Waiting for backend..." : "Loading callers..."}
          </span>
        )}
      </nav>

      <div className="ml-auto flex items-center gap-3">
        {(() => {
          const latest = latestLatency(ws.feed, ws.focusSessionId ?? ws.voiceSessionId);
          const total = latencyTotalMs(latest);
          const totals = ws.feed.latency
            .map((m) => latencyTotalMs(m))
            .filter((v): v is number => v !== null);
          const p95 = percentile(totals, 95);
          const tone = latencyTone(p95 ?? total);
          return (
            <Pill
              tone={tone}
              title="Live end-to-end latency vs 1,500 ms p95 budget"
            >
              <span className="tabular-nums">
                Latency: {fmtMs(total)}
                {p95 !== null ? ` (p95 ${fmtMs(p95)})` : ""}
              </span>
            </Pill>
          );
        })()}

        {ws.feedStatus !== "open" && (
          <span
            className={cx(
              "text-sm font-medium",
              ws.feedStatus === "connecting" ? "text-amber-700" : "text-red-700",
            )}
          >
            {ws.feedStatus === "connecting" ? "Connecting..." : "Backend offline"}
          </span>
        )}

        {note && (
          <span
            role="status"
            className={cx("text-sm font-medium", note.ok ? "text-emerald-700" : "text-red-600")}
          >
            {note.text}
          </span>
        )}

        <button
          type="button"
          onClick={reset}
          disabled={resetting}
          className="h-10 cursor-pointer rounded-xl bg-[#0B2922] px-4 text-sm font-semibold text-white transition-colors duration-200 hover:bg-[#143F35] disabled:cursor-not-allowed disabled:opacity-60"
        >
          {resetting ? "Resetting..." : "Reset Demo"}
        </button>
      </div>
    </header>
  );
}
