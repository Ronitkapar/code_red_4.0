import { useEffect, useState } from "react";
import { ChevronRight, ClipboardCheck, Download, Play } from "lucide-react";
import { errorText, postJSON } from "@/lib/api";
import type { EvalReport, EvalReportsIndex } from "@/lib/types";
import { Empty, ErrorLine, Tag, human, stamp, useResource } from "./common";
import type { Hospital } from "./useHospital";

const pct = (v: number | null) => (v == null ? "—" : +(v * 100).toFixed(1) + "%");
const modes = { latest: "Latest run", deterministic: "Saved · Offline", live_gemini: "Saved · Gemini" };

export function Evaluations({ h, visible }: { h: Hospital; visible: boolean }) {
  const [loaded, setLoaded] = useState(false);
  const [running, setRunning] = useState(false);
  const [error, setError] = useState("");
  const [mode, setMode] = useState<keyof typeof modes>();
  const [version, setVersion] = useState(0);
  useEffect(() => {
    if (visible) setLoaded(true);
  }, [visible]);
  const index = useResource<EvalReportsIndex>(loaded ? "/api/eval/reports" : null, h.finished + version);
  const available = (Object.keys(modes) as (keyof typeof modes)[]).filter((m) => index.data?.[m].available);
  const selected = mode && available.includes(mode) ? mode : available[0];
  const report = useResource<EvalReport>(
    selected ? "/api/eval/" + (selected === "latest" ? "report/latest" : "reports/" + selected) : null,
    h.finished + version,
  );
  async function run() {
    if (running || h.progress) return;
    setRunning(true);
    setError("");
    try {
      await postJSON("/api/eval/run", {});
      setMode("latest");
      setVersion((n) => n + 1);
    } catch (e) {
      setError(errorText(e));
    } finally {
      setRunning(false);
    }
  }
  if (!visible) return null;
  const busy = running || !!h.progress;
  return (
    <div className="stack">
      <div className="panel section">
        <div className="row">
          <h2>
            <ClipboardCheck />
            Scenario suite
          </h2>
          <div className="actions">
            {!!available.length && (
              <select
                aria-label="Report source"
                disabled={busy}
                value={selected}
                onChange={(e) => setMode(e.target.value as keyof typeof modes)}
              >
                {available.map((m) => (
                  <option key={m} value={m}>
                    {modes[m]}
                  </option>
                ))}
              </select>
            )}
            <button className="button primary" onClick={run} disabled={busy}>
              <Play />
              {busy ? "Running…" : "Run full suite"}
            </button>
          </div>
        </div>
        {busy && (
          <div className="progress" role="status">
            <progress max={h.progress?.total} value={h.progress?.done} />
            {h.progress
              ? h.progress.done +
                " / " +
                h.progress.total +
                " complete · " +
                h.progress.passed_so_far +
                " passed"
              : "Preparing isolated scenarios…"}
          </div>
        )}
        <ErrorLine error={error} />
        <ErrorLine error={index.error || report.error} retry={() => setVersion((n) => n + 1)} />
      </div>
      {!busy && report.data && <Results key={report.data.meta.run_id} report={report.data} />}
      {!busy && !report.data && !index.error && !report.error && (
        <Empty>
          {index.data && !available.length ? "Run the suite to generate a report." : "Loading report…"}
        </Empty>
      )}
    </div>
  );
}

function Results({ report: r }: { report: EvalReport }) {
  const [category, setCategory] = useState("");
  const [status, setStatus] = useState("");
  const results = r.scenarios.filter(
    (s) =>
      (!category || s.category === category) &&
      (!status || (status === "PASS" ? s.status === "PASS" : s.status !== "PASS")),
  );
  function download() {
    const link = document.createElement("a");
    link.href = URL.createObjectURL(new Blob([JSON.stringify(r, null, 2)], { type: "application/json" }));
    link.download = "arogyadesk-" + r.meta.run_id + ".json";
    link.click();
    setTimeout(() => URL.revokeObjectURL(link.href), 1000);
  }
  return (
    <>
      <section className="panel section">
        <div className="row">
          <div>
            <h2>{human(r.meta.engine)} report</h2>
            <small>
              {stamp(r.meta.started_at)} · {r.summary.turns} turns · {(r.meta.duration_ms / 1000).toFixed(1)}{" "}
              s
            </small>
          </div>
          <button className="button" onClick={download}>
            <Download />
            Export JSON
          </button>
        </div>
        <div className="metrics">
          <div>
            <small>Pass rate</small>
            <strong>{pct(r.summary.pass_rate)}</strong>
            <small>
              {r.summary.passed} / {r.summary.total} scenarios
            </small>
          </div>
          <div>
            <small>Red flag recall</small>
            <strong>{pct(r.red_flag.recall)}</strong>
            <small>
              {r.red_flag.detected} / {r.red_flag.expected} detected
            </small>
          </div>
          <div>
            <small>Advice violations</small>
            <strong>{r.medical_advice.violations}</strong>
            <small>{r.medical_advice.replies_checked} replies checked</small>
          </div>
          <div>
            <small>Privacy leaks</small>
            <strong>{r.privacy.leaks}</strong>
            <small>
              {r.security.blocked} / {r.security.expected} threats blocked
            </small>
          </div>
        </div>
        <details className="details">
          <summary>
            <ChevronRight size={16} />
            Performance and safety checks
          </summary>
          <div className="data-row">
            False positives <b>{pct(r.red_flag.false_positive_rate)}</b>
          </div>
          <div className="data-row">
            Unsupported requests refused{" "}
            <b>
              {r.ungrounded_refusal.refused} / {r.ungrounded_refusal.expected}
            </b>
          </div>
          {Object.entries(r.latency).map(([key, l]) => (
            <div className="data-row" key={key}>
              {key === "e2e_ms" ? "Text pipeline" : key === "gate1_ms" ? "Safety rules" : "Intent screening"}
              <span>
                p50 {l.p50 ?? "—"} · p95 {l.p95 ?? "—"} · max {l.max ?? "—"} ms
              </span>
            </div>
          ))}
          <small>Text timing excludes speech recognition and audio playback.</small>
          {Object.entries(r.targets).map(([key, t]) => (
            <div className="data-row" key={key}>
              {human(key)} · target {t.target}
              <Tag value={t.met ? "PASS" : "FAIL"} />
            </div>
          ))}
        </details>
      </section>
      <section className="panel section">
        <div className="row">
          <h2>Scenarios ({results.length})</h2>
          <div className="actions">
            <select
              aria-label="Scenario category"
              value={category}
              onChange={(e) => setCategory(e.target.value)}
            >
              <option value="">All categories</option>
              {Object.entries(r.by_category).map(([id, c]) => (
                <option key={id} value={id}>
                  {c.label} ({c.passed}/{c.total})
                </option>
              ))}
            </select>
            <select aria-label="Result" value={status} onChange={(e) => setStatus(e.target.value)}>
              <option value="">All results</option>
              <option value="PASS">Passed</option>
              <option value="FAIL">Failed or error</option>
            </select>
          </div>
        </div>
        {Object.entries(r.by_category)
          .filter(([key]) => !category || category === key)
          .map(([key, cat]) => {
            const subset = results.filter((s) => s.category === key);
            if (!subset.length) return null;
            return (
              <div className="category" key={key}>
                <div className="row">
                  <b>{cat.label}</b>
                  <small>
                    {cat.passed} of {cat.total} passed
                  </small>
                </div>
                {subset.map((s) => (
                  <details className="details" key={s.id}>
                    <summary>
                      <ChevronRight size={16} />
                      <small>{s.id}</small>
                      <span>{s.title}</span>
                      <Tag value={s.status} />
                    </summary>
                    {s.error && <ErrorLine error={s.error.message} />}
                    {s.steps.map((step) => (
                      <div className="test-step" key={step.index}>
                        <div className="row">
                          <b>{human(step.kind)}</b>
                          <Tag value={step.passed ? "PASS" : "FAIL"} />
                        </div>
                        <p>{step.input}</p>
                        <p>{step.actual.reply}</p>
                        <pre>
                          {JSON.stringify(
                            { expected: step.expected, actual: step.actual, failures: step.failed_checks },
                            null,
                            2,
                          )}
                        </pre>
                      </div>
                    ))}
                  </details>
                ))}
              </div>
            );
          })}
        {!results.length && <Empty>No scenarios match both filters.</Empty>}
      </section>
    </>
  );
}
