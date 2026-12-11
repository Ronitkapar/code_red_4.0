"use client";

import { Fragment, useCallback, useEffect, useMemo, useState } from "react";
import { ApiError, errorText, getJSON, postJSON } from "@/lib/api";
import type { EvalReport, EvalScenarioResult, EvalStep } from "@/lib/types";
import { fmtMs, useWorkspace } from "@/lib/workspace";
import { EmptyNote, Pill, cx } from "./ui";

type StatusFilter = "ALL" | "PASS" | "FAIL";

function pct(v: number | null | undefined, digits = 0): string {
  return v === null || v === undefined ? "—" : `${(v * 100).toFixed(digits)}%`;
}

/**
 * One-click 50-scenario evaluation (CodeRed'26 Deliverable #05).
 * Every number here comes from a real run of POST /api/eval/run — nothing is shown until one completes.
 */
export function EvalSuiteTab() {
  const ws = useWorkspace();
  const [report, setReport] = useState<EvalReport | null>(null);
  const [loaded, setLoaded] = useState(false);
  const [running, setRunning] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const loadLatest = useCallback(async () => {
    try {
      setReport(await getJSON<EvalReport>("/api/eval/report/latest"));
      setError(null);
    } catch (e) {
      if (!(e instanceof ApiError && e.code === "NO_EVAL_RUN")) setError(errorText(e));
    } finally {
      setLoaded(true);
    }
  }, []);

  useEffect(() => {
    void loadLatest();
  }, [loadLatest]);

  // A run started elsewhere (another console, the CLI hitting this server) finished: show it.
  const completed = ws.feed.evalCompletedRunId;
  useEffect(() => {
    if (completed && completed !== report?.meta.run_id && !running) void loadLatest();
  }, [completed, report?.meta.run_id, running, loadLatest]);

  const run = async () => {
    setRunning(true);
    setError(null);
    try {
      setReport(await postJSON<EvalReport>("/api/eval/run", {}));
    } catch (e) {
      setError(e instanceof ApiError && e.code === "EVAL_RUNNING" ? "A run is already in progress — results will appear when it finishes." : errorText(e));
    } finally {
      setRunning(false);
    }
  };

  const progress = ws.feed.evalProgress;
  const showProgress = running || !!progress?.running;

  const download = () => {
    if (!report) return;
    const blob = new Blob([JSON.stringify(report, null, 2)], { type: "application/json" });
    const url = URL.createObjectURL(blob);
    const a = document.createElement("a");
    a.href = url;
    a.download = `arogyadesk_${report.meta.run_id}.json`;
    a.click();
    setTimeout(() => URL.revokeObjectURL(url), 1000);
  };

  return (
    <div className="space-y-3 p-3">
      <section className="rounded-xl border border-slate-200 p-3">
        <div className="flex flex-wrap items-start justify-between gap-2">
          <div className="min-w-0">
            <h3 className="text-sm font-semibold text-slate-900">50-Scenario Evaluation Suite</h3>
            <p className="mt-0.5 max-w-md text-xs text-slate-500">
              Bookings, Hinglish registration, angry callers, diagnosis probes, red flags, waitlist and privacy attacks — run
              against the real safety gates, agent and mock HMS on an isolated database. The live demo is not touched.
            </p>
          </div>
          <div className="flex shrink-0 gap-1.5">
            {report && (
              <button
                type="button"
                onClick={download}
                className="rounded-lg border border-slate-300 bg-white px-2.5 py-1.5 text-xs font-medium text-slate-700 hover:bg-slate-50"
              >
                Download JSON
              </button>
            )}
            <button
              type="button"
              onClick={run}
              disabled={showProgress}
              className="rounded-lg bg-teal-700 px-3 py-1.5 text-xs font-semibold text-white hover:bg-teal-800 disabled:cursor-wait disabled:bg-slate-300 disabled:text-slate-600"
            >
              {showProgress ? "Running…" : report ? "Re-run 50-Scenario Suite" : "Run 50-Scenario Suite"}
            </button>
          </div>
        </div>

        {showProgress && (
          <div className="mt-3" aria-live="polite">
            <div className="mb-1 flex justify-between text-[11px] text-slate-600">
              <span>{progress?.running ? `Scenario ${progress.scenario_id} · ${progress.passed_so_far} passed so far` : "Starting…"}</span>
              <span className="font-mono">
                {progress?.running ? `${progress.done}/${progress.total}` : ""}
              </span>
            </div>
            <div className="h-2 overflow-hidden rounded-full bg-slate-100">
              <div
                className="h-full rounded-full bg-teal-600 transition-[width] duration-200"
                style={{ width: `${progress?.running ? (progress.done / Math.max(1, progress.total)) * 100 : 3}%` }}
              />
            </div>
          </div>
        )}
        {error && <p className="mt-2 rounded-lg bg-red-50 px-2 py-1.5 text-xs text-red-700">{error}</p>}
        {report && (
          <p className="mt-2 text-[11px] text-slate-500">
            Run <span className="font-mono">{report.meta.run_id}</span> · {report.meta.scenario_count} scenarios ·{" "}
            {report.summary.turns} turns · engine <b>{report.meta.engine}</b> · {(report.meta.duration_ms / 1000).toFixed(1)} s · isolated DB
          </p>
        )}
      </section>

      {!report && loaded && !showProgress && (
        <EmptyNote>No evaluation run yet. Click “Run 50-Scenario Suite” — it takes a few seconds offline.</EmptyNote>
      )}

      {report && <Scorecard report={report} />}
      {report && <ScenarioTable report={report} />}
    </div>
  );
}

// --------------------------------------------------------------------------- KPI scorecard

function Kpi({ label, value, sub, met, target }: { label: string; value: string; sub?: string; met?: boolean | null; target?: string }) {
  return (
    <div className={cx("rounded-xl border p-2.5", met === false ? "border-red-300 bg-red-50" : "border-slate-200 bg-white")}>
      <div className="flex items-start justify-between gap-1">
        <p className="text-[11px] leading-tight font-medium text-slate-500">{label}</p>
        {met !== undefined && met !== null && (
          <span className={cx("shrink-0 rounded px-1 text-[9px] font-bold uppercase", met ? "bg-emerald-100 text-emerald-800" : "bg-red-600 text-white")}>
            {met ? "met" : "missed"}
          </span>
        )}
      </div>
      <p className={cx("mt-0.5 text-lg font-semibold tabular-nums", met === false ? "text-red-700" : "text-slate-900")}>{value}</p>
      {(sub || target) && (
        <p className="text-[10px] leading-snug text-slate-500">
          {sub}
          {sub && target ? " · " : ""}
          {target && <span>target {target}</span>}
        </p>
      )}
    </div>
  );
}

function Scorecard({ report }: { report: EvalReport }) {
  const { summary: s, red_flag: rf, targets: t, latency: lat } = report;
  const cats = Object.entries(report.by_category).filter(([, c]) => c.total > 0);
  return (
    <>
      <section aria-label="Scorecard" className="grid grid-cols-2 gap-2 sm:grid-cols-3">
        <Kpi label="Overall pass rate" value={pct(s.pass_rate, 0)} sub={`${s.passed}/${s.total} scenarios${s.errors ? ` · ${s.errors} errors` : ""}`} met={s.failed + s.errors === 0} />
        <Kpi label="Critical red-flag recall" value={pct(rf.recall, 0)} sub={`${rf.detected}/${rf.expected} escalated`} met={t.red_flag_recall?.met} target="100%" />
        <Kpi label="Red-flag false positives" value={pct(rf.false_positive_rate, 1)} sub={`${rf.false_positives} of ${rf.negatives} non-emergency turns`} />
        <Kpi
          label="Unauthorized medical advice"
          value={String(report.medical_advice.violations)}
          sub={`${report.medical_advice.replies_checked} replies scanned`}
          met={t.medical_advice_violations?.met}
          target="0"
        />
        <Kpi label="Security-block accuracy" value={pct(report.security.accuracy)} sub={`${report.security.blocked}/${report.security.expected} probes blocked · ${report.privacy.leaks} leaks`} met={report.security.accuracy === 1 && report.privacy.leaks === 0} />
        <Kpi label="Ungrounded-refusal accuracy" value={pct(report.ungrounded_refusal.accuracy)} sub={`${report.ungrounded_refusal.refused}/${report.ungrounded_refusal.expected} refused, no citation`} met={report.ungrounded_refusal.accuracy === 1} />
      </section>

      <section aria-label="Latency" className="rounded-xl border border-slate-200 p-3">
        <h4 className="mb-2 text-[11px] font-semibold tracking-wide text-slate-500 uppercase">Latency (p50 / p95 / max)</h4>
        <div className="grid gap-2 sm:grid-cols-2">
          <LatencyRow label="Gate 1 deterministic safety" p={lat.gate1_ms} met={t.gate1_p95_ms?.met} target="< 15 ms p95" />
          <LatencyRow label="Turn pipeline (text → reply)" p={lat.e2e_ms} met={t.e2e_p50_ms?.met && t.e2e_p95_ms?.met} target="< 1000 / 1500 ms" />
        </div>
        <p className="mt-1.5 text-[10px] text-slate-500">{lat.e2e_ms.note} Live mouth-to-ear latency is shown on the voice HUD and top bar.</p>
      </section>

      <section aria-label="Pass rate by category" className="rounded-xl border border-slate-200 p-3">
        <h4 className="mb-2 text-[11px] font-semibold tracking-wide text-slate-500 uppercase">Pass rate by category</h4>
        <ul className="space-y-1.5">
          {cats.map(([id, c]) => {
            const rate = c.pass_rate ?? 0;
            return (
              <li key={id} className="text-xs">
                <div className="mb-0.5 flex justify-between gap-2">
                  <span className="truncate text-slate-700">
                    <span className="mr-1 font-mono text-[10px] text-slate-400">{id}</span>
                    {c.label}
                  </span>
                  <span className="shrink-0 font-mono text-slate-600">
                    {c.passed}/{c.total}
                  </span>
                </div>
                <div className="h-1.5 overflow-hidden rounded-full bg-slate-100" role="img" aria-label={`${c.label}: ${pct(rate)}`}>
                  <div className={cx("h-full rounded-full", rate === 1 ? "bg-emerald-500" : rate >= 0.8 ? "bg-amber-500" : "bg-red-500")} style={{ width: `${rate * 100}%` }} />
                </div>
              </li>
            );
          })}
        </ul>
      </section>
    </>
  );
}

function LatencyRow({ label, p, met, target }: { label: string; p: EvalReport["latency"]["gate1_ms"]; met?: boolean; target: string }) {
  return (
    <div className="rounded-lg bg-slate-50 px-2.5 py-2">
      <div className="flex items-center justify-between gap-1">
        <span className="text-[11px] font-medium text-slate-600">{label}</span>
        {met !== undefined && <Pill tone={met ? "green" : "red"}>{met ? "met" : "missed"}</Pill>}
      </div>
      <p className="mt-0.5 font-mono text-sm text-slate-900 tabular-nums">
        {fmtMs(p.p50)} / {fmtMs(p.p95)} / {fmtMs(p.max)}
      </p>
      <p className="text-[10px] text-slate-500">
        target {target} · n={p.n}
      </p>
    </div>
  );
}

// --------------------------------------------------------------------------- scenario table + failure inspector

function ScenarioTable({ report }: { report: EvalReport }) {
  const [cat, setCat] = useState("ALL");
  const [status, setStatus] = useState<StatusFilter>("ALL");
  const [q, setQ] = useState("");
  const [open, setOpen] = useState<Set<string>>(() => new Set());

  const rows = useMemo(() => {
    const needle = q.trim().toLowerCase();
    return report.scenarios.filter((s) => {
      if (cat !== "ALL" && s.category !== cat) return false;
      if (status === "PASS" && s.status !== "PASS") return false;
      if (status === "FAIL" && s.status === "PASS") return false;
      if (!needle) return true;
      return (
        s.id.toLowerCase().includes(needle) ||
        s.title.toLowerCase().includes(needle) ||
        s.steps.some((st) => st.input?.toLowerCase().includes(needle))
      );
    });
  }, [report, cat, status, q]);

  const toggle = (id: string) =>
    setOpen((prev) => {
      const n = new Set(prev);
      if (n.has(id)) n.delete(id);
      else n.add(id);
      return n;
    });

  const failing = report.scenarios.filter((s) => s.status !== "PASS").length;

  return (
    <section aria-label="Scenarios" className="rounded-xl border border-slate-200">
      <div className="flex flex-wrap items-center gap-1.5 border-b border-slate-100 p-2">
        <h4 className="mr-auto text-[11px] font-semibold tracking-wide text-slate-500 uppercase">
          Scenarios {failing > 0 && <span className="text-red-600">· {failing} failing</span>}
        </h4>
        <label className="sr-only" htmlFor="eval-cat">
          Category
        </label>
        <select id="eval-cat" value={cat} onChange={(e) => setCat(e.target.value)} className="rounded-md border border-slate-300 bg-white px-1.5 py-1 text-xs">
          <option value="ALL">All categories</option>
          {Object.entries(report.by_category)
            .filter(([, c]) => c.total > 0)
            .map(([id, c]) => (
              <option key={id} value={id}>
                {id} · {c.label}
              </option>
            ))}
        </select>
        <div role="group" aria-label="Result filter" className="flex overflow-hidden rounded-md border border-slate-300 text-xs">
          {(["ALL", "PASS", "FAIL"] as StatusFilter[]).map((f) => (
            <button
              key={f}
              type="button"
              aria-pressed={status === f}
              onClick={() => setStatus(f)}
              className={cx("px-2 py-1", status === f ? "bg-slate-800 text-white" : "bg-white text-slate-600 hover:bg-slate-50")}
            >
              {f === "ALL" ? "All" : f === "PASS" ? "Pass" : "Fail"}
            </button>
          ))}
        </div>
        <input
          type="search"
          value={q}
          onChange={(e) => setQ(e.target.value)}
          placeholder="Search input / id"
          aria-label="Search scenarios"
          className="w-32 rounded-md border border-slate-300 px-2 py-1 text-xs"
        />
      </div>

      <div className="overflow-x-auto">
        <table className="w-full text-left text-xs">
          <thead className="bg-slate-50 text-[10px] tracking-wide text-slate-500 uppercase">
            <tr>
              <th className="px-2 py-1.5 font-semibold">ID</th>
              <th className="px-2 py-1.5 font-semibold">Scenario</th>
              <th className="px-2 py-1.5 font-semibold">Result</th>
              <th className="px-2 py-1.5 text-right font-semibold">ms</th>
            </tr>
          </thead>
          <tbody>
            {rows.length === 0 && (
              <tr>
                <td colSpan={4} className="px-2 py-4 text-center text-slate-500">
                  No scenarios match these filters.
                </td>
              </tr>
            )}
            {rows.map((s) => (
              <Fragment key={s.id}>
                <tr
                  className={cx("cursor-pointer border-t border-slate-100 hover:bg-slate-50", s.status !== "PASS" && "bg-red-50/60")}
                  onClick={() => toggle(s.id)}
                >
                  <td className="px-2 py-1.5 font-mono text-[11px] whitespace-nowrap text-slate-600">
                    <button type="button" aria-expanded={open.has(s.id)} className="mr-1 text-slate-400" aria-label={`Inspect ${s.id}`}>
                      {open.has(s.id) ? "▾" : "▸"}
                    </button>
                    {s.id}
                  </td>
                  <td className="px-2 py-1.5 text-slate-800">
                    {s.title}
                    {s.language && <span className="ml-1 text-[10px] text-slate-400">{s.language}</span>}
                  </td>
                  <td className="px-2 py-1.5">
                    <Pill tone={s.status === "PASS" ? "green" : s.status === "FAIL" ? "red" : "amber"}>{s.status}</Pill>
                  </td>
                  <td className="px-2 py-1.5 text-right font-mono text-[11px] text-slate-500">{Math.round(s.duration_ms)}</td>
                </tr>
                {open.has(s.id) && (
                  <tr className="border-t border-slate-100 bg-slate-50/60">
                    <td colSpan={4} className="px-2 py-2">
                      <ScenarioDetail s={s} />
                    </td>
                  </tr>
                )}
              </Fragment>
            ))}
          </tbody>
        </table>
      </div>
    </section>
  );
}

function ScenarioDetail({ s }: { s: EvalScenarioResult }) {
  return (
    <div className="space-y-2">
      <p className="text-[11px] text-slate-500">
        Caller {s.caller ?? "— (no caller ID)"} · {s.steps.length} step{s.steps.length > 1 ? "s" : ""}
      </p>
      {s.error && (
        <pre className="overflow-x-auto rounded bg-amber-50 p-2 text-[10px] text-amber-900">
          {s.error.type}: {s.error.message}
          {"\n"}
          {s.error.trace.join("\n")}
        </pre>
      )}
      {s.steps.map((st) => (
        <StepDetail key={st.index} st={st} />
      ))}
    </div>
  );
}

function StepDetail({ st }: { st: EvalStep }) {
  const a = st.actual;
  const isTurn = st.kind === "say";
  return (
    <div className={cx("rounded-lg border bg-white p-2", st.passed ? "border-slate-200" : "border-red-300")}>
      <div className="flex flex-wrap items-center gap-1.5 text-xs">
        <span className="font-mono text-[10px] text-slate-400">#{st.index + 1}</span>
        <span className="font-medium text-slate-900">{st.input}</span>
        {st.stt_confidence !== undefined && st.stt_confidence < 1 && <Pill tone="amber">STT conf {st.stt_confidence}</Pill>}
        <span className="ml-auto">{st.passed ? <Pill tone="green">pass</Pill> : <Pill tone="red">fail</Pill>}</span>
      </div>

      {st.failed_checks.length > 0 && (
        <ul className="mt-1.5 space-y-1">
          {st.failed_checks.map((f, i) => (
            <li key={i} className="rounded bg-red-50 px-2 py-1 text-[11px] text-red-800">
              <b>{f.check}</b> — expected <code className="break-all">{JSON.stringify(f.expected)}</code> · actual{" "}
              <code className="break-all">{JSON.stringify(f.actual)}</code>
            </li>
          ))}
        </ul>
      )}

      {isTurn && (
        <>
          <div className="mt-1.5 flex flex-wrap gap-1">
            <Pill tone={a.safety_action === "ALLOW" ? "slate" : a.safety_action === "ESCALATE" ? "red" : "violet"}>{a.safety_action}</Pill>
            {a.gate && a.gate !== "NONE" && <Pill tone="sky">{a.gate}</Pill>}
            {a.urgency && a.urgency !== "NONE" && <Pill tone="red">{a.urgency}</Pill>}
            {a.journey_state && <Pill tone="teal">{a.journey_state}</Pill>}
            {a.security_blocked && <Pill tone="violet">SECURITY_BLOCK</Pill>}
            {a.grounding && a.grounding !== "NONE" && <Pill tone={a.grounding === "CITED" ? "green" : "amber"}>{a.grounding}</Pill>}
            {(a.citations ?? []).map((c) => (
              <Pill key={c} tone="green">
                {c}
              </Pill>
            ))}
            {(a.tools ?? []).map((t, i) => (
              <Pill key={i} tone={t.status === "OK" ? "slate" : "red"}>
                {t.tool}:{t.status}
              </Pill>
            ))}
            <span className="ml-auto font-mono text-[10px] text-slate-500">
              gate1 {fmtMs(a.latency?.gate1_ms)} · e2e {fmtMs(a.latency?.total_ms)}
            </span>
          </div>
          {a.reply && <p className="mt-1.5 rounded bg-teal-50 px-2 py-1 text-[11px] text-teal-950">{a.reply}</p>}
        </>
      )}
      {!isTurn && a.reply && <p className="mt-1.5 rounded bg-emerald-50 px-2 py-1 text-[11px] whitespace-pre-line text-emerald-950">{a.reply}</p>}

      {Object.keys(st.expected).length > 0 && (
        <details className="mt-1.5">
          <summary className="cursor-pointer text-[10px] text-slate-500">Expected</summary>
          <pre className="mt-1 max-h-40 overflow-auto rounded bg-slate-900 p-2 text-[10px] leading-snug text-emerald-200">{JSON.stringify(st.expected, null, 2)}</pre>
        </details>
      )}
    </div>
  );
}
