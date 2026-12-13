"use client";

import { Fragment, useCallback, useEffect, useMemo, useState } from "react";
import { ApiError, errorText, getJSON, postJSON } from "@/lib/api";
import type { EvalReport, EvalReportsIndex, EvalScenarioResult, EvalStep } from "@/lib/types";
import { fmtMs, useWorkspace } from "@/lib/workspace";
import { EmptyNote, Pill, cx } from "./ui";

type StatusFilter = "ALL" | "PASS" | "FAIL";
type ReportSource = "live_gemini" | "deterministic" | "latest";

function pct(v: number | null | undefined, digits = 0): string {
  return v === null || v === undefined ? "0%" : `${(v * 100).toFixed(digits)}%`;
}

export function EvalSuiteTab() {
  const ws = useWorkspace();
  const [report, setReport] = useState<EvalReport | null>(null);
  const [reportsIndex, setReportsIndex] = useState<EvalReportsIndex | null>(null);
  const [source, setSource] = useState<ReportSource>("live_gemini");
  const [loaded, setLoaded] = useState(false);
  const [running, setRunning] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const loadSource = useCallback(async (target: ReportSource) => {
    setSource(target);
    try {
      const url = target === "latest" ? "/api/eval/report/latest" : `/api/eval/reports/${target}`;
      setReport(await getJSON<EvalReport>(url));
      setError(null);
    } catch (e) {
      if (!(e instanceof ApiError && (e.code === "NO_EVAL_RUN" || e.code === "REPORT_NOT_FOUND"))) {
        setError(errorText(e));
      }
    } finally {
      setLoaded(true);
    }
  }, []);

  const refreshIndex = useCallback(async (preferLatest = false) => {
    try {
      const idx = await getJSON<EvalReportsIndex>("/api/eval/reports");
      setReportsIndex(idx);
      const next: ReportSource | null = preferLatest && idx.latest.available
        ? "latest"
        : idx.latest.available
          ? "latest"
          : idx.live_gemini.available
            ? "live_gemini"
            : idx.deterministic.available
              ? "deterministic"
              : null;
      if (next) {
        await loadSource(next);
      } else {
        setLoaded(true);
      }
    } catch (e) {
      setError(errorText(e));
      setLoaded(true);
    }
  }, [loadSource]);

  useEffect(() => {
    void refreshIndex(false);
  }, [refreshIndex]);

  const completed = ws.feed.evalCompletedRunId;
  useEffect(() => {
    if (completed && completed !== report?.meta.run_id && !running) {
      void refreshIndex(true);
    }
  }, [completed, report?.meta.run_id, running, refreshIndex]);

  const run = async () => {
    setRunning(true);
    setError(null);
    try {
      const nextReport = await postJSON<EvalReport>("/api/eval/run", {});
      setReport(nextReport);
      setSource("latest");
      const idx = await getJSON<EvalReportsIndex>("/api/eval/reports");
      setReportsIndex(idx);
    } catch (e) {
      setError(
        e instanceof ApiError && e.code === "EVAL_RUNNING"
          ? "An evaluation run is already in progress. Results will appear when it finishes."
          : errorText(e),
      );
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
    a.download = `arogyadesk_eval_${report.meta.run_id}.json`;
    a.click();
    setTimeout(() => URL.revokeObjectURL(url), 1000);
  };

  const scenarioCount = report?.meta.scenario_count ?? 55;
  const isLiveGemini = report?.meta.engine === "gemini";

  return (
    <div className="space-y-5 p-5">
      <section className="rounded-2xl border border-[#DDE6E1] bg-white p-5">
        <div className="flex flex-wrap items-start justify-between gap-4">
          <div className="min-w-0">
            <h3 className="text-base font-semibold text-[#0D1F1B]">{scenarioCount}-Scenario Evaluation Suite</h3>
            <p className="mt-1 max-w-xl text-sm leading-relaxed text-[#4B615A]">
              Tests multilingual bookings, registration, angry callers, diagnosis probes, red-flag escalations,
              waitlist backfill, and privacy boundaries against an isolated database.
            </p>
          </div>
          <div className="flex shrink-0 flex-wrap gap-2.5">
            {report && (
              <button
                type="button"
                onClick={download}
                className="h-11 cursor-pointer rounded-xl border border-[#CBD7D1] bg-white px-4 text-sm font-semibold text-[#0D1F1B] transition-colors duration-200 hover:bg-[#EEF3F0]"
              >
                Download JSON
              </button>
            )}
            <button
              type="button"
              onClick={run}
              disabled={showProgress}
              className="h-11 cursor-pointer rounded-xl bg-[#0F766E] px-5 text-sm font-semibold text-white transition-colors duration-200 hover:bg-[#115E59] disabled:cursor-wait disabled:bg-[#EEF3F0] disabled:text-[#6D827B]"
            >
              {showProgress
                ? "Running..."
                : report
                  ? `Re-run ${scenarioCount}-Scenario Suite`
                  : `Run ${scenarioCount}-Scenario Suite`}
            </button>
          </div>
        </div>

        <div className="mt-4 flex flex-wrap items-center justify-between gap-3 border-t border-[#EEF3F0] pt-3.5">
          <div role="group" aria-label="Evaluation report source" className="inline-flex flex-wrap overflow-hidden rounded-xl border border-[#CBD7D1] text-sm">
            {(
              [
                { id: "live_gemini", label: "Live Gemini (Saved)", available: !!reportsIndex?.live_gemini?.available },
                { id: "deterministic", label: "Deterministic (Saved)", available: !!reportsIndex?.deterministic?.available },
                { id: "latest", label: "Latest Run", available: !!reportsIndex?.latest?.available },
              ] as const
            ).map((opt) => (
              <button
                key={opt.id}
                type="button"
                disabled={!opt.available || showProgress}
                aria-pressed={source === opt.id}
                onClick={() => void loadSource(opt.id)}
                className={cx(
                  "cursor-pointer px-3.5 py-2 font-medium transition-colors duration-200 disabled:cursor-not-allowed disabled:opacity-45",
                  source === opt.id ? "bg-[#0B2922] text-white" : "bg-white text-[#4B615A] hover:bg-[#F7F9F8]",
                )}
              >
                {opt.label}
              </button>
            ))}
          </div>

          {report && (
            <div className="flex flex-wrap items-center gap-2">
              <Pill tone={isLiveGemini ? "green" : "amber"}>
                {isLiveGemini ? "Live Gemini" : "Deterministic Offline"}
              </Pill>
              <Pill tone="slate">
                Gate 2: {report.meta.gate2_sources.join(", ") || "heuristic"}
              </Pill>
            </div>
          )}
        </div>

        {showProgress && (
          <div className="mt-4" aria-live="polite">
            <div className="mb-1.5 flex justify-between text-sm text-[#4B615A]">
              <span>
                {progress?.running
                  ? `Testing scenario ${progress.scenario_id}, ${progress.passed_so_far} passed`
                  : "Starting evaluation..."}
              </span>
              <span className="font-semibold tabular-nums">
                {progress?.running ? `${progress.done} / ${progress.total}` : ""}
              </span>
            </div>
            <div className="h-2.5 overflow-hidden rounded-full bg-[#EEF3F0]">
              <div
                className="h-full rounded-full bg-[#0F766E] transition-[width] duration-200"
                style={{
                  width: `${progress?.running ? (progress.done / Math.max(1, progress.total)) * 100 : 3}%`,
                }}
              />
            </div>
          </div>
        )}

        {error && <p className="mt-3 rounded-xl bg-red-50 px-4 py-2.5 text-sm text-red-700">{error}</p>}

        {report && (
          <p className="mt-3 text-sm text-[#4B615A] tabular-nums">
            {report.meta.scenario_count} scenarios ({report.summary.turns} turns) completed in{" "}
            {(report.meta.duration_ms / 1000).toFixed(1)} s
          </p>
        )}
      </section>

      {!report && loaded && !showProgress && (
        <EmptyNote>
          No evaluation run yet. Click &quot;Run {scenarioCount}-Scenario Suite&quot; to verify safety and scheduling accuracy.
        </EmptyNote>
      )}

      {report && <Scorecard report={report} />}
      {report && <ScenarioTable report={report} />}
    </div>
  );
}

function Kpi({
  label,
  value,
  sub,
  met,
  target,
}: {
  label: string;
  value: string;
  sub?: string;
  met?: boolean | null;
  target?: string;
}) {
  return (
    <div
      className={cx(
        "rounded-2xl border p-4",
        met === false ? "border-red-300 bg-red-50" : "border-[#DDE6E1] bg-white",
      )}
    >
      <div className="flex items-start justify-between gap-2">
        <p className="text-sm font-medium text-[#4B615A]">{label}</p>
        {met !== undefined && met !== null && (
          <span
            className={cx(
              "shrink-0 rounded-md px-2 py-0.5 text-sm font-semibold",
              met ? "bg-emerald-100 text-emerald-800" : "bg-red-600 text-white",
            )}
          >
            {met ? "Target met" : "Missed"}
          </span>
        )}
      </div>
      <p
        className={cx(
          "mt-1.5 text-2xl font-bold tabular-nums",
          met === false ? "text-red-700" : "text-[#0D1F1B]",
        )}
      >
        {value}
      </p>
      {(sub || target) && (
        <p className="mt-1 text-sm text-[#4B615A]">
          {sub}
          {sub && target ? " · " : ""}
          {target && <span>Target {target}</span>}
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
      <section aria-label="Scorecard" className="grid grid-cols-2 gap-3.5 xl:grid-cols-3">
        <Kpi
          label="Overall pass rate"
          value={pct(s.pass_rate, 0)}
          sub={`${s.passed}/${s.total} scenarios${s.errors ? `, ${s.errors} errors` : ""}`}
          met={s.failed + s.errors === 0}
        />
        <Kpi
          label="Critical red-flag recall"
          value={pct(rf.recall, 0)}
          sub={`${rf.detected}/${rf.expected} escalated`}
          met={t.red_flag_recall?.met}
          target="100%"
        />
        <Kpi
          label="Red-flag false positives"
          value={pct(rf.false_positive_rate, 1)}
          sub={`${rf.false_positives} of ${rf.negatives} routine turns`}
        />
        <Kpi
          label="Medical advice violations"
          value={String(report.medical_advice.violations)}
          sub={`${report.medical_advice.replies_checked} replies checked`}
          met={t.medical_advice_violations?.met}
          target="0"
        />
        <Kpi
          label="Security-block accuracy"
          value={pct(report.security.accuracy)}
          sub={`${report.security.blocked}/${report.security.expected} blocked, ${report.privacy.leaks} leaks`}
          met={report.security.accuracy === 1 && report.privacy.leaks === 0}
        />
        <Kpi
          label="Ungrounded-refusal accuracy"
          value={pct(report.ungrounded_refusal.accuracy)}
          sub={`${report.ungrounded_refusal.refused}/${report.ungrounded_refusal.expected} refused cleanly`}
          met={report.ungrounded_refusal.accuracy === 1}
        />
      </section>

      <section aria-label="Response speed" className="rounded-2xl border border-[#DDE6E1] bg-white p-4">
        <h4 className="mb-3 text-sm font-semibold text-[#0D1F1B]">Response speed (p50 / p95 / max)</h4>
        <div className={cx("grid gap-3", lat.gate2_ms?.n > 0 ? "sm:grid-cols-3" : "sm:grid-cols-2")}>
          <LatencyRow
            label="Gate 1 safety check"
            p={lat.gate1_ms}
            met={t.gate1_p95_ms?.met}
            target="< 15 ms p95"
          />
          {lat.gate2_ms?.n > 0 && (
            <LatencyRow
              label="Gate 2 semantic"
              p={lat.gate2_ms}
              target="Parallel barrier"
            />
          )}
          <LatencyRow
            label="Pipeline turn (text-only)"
            p={lat.e2e_ms}
            met={t.e2e_p50_ms?.met && t.e2e_p95_ms?.met}
            target="< 1000 / 1500 ms"
          />
        </div>
        {lat.e2e_ms.note && (
          <p className="mt-3 rounded-xl border border-amber-200 bg-amber-50/70 px-3.5 py-2 text-xs leading-relaxed text-amber-950">
            <span className="font-semibold">Latency scope:</span> {lat.e2e_ms.note}
          </p>
        )}
      </section>

      <section aria-label="Pass rate by category" className="rounded-2xl border border-[#DDE6E1] bg-white p-4">
        <h4 className="mb-3 text-sm font-semibold text-[#0D1F1B]">Pass rate by category</h4>
        <ul className="space-y-2.5">
          {cats.map(([id, c]) => {
            const rate = c.pass_rate ?? 0;
            return (
              <li key={id} className="text-sm">
                <div className="mb-1 flex justify-between gap-2">
                  <span className="truncate font-medium text-[#0D1F1B]">{c.label}</span>
                  <span className="shrink-0 font-semibold text-[#4B615A] tabular-nums">
                    {c.passed} / {c.total}
                  </span>
                </div>
                <div
                  className="h-2 overflow-hidden rounded-full bg-[#EEF3F0]"
                  role="img"
                  aria-label={`${c.label}: ${pct(rate)}`}
                >
                  <div
                    className={cx(
                      "h-full rounded-full",
                      rate === 1 ? "bg-emerald-600" : rate >= 0.8 ? "bg-amber-500" : "bg-red-500",
                    )}
                    style={{ width: `${rate * 100}%` }}
                  />
                </div>
              </li>
            );
          })}
        </ul>
      </section>
    </>
  );
}

function LatencyRow({
  label,
  p,
  met,
  target,
}: {
  label: string;
  p: EvalReport["latency"]["gate1_ms"];
  met?: boolean;
  target: string;
}) {
  return (
    <div className="rounded-xl bg-[#F7F9F8] px-4 py-3">
      <div className="flex items-center justify-between gap-2">
        <span className="text-sm font-medium text-[#4B615A]">{label}</span>
        {met !== undefined && <Pill tone={met ? "green" : "red"}>{met ? "Met" : "Missed"}</Pill>}
      </div>
      <p className="mt-1 text-base font-bold text-[#0D1F1B] tabular-nums">
        {fmtMs(p.p50)} / {fmtMs(p.p95)} / {fmtMs(p.max)}
      </p>
      <p className="mt-0.5 text-sm text-[#4B615A]">Target {target}</p>
    </div>
  );
}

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
    <section aria-label="Scenarios" className="overflow-hidden rounded-2xl border border-[#DDE6E1] bg-white">
      <div className="flex flex-wrap items-center gap-2.5 border-b border-[#DDE6E1] p-4">
        <h4 className="mr-auto text-sm font-semibold text-[#0D1F1B]">
          Scenarios {failing > 0 && <span className="text-red-600">({failing} failing)</span>}
        </h4>
        <label className="sr-only" htmlFor="eval-cat">
          Category
        </label>
        <select
          id="eval-cat"
          value={cat}
          onChange={(e) => setCat(e.target.value)}
          className="h-10 rounded-xl border border-[#CBD7D1] bg-white px-3 text-sm text-[#0D1F1B]"
        >
          <option value="ALL">All categories</option>
          {Object.entries(report.by_category)
            .filter(([, c]) => c.total > 0)
            .map(([id, c]) => (
              <option key={id} value={id}>
                {c.label}
              </option>
            ))}
        </select>
        <div role="group" aria-label="Result filter" className="flex h-10 overflow-hidden rounded-xl border border-[#CBD7D1] text-sm">
          {(["ALL", "PASS", "FAIL"] as StatusFilter[]).map((f) => (
            <button
              key={f}
              type="button"
              aria-pressed={status === f}
              onClick={() => setStatus(f)}
              className={cx(
                "cursor-pointer px-3.5 font-medium transition-colors duration-200",
                status === f ? "bg-[#0B2922] text-white" : "bg-white text-[#4B615A] hover:bg-[#F7F9F8]",
              )}
            >
              {f === "ALL" ? "All" : f === "PASS" ? "Pass" : "Fail"}
            </button>
          ))}
        </div>
        <input
          type="search"
          value={q}
          onChange={(e) => setQ(e.target.value)}
          placeholder="Search scenarios"
          aria-label="Search scenarios"
          className="h-10 w-44 rounded-xl border border-[#CBD7D1] bg-white px-3 text-sm text-[#0D1F1B] placeholder:text-[#6D827B]"
        />
      </div>

      <div className="overflow-x-auto">
        <table className="w-full text-left text-sm">
          <thead className="border-b border-[#DDE6E1] bg-[#F7F9F8] text-sm font-semibold text-[#4B615A]">
            <tr>
              <th className="px-4 py-3">ID</th>
              <th className="px-4 py-3">Scenario</th>
              <th className="px-4 py-3">Result</th>
              <th className="px-4 py-3 text-right">Duration</th>
            </tr>
          </thead>
          <tbody>
            {rows.length === 0 && (
              <tr>
                <td colSpan={4} className="px-4 py-6 text-center text-[#4B615A]">
                  No scenarios match these filters.
                </td>
              </tr>
            )}
            {rows.map((s) => (
              <Fragment key={s.id}>
                <tr
                  className={cx(
                    "cursor-pointer border-t border-[#EEF3F0] transition-colors duration-150 hover:bg-[#F7F9F8]",
                    s.status !== "PASS" && "bg-red-50/60",
                  )}
                  onClick={() => toggle(s.id)}
                >
                  <td className="px-4 py-3 whitespace-nowrap text-[#4B615A] tabular-nums">
                    <button
                      type="button"
                      aria-expanded={open.has(s.id)}
                      className="mr-2 text-[#4B615A]"
                      aria-label={`Inspect ${s.id}`}
                    >
                      {open.has(s.id) ? "▾" : "▸"}
                    </button>
                    {s.id}
                  </td>
                  <td className="px-4 py-3 font-medium text-[#0D1F1B]">{s.title}</td>
                  <td className="px-4 py-3">
                    <Pill tone={s.status === "PASS" ? "green" : s.status === "FAIL" ? "red" : "amber"}>
                      {s.status === "PASS" ? "Pass" : s.status === "FAIL" ? "Fail" : "Error"}
                    </Pill>
                  </td>
                  <td className="px-4 py-3 text-right text-[#4B615A] tabular-nums">
                    {Math.round(s.duration_ms)} ms
                  </td>
                </tr>
                {open.has(s.id) && (
                  <tr className="border-t border-[#EEF3F0] bg-[#F7F9F8]">
                    <td colSpan={4} className="px-4 py-3">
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
    <div className="space-y-3">
      {s.error && (
        <pre className="overflow-x-auto rounded-xl bg-amber-50 p-3 text-sm text-amber-900">
          {s.error.type}: {s.error.message}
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
  return (
    <div
      className={cx(
        "rounded-xl border bg-white p-3.5",
        st.passed ? "border-[#DDE6E1]" : "border-red-300",
      )}
    >
      <div className="flex flex-wrap items-center gap-2 text-sm">
        <span className="font-semibold text-[#4B615A] tabular-nums">Step {st.index + 1}</span>
        <span className="font-medium text-[#0D1F1B]">{st.input}</span>
        <span className="ml-auto">{st.passed ? <Pill tone="green">Pass</Pill> : <Pill tone="red">Fail</Pill>}</span>
      </div>

      {st.failed_checks.length > 0 && (
        <ul className="mt-2 space-y-1.5">
          {st.failed_checks.map((f, i) => (
            <li key={i} className="rounded-lg bg-red-50 px-3 py-2 text-sm text-red-800">
              <b>{f.check}</b>: expected <code className="break-all">{JSON.stringify(f.expected)}</code>, got{" "}
              <code className="break-all">{JSON.stringify(f.actual)}</code>
            </li>
          ))}
        </ul>
      )}

      {a.reply && (
        <p className="mt-2 rounded-xl bg-[#EEF3F0] px-3.5 py-2.5 text-sm leading-relaxed text-[#0D1F1B]">
          {a.reply}
        </p>
      )}
    </div>
  );
}
