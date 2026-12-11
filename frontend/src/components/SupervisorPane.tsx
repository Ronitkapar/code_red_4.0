"use client";

import { useState } from "react";
import { useWorkspace } from "@/lib/workspace";
import { EvalSuiteTab } from "./EvalSuiteTab";
import { LiveSupervisionTab } from "./LiveSupervisionTab";
import { OpdCommandTab } from "./OpdCommandTab";
import { PaneShell, cx } from "./ui";

const TABS = [
  { id: "live", label: "Live Supervision" },
  { id: "opd", label: "OPD Flow & Leakage Shield" },
  { id: "eval", label: "Eval Suite" },
] as const;
type TabId = (typeof TABS)[number]["id"];

export function SupervisorPane() {
  const ws = useWorkspace();
  const [tab, setTab] = useState<TabId>("live");
  const openEsc = (ws.opd?.escalations ?? []).filter((e) => e.status === "OPEN").length;
  const backfills = ws.feed.backfills.length;
  const evalRun = ws.feed.evalProgress?.running ? ws.feed.evalProgress : null;

  return (
    <PaneShell title="Supervisor & OPD Command Console" subtitle="PII-masked live feed · every action audit-logged">
      <div role="tablist" aria-label="Console views" className="flex gap-1 border-b border-slate-100 px-3 pt-2">
        {TABS.map((t) => (
          <button
            key={t.id}
            role="tab"
            type="button"
            aria-selected={tab === t.id}
            onClick={() => setTab(t.id)}
            className={cx(
              "relative rounded-t-lg px-3 py-1.5 text-xs font-medium",
              tab === t.id ? "bg-teal-50 text-teal-800 ring-1 ring-teal-200" : "text-slate-500 hover:text-slate-800",
            )}
          >
            {t.label}
            {t.id === "live" && openEsc > 0 && (
              <span className="ml-1.5 rounded-full bg-red-600 px-1.5 text-[10px] font-bold text-white">{openEsc}</span>
            )}
            {t.id === "eval" && evalRun && (
              <span className="ml-1.5 rounded-full bg-teal-600 px-1.5 font-mono text-[10px] font-bold text-white">
                {evalRun.done}/{evalRun.total}
              </span>
            )}
            {t.id === "opd" && backfills > 0 && tab !== "opd" && (
              <span className="ml-1.5 rounded-full bg-emerald-600 px-1.5 text-[10px] font-bold text-white">{backfills}</span>
            )}
          </button>
        ))}
      </div>
      <div className="min-h-0 flex-1 overflow-y-auto">
        {tab === "live" && <LiveSupervisionTab />}
        {tab === "opd" && <OpdCommandTab />}
        {tab === "eval" && <EvalSuiteTab />}
      </div>
    </PaneShell>
  );
}
