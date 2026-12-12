"use client";

import { useEffect, useMemo, useRef, useState } from "react";
import { useWorkspace } from "@/lib/workspace";
import { EvalSuiteTab } from "./EvalSuiteTab";
import { LiveSupervisionTab } from "./LiveSupervisionTab";
import { OpdCommandTab } from "./OpdCommandTab";
import { WhatsAppPane } from "./WhatsAppPane";
import { cx } from "./ui";

const TABS = [
  { id: "live", label: "Live Supervision" },
  { id: "whatsapp", label: "WhatsApp" },
  { id: "opd", label: "OPD Operations" },
  { id: "eval", label: "Evaluation Suite" },
] as const;
type TabId = (typeof TABS)[number]["id"];

export function SupervisorPane() {
  const ws = useWorkspace();
  const [tab, setTab] = useState<TabId>("live");
  const [waUnread, setWaUnread] = useState(0);
  const [waNotice, setWaNotice] = useState(false);

  const openEscList = useMemo(
    () => (ws.opd?.escalations ?? []).filter((e) => e.status === "OPEN"),
    [ws.opd?.escalations],
  );
  const openEsc = openEscList.length;
  const backfills = ws.feed.backfills.length;
  const evalRun = ws.feed.evalProgress?.running ? ws.feed.evalProgress : null;

  const waTotal = useMemo(
    () => Object.values(ws.feed.waVersion).reduce((sum, n) => sum + n, 0),
    [ws.feed.waVersion],
  );
  const prevWaTotal = useRef(waTotal);

  useEffect(() => {
    if (waTotal > prevWaTotal.current) {
      const diff = waTotal - prevWaTotal.current;
      if (tab !== "whatsapp") {
        setWaUnread((u) => u + diff);
        setWaNotice(true);
      }
    }
    prevWaTotal.current = waTotal;
  }, [waTotal, tab]);

  useEffect(() => {
    if (tab === "whatsapp") {
      setWaUnread(0);
      setWaNotice(false);
    }
  }, [tab]);

  useEffect(() => {
    if (ws.feed.resetEpoch > 0) {
      setWaUnread(0);
      setWaNotice(false);
    }
  }, [ws.feed.resetEpoch]);

  return (
    <section className="flex min-h-0 flex-col overflow-hidden rounded-2xl border border-[#DDE6E1] bg-white shadow-sm">
      <header className="flex flex-wrap items-center justify-between gap-3 border-b border-[#DDE6E1] px-5 py-3.5">
        <h2 className="text-base font-semibold text-[#0D1F1B]">Hospital Operations Console</h2>

        <div role="tablist" aria-label="Console views" className="inline-flex flex-wrap gap-1 rounded-xl bg-[#EEF3F0] p-1">
          {TABS.map((t) => {
            const active = tab === t.id;
            return (
              <button
                key={t.id}
                role="tab"
                type="button"
                aria-selected={active}
                onClick={() => setTab(t.id)}
                className={cx(
                  "inline-flex h-10 cursor-pointer items-center gap-2 rounded-lg px-3.5 text-sm font-semibold whitespace-nowrap transition-colors duration-200 ease-[cubic-bezier(0.22,1,0.36,1)]",
                  active
                    ? "bg-white text-[#0D1F1B] shadow-sm ring-1 ring-[#DDE6E1]"
                    : "text-[#4B615A] hover:bg-white/60 hover:text-[#0D1F1B]",
                )}
              >
                <span>{t.label}</span>
                {t.id === "live" && openEsc > 0 && (
                  <span className="rounded-full bg-red-600 px-2 py-0.5 text-sm font-bold text-white tabular-nums">
                    {openEsc}
                  </span>
                )}
                {t.id === "whatsapp" && waUnread > 0 && tab !== "whatsapp" && (
                  <span className="rounded-full bg-[#0F766E] px-2 py-0.5 text-sm font-bold text-white tabular-nums">
                    {waUnread}
                  </span>
                )}
                {t.id === "opd" && backfills > 0 && tab !== "opd" && (
                  <span className="rounded-full bg-emerald-600 px-2 py-0.5 text-sm font-bold text-white tabular-nums">
                    {backfills}
                  </span>
                )}
                {t.id === "eval" && evalRun && (
                  <span className="rounded-full bg-[#0F766E] px-2 py-0.5 text-sm font-bold text-white tabular-nums">
                    {evalRun.done}/{evalRun.total}
                  </span>
                )}
              </button>
            );
          })}
        </div>
      </header>

      {/* Pinned urgent escalation banner visible across all tabs */}
      {openEsc > 0 && tab !== "live" && (
        <div
          role="alert"
          className="flex flex-wrap items-center justify-between gap-3 border-b border-red-200 bg-red-50 px-5 py-3 text-sm text-red-900"
        >
          <span className="font-semibold">
            {openEsc} urgent escalation{openEsc > 1 ? "s" : ""} waiting for nurse takeover
            {openEscList[0]?.reason ? `: ${openEscList[0].reason}` : ""}
          </span>
          <button
            type="button"
            onClick={() => setTab("live")}
            className="h-9 cursor-pointer rounded-lg bg-red-600 px-3.5 text-sm font-semibold text-white transition-colors duration-200 hover:bg-red-700"
          >
            Open &amp; Take Over
          </button>
        </div>
      )}

      {/* WhatsApp message arrival notice when viewing another tab */}
      {waNotice && tab !== "whatsapp" && (
        <div
          role="status"
          className="flex flex-wrap items-center justify-between gap-3 border-b border-emerald-200 bg-emerald-50 px-5 py-2.5 text-sm text-emerald-950"
        >
          <span className="font-medium">New WhatsApp update delivered to patient</span>
          <div className="flex items-center gap-3">
            <button
              type="button"
              onClick={() => setTab("whatsapp")}
              className="cursor-pointer font-semibold text-[#0F766E] hover:text-[#0B2922]"
            >
              View message
            </button>
            <button
              type="button"
              onClick={() => setWaNotice(false)}
              className="cursor-pointer text-[#4B615A] hover:text-[#0D1F1B]"
              aria-label="Dismiss notification"
            >
              Dismiss
            </button>
          </div>
        </div>
      )}

      <div className="console-scroll min-h-0 flex-1 overflow-y-auto">
        {tab === "live" && <LiveSupervisionTab />}
        {tab === "whatsapp" && <WhatsAppPane />}
        {tab === "opd" && <OpdCommandTab />}
        {tab === "eval" && <EvalSuiteTab />}
      </div>
    </section>
  );
}
