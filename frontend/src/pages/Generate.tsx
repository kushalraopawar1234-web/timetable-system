import { useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { api, errorMessage, errorReasons } from "../api";
import type { GenerateResponse, Job, Reason, TimetableSummary, ValidationReport } from "../types";
import { formatMs, useApi } from "../hooks";
import {
  Badge,
  Button,
  Card,
  ErrorBanner,
  Field,
  Input,
  PageHeader,
  Select,
  Spinner,
  Stat,
  SuccessBanner,
} from "../components/ui";

type Generated = {
  timetableId: number;
  metrics: GenerateResponse["metrics"];
};

export function GeneratePage() {
  const [solver, setSolver] = useState<"backtracking" | "ga" | "ortools">("backtracking");
  const [seed, setSeed] = useState(1);
  const [timeoutS, setTimeoutS] = useState(30);
  const [optimize, setOptimize] = useState(true);
  const [optimizeBudget, setOptimizeBudget] = useState(3);
  const [background, setBackground] = useState(false);
  const [running, setRunning] = useState(false);
  const [jobId, setJobId] = useState<string | null>(null);
  const [job, setJob] = useState<Job | null>(null);
  const [generated, setGenerated] = useState<Generated | null>(null);
  const [error, setError] = useState<unknown>(null);
  const [reasons, setReasons] = useState<Reason[]>([]);
  const [precheck, setPrecheck] = useState<ValidationReport | null>(null);

  const timetables = useApi<TimetableSummary[]>("/timetables");

  const check = async () => {
    try {
      const report = await api.post<ValidationReport>("/validate");
      setPrecheck(report);
    } catch {
      setPrecheck(null);
    }
  };

  useEffect(() => {
    check();
  }, []);

  useEffect(() => {
    if (!jobId) return;
    let alive = true;
    const poll = async () => {
      try {
        const current = await api.get<Job>(`/jobs/${jobId}`);
        if (!alive) return;
        setJob(current);
        if (current.status === "done" && current.result) {
          setGenerated({
            timetableId: current.result.timetable_id,
            metrics: current.result.metrics,
          });
          setRunning(false);
          setJobId(null);
          timetables.reload();
        } else if (current.status === "failed") {
          setError(new Error(current.error?.reasons?.[0]?.message ?? "Generation failed."));
          setReasons(current.error?.reasons ?? []);
          setRunning(false);
          setJobId(null);
        }
      } catch (err) {
        if (!alive) return;
        setError(err);
        setReasons(errorReasons(err));
        setRunning(false);
        setJobId(null);
      }
    };
    poll();
    const timer = window.setInterval(poll, 1200);
    return () => {
      alive = false;
      window.clearInterval(timer);
    };
  }, [jobId]);

  const generate = async () => {
    setRunning(true);
    setError(null);
    setReasons([]);
    setGenerated(null);
    setJob(null);
    try {
      const response = await api.post<
        | { ok: true; timetable: TimetableSummary; metrics: GenerateResponse["metrics"] }
        | { ok: true; job_id: string; status: string }
      >("/timetables/generate", {
        solver,
        seed: Number(seed),
        timeout_s: Number(timeoutS),
        optimize,
        optimize_budget_s: Number(optimizeBudget),
        run_in_background: background,
      });
      if ("job_id" in response) {
        setJobId(response.job_id);
      } else {
        setGenerated({ timetableId: response.timetable.id, metrics: response.metrics });
        setRunning(false);
        timetables.reload();
        check();
      }
    } catch (err) {
      setError(err);
      setReasons(errorReasons(err));
      setRunning(false);
      check();
    }
  };

  return (
    <div>
      <PageHeader
        title="Generate timetable"
        description="Hard constraints are enforced by the CSP engine. If the instance is infeasible you get structured reasons — never a hung request or a clash."
        actions={
          <Link
            to="/validate"
            className="inline-flex items-center rounded-lg border border-slate-300 bg-white px-4 py-2 text-sm font-medium text-slate-700 hover:bg-slate-50"
          >
            Validation report
          </Link>
        }
      />

      <div className="grid gap-5 lg:grid-cols-[380px_1fr]">
        <Card title="Run configuration">
          <div className="space-y-4">
            <Field label="Solver" hint="same input, same budget">
              <Select value={solver} onChange={(e) => setSolver(e.target.value as typeof solver)}>
                <option value="backtracking">Backtracking CSP (MRV + LCV + FC)</option>
                <option value="ga">Genetic algorithm (comparison)</option>
                <option value="ortools">OR-Tools CP-SAT (optional)</option>
              </Select>
            </Field>
            <div className="grid grid-cols-2 gap-3">
              <Field label="Seed">
                <Input type="number" min={0} value={seed} onChange={(e) => setSeed(Number(e.target.value))} />
              </Field>
              <Field label="Timeout (s)">
                <Input
                  type="number"
                  min={1}
                  max={300}
                  value={timeoutS}
                  onChange={(e) => setTimeoutS(Number(e.target.value))}
                />
              </Field>
            </div>
            <label className="flex items-start gap-2 rounded-lg border border-slate-200 p-3 text-sm">
              <input
                type="checkbox"
                checked={optimize}
                onChange={(e) => setOptimize(e.target.checked)}
                className="mt-0.5 h-4 w-4 accent-indigo-600"
              />
              <span>
                <span className="font-medium text-slate-700">Optimize soft score</span>
                <span className="block text-xs text-slate-500">
                  Simulated annealing after a feasible solution. Hard constraints stay locked.
                </span>
              </span>
            </label>
            {optimize && (
              <Field label="Optimization budget (s)">
                <Input
                  type="number"
                  min={0}
                  max={60}
                  value={optimizeBudget}
                  onChange={(e) => setOptimizeBudget(Number(e.target.value))}
                />
              </Field>
            )}
            <label className="flex items-start gap-2 rounded-lg border border-slate-200 p-3 text-sm">
              <input
                type="checkbox"
                checked={background}
                onChange={(e) => setBackground(e.target.checked)}
                className="mt-0.5 h-4 w-4 accent-indigo-600"
              />
              <span>
                <span className="font-medium text-slate-700">Run in background</span>
                <span className="block text-xs text-slate-500">
                  Recommended on Render's free tier for large inputs. Polls a job endpoint.
                </span>
              </span>
            </label>

            {precheck && (
              <div
                className={`rounded-lg px-3 py-2 text-xs ${
                  precheck.ok ? "bg-emerald-50 text-emerald-700" : "bg-rose-50 text-rose-700"
                }`}
              >
                {precheck.ok
                  ? "Pre-validation passed."
                  : `${precheck.reasons.length} pre-validation issue(s) — generation will return 422.`}
              </div>
            )}

            <Button onClick={generate} loading={running} className="w-full">
              {running ? (job ? `Running (${job.status})…` : "Generating…") : "Generate timetable"}
            </Button>
            {jobId && (
              <div className="flex items-center gap-2 rounded-lg bg-slate-50 p-3 text-xs text-slate-600">
                <Spinner className="h-4 w-4" />
                Job {jobId.slice(0, 8)} · {job?.status ?? "queued"}
              </div>
            )}
          </div>
        </Card>

        <div className="space-y-5">
          <ErrorBanner error={error} reasons={reasons} onDismiss={() => setError(null)} />

          {generated ? (
            <>
              <SuccessBanner>
                <span className="font-semibold">Timetable generated.</span>{" "}
                {generated.metrics.hard_violations === 0
                  ? "Zero hard violations, verified independently by the checker."
                  : `${generated.metrics.hard_violations} hard violations — investigate immediately.`}
              </SuccessBanner>
              <div className="grid grid-cols-2 gap-3 lg:grid-cols-4">
                <Stat label="Hard violations" value={generated.metrics.hard_violations} tone="good" />
                <Stat label="Soft score" value={generated.metrics.soft_score.toFixed(2)} hint="lower is better" />
                <Stat label="Generation time" value={formatMs(generated.metrics.gen_time_ms)} />
                <Stat label="Entries" value={generated.metrics.entries} hint="period rows" />
              </div>
              <Card
                title="Soft constraint breakdown"
                subtitle="Weighted cost contribution. After generation the optimizer may have already reduced this."
              >
                <div className="space-y-3">
                  {Object.entries(generated.metrics.soft_breakdown.components).map(([key, component]) => {
                    const max = Math.max(
                      ...Object.values(generated.metrics.soft_breakdown.components).map((c) => c.weighted),
                      1,
                    );
                    return (
                      <div key={key}>
                        <div className="mb-1 flex items-center justify-between text-xs">
                          <span className="font-medium text-slate-700">
                            {labelForKey(key)}{" "}
                            <span className="font-normal text-slate-400">weight {component.weight}</span>
                          </span>
                          <span className="tabular-nums text-slate-500">
                            raw {component.raw.toFixed(2)} → {component.weighted.toFixed(2)}
                          </span>
                        </div>
                        <div className="h-2 overflow-hidden rounded-full bg-slate-100">
                          <div
                            className="h-full rounded-full bg-indigo-500"
                            style={{ width: `${Math.min(100, (component.weighted / max) * 100)}%` }}
                          />
                        </div>
                      </div>
                    );
                  })}
                </div>
                <div className="mt-5 flex flex-wrap gap-2">
                  <Link
                    to={`/viewer?tt=${generated.timetableId}`}
                    className="inline-flex items-center rounded-lg bg-indigo-600 px-4 py-2 text-sm font-medium text-white hover:bg-indigo-700"
                  >
                    Open viewer
                  </Link>
                  <Link
                    to={`/optimizer?tt=${generated.timetableId}`}
                    className="inline-flex items-center rounded-lg border border-slate-300 bg-white px-4 py-2 text-sm font-medium text-slate-700 hover:bg-slate-50"
                  >
                    Optimize further
                  </Link>
                  <Button
                    variant="secondary"
                    onClick={() =>
                      api.download(
                        `/timetables/${generated.timetableId}/export/xlsx`,
                        "timetable.xlsx",
                      )
                    }
                  >
                    Export Excel
                  </Button>
                </div>
              </Card>
            </>
          ) : (
            <Card title="How the solver works" subtitle="What happens when you press generate">
              <ol className="space-y-3 text-sm text-slate-600">
                <li>
                  <span className="font-semibold text-slate-800">1. Pre-validate.</span> Counting
                  arguments reject impossible datasets immediately with HTTP 422 and reasons.
                </li>
                <li>
                  <span className="font-semibold text-slate-800">2. CSP search.</span> Variables are
                  session units (a lab block is one variable). MRV + degree picks the tightest
                  variable, least-constraining-value orders rooms/slots, forward checking prunes
                  teacher, section and room domains.
                </li>
                <li>
                  <span className="font-semibold text-slate-800">3. Verify.</span> An independent
                  checker re-validates all eight hard constraints before anything is stored.
                </li>
                <li>
                  <span className="font-semibold text-slate-800">4. Optimize.</span> Simulated
                  annealing applies only hard-safe moves to reduce weighted soft cost.
                </li>
              </ol>
              {solver === "ortools" && (
                <div className="mt-4 rounded-lg bg-amber-50 p-3 text-xs text-amber-800">
                  OR-Tools is optional and not installed by default (Render free tier memory).
                  Install with <code>pip install ortools</code> to enable it.
                </div>
              )}
            </Card>
          )}

          <Card
            title="Recent timetables"
            subtitle="Latest generated or patched versions"
            actions={
              <Button size="sm" variant="ghost" onClick={timetables.reload}>
                Refresh
              </Button>
            }
          >
            {timetables.loading ? (
              <div className="flex items-center gap-2 text-sm text-slate-500">
                <Spinner /> Loading…
              </div>
            ) : !timetables.data || timetables.data.length === 0 ? (
              <p className="text-sm text-slate-500">No timetables yet. Generate the first one above.</p>
            ) : (
              <div className="divide-y divide-slate-100">
                {timetables.data.slice(0, 6).map((tt) => (
                  <div key={tt.id} className="flex flex-wrap items-center justify-between gap-2 py-2.5">
                    <div>
                      <p className="text-sm font-medium text-slate-800">{tt.name}</p>
                      <p className="text-xs text-slate-500">
                        {tt.solver_used} · {formatMs(tt.gen_time_ms)} · soft {tt.soft_score.toFixed(1)} ·{" "}
                        {new Date(tt.created_at).toLocaleString()}
                      </p>
                    </div>
                    <div className="flex items-center gap-2">
                      <Badge tone={tt.hard_violations === 0 ? "green" : "red"}>
                        {tt.hard_violations} hard
                      </Badge>
                      <Link to={`/viewer?tt=${tt.id}`} className="text-xs font-medium text-indigo-600">
                        View →
                      </Link>
                    </div>
                  </div>
                ))}
              </div>
            )}
          </Card>
        </div>
      </div>
    </div>
  );
}

export function labelForKey(key: string): string {
  return (
    {
      consecutive: "3+ consecutive periods",
      preference: "Teacher preferences",
      balance: "Daily load balance",
      idle_gap: "Student idle gaps",
      same_subject_same_day: "Same subject twice/day",
    }[key] ?? key
  );
}
