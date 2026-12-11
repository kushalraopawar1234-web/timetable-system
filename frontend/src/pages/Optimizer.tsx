import { useEffect, useMemo, useState } from "react";
import { Link, useSearchParams } from "react-router-dom";
import {
  Bar,
  BarChart,
  CartesianGrid,
  Legend,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from "recharts";
import { api, errorReasons } from "../api";
import { formatMs, useApi } from "../hooks";
import type { OptimizeResponse, Reason, TimetableSummary } from "../types";
import {
  Badge,
  Button,
  Card,
  EmptyState,
  ErrorBanner,
  Field,
  Input,
  PageHeader,
  Select,
  Spinner,
  Stat,
  SuccessBanner,
} from "../components/ui";
import { labelForKey } from "./Generate";

export function OptimizerPage() {
  const [params] = useSearchParams();
  const initial = params.get("tt");
  const [timetableId, setTimetableId] = useState<number | null>(initial ? Number(initial) : null);
  const [budget, setBudget] = useState(3);
  const [seed, setSeed] = useState(7);
  const [running, setRunning] = useState(false);
  const [error, setError] = useState<unknown>(null);
  const [reasons, setReasons] = useState<Reason[]>([]);
  const [result, setResult] = useState<OptimizeResponse | null>(null);

  const timetables = useApi<TimetableSummary[]>("/timetables");

  useEffect(() => {
    if (timetableId === null && timetables.data && timetables.data.length > 0) {
      setTimetableId(timetables.data[0].id);
    }
  }, [timetables.data, timetableId]);

  const selected = timetables.data?.find((tt) => tt.id === timetableId);

  const chartData = useMemo(() => {
    if (!result) return [];
    const keys = new Set([
      ...Object.keys(result.breakdown_before.components),
      ...Object.keys(result.breakdown_after.components),
    ]);
    return Array.from(keys).map((key) => ({
      key,
      label: labelForKey(key),
      before: result.breakdown_before.components[key]?.weighted ?? 0,
      after: result.breakdown_after.components[key]?.weighted ?? 0,
    }));
  }, [result]);

  const run = async () => {
    if (!timetableId) return;
    setRunning(true);
    setError(null);
    setReasons([]);
    setResult(null);
    try {
      const response = await api.post<OptimizeResponse>(
        `/timetables/${timetableId}/optimize`,
        { time_budget_s: Number(budget), seed: Number(seed) },
      );
      setResult(response);
      timetables.reload();
    } catch (err) {
      setError(err);
      setReasons(errorReasons(err));
    } finally {
      setRunning(false);
    }
  };

  return (
    <div>
      <PageHeader
        title="Soft-constraint optimizer"
        description="Simulated annealing over hard-safe moves only. Every candidate is re-checked; a worse or infeasible solution is never saved."
      />

      <div className="grid gap-5 lg:grid-cols-[360px_1fr]">
        <Card title="Optimization run">
          <div className="space-y-4">
            <Field label="Timetable">
              <Select
                value={timetableId ?? ""}
                onChange={(event) => setTimetableId(Number(event.target.value))}
              >
                <option value="">Select…</option>
                {(timetables.data ?? []).map((tt) => (
                  <option key={tt.id} value={tt.id}>
                    {tt.name} · soft {tt.soft_score.toFixed(1)}
                  </option>
                ))}
              </Select>
            </Field>
            <div className="grid grid-cols-2 gap-3">
              <Field label="Budget (s)">
                <Input
                  type="number"
                  min={0.5}
                  max={60}
                  step={0.5}
                  value={budget}
                  onChange={(event) => setBudget(Number(event.target.value))}
                />
              </Field>
              <Field label="Seed">
                <Input
                  type="number"
                  min={0}
                  value={seed}
                  onChange={(event) => setSeed(Number(event.target.value))}
                />
              </Field>
            </div>
            {selected && (
              <div className="rounded-lg bg-slate-50 p-3 text-xs text-slate-600">
                <p className="flex items-center justify-between">
                  <span>Current soft score</span>
                  <span className="font-semibold text-slate-800">{selected.soft_score.toFixed(2)}</span>
                </p>
                <p className="mt-1 flex items-center justify-between">
                  <span>Hard violations</span>
                  <Badge tone={selected.hard_violations === 0 ? "green" : "red"}>
                    {selected.hard_violations}
                  </Badge>
                </p>
                <p className="mt-1 flex items-center justify-between">
                  <span>Generated in</span>
                  <span>{formatMs(selected.gen_time_ms)}</span>
                </p>
              </div>
            )}
            <Button onClick={run} loading={running} disabled={!timetableId} className="w-full">
              {running ? "Optimizing…" : "Run optimizer"}
            </Button>
            <p className="text-[11px] leading-relaxed text-slate-400">
              The optimizer only considers moves that keep every hard constraint satisfied, then
              accepts a move if it lowers weighted cost (or with a small annealed probability).
            </p>
          </div>
        </Card>

        <div className="space-y-5">
          <ErrorBanner error={error} reasons={reasons} onDismiss={() => setError(null)} />

          {!timetableId ? (
            <EmptyState title="Select a timetable" description="Generate one first from the Generate page." />
          ) : running && !result ? (
            <div className="flex items-center gap-3 rounded-xl border border-slate-200 bg-white p-8 text-sm text-slate-500">
              <Spinner /> Exploring hard-safe swaps…
            </div>
          ) : result ? (
            <>
              <SuccessBanner>
                <span className="font-semibold">Saved.</span> Soft score improved by{" "}
                {result.improvement.toFixed(2)} ({result.breakdown_before.total.toFixed(2)} →{" "}
                {result.breakdown_after.total.toFixed(2)}) with zero hard violations.
              </SuccessBanner>
              <div className="grid grid-cols-2 gap-3 lg:grid-cols-4">
                <Stat label="Before" value={result.score_before.toFixed(2)} hint="weighted cost" />
                <Stat label="After" value={result.score_after.toFixed(2)} tone="good" hint="lower is better" />
                <Stat label="Improvement" value={`−${result.improvement.toFixed(2)}`} tone="good" />
                <Stat
                  label="Moves accepted"
                  value={String(result.stats.accepted ?? result.stats.improved ?? "–")}
                  hint={`${result.stats.iterations ?? "–"} iterations`}
                />
              </div>
              <Card title="Per-constraint improvement" subtitle="Weighted contribution before vs after">
                <div className="h-72 w-full">
                  <ResponsiveContainer width="100%" height="100%">
                    <BarChart data={chartData} margin={{ top: 8, right: 12, left: 0, bottom: 40 }}>
                      <CartesianGrid strokeDasharray="3 3" stroke="#e2e8f0" />
                      <XAxis
                        dataKey="label"
                        angle={-18}
                        textAnchor="end"
                        interval={0}
                        tick={{ fontSize: 11, fill: "#64748b" }}
                      />
                      <YAxis tick={{ fontSize: 11, fill: "#64748b" }} />
                      <Tooltip
                        formatter={(value: number) => value.toFixed(2)}
                        contentStyle={{ fontSize: 12, borderRadius: 8 }}
                      />
                      <Legend wrapperStyle={{ fontSize: 12 }} />
                      <Bar dataKey="before" name="Before" fill="#c7d2fe" radius={[4, 4, 0, 0]} />
                      <Bar dataKey="after" name="After" fill="#4f46e5" radius={[4, 4, 0, 0]} />
                    </BarChart>
                  </ResponsiveContainer>
                </div>
                <div className="mt-3 flex flex-wrap gap-2">
                  <Link
                    to={`/viewer?tt=${result.timetable_id}`}
                    className="inline-flex items-center rounded-lg bg-indigo-600 px-4 py-2 text-sm font-medium text-white hover:bg-indigo-700"
                  >
                    Open viewer
                  </Link>
                  <Button
                    variant="secondary"
                    onClick={() =>
                      api.download(
                        `/timetables/${result.timetable_id}/export/pdf`,
                        "timetable.pdf",
                      )
                    }
                  >
                    Export PDF
                  </Button>
                </div>
              </Card>
            </>
          ) : (
            <Card title="Soft constraints" subtitle="Weights are configurable in App settings (env-driven defaults)">
              <ul className="space-y-2 text-sm text-slate-600">
                <li>• 3+ consecutive teaching periods for one section — penalised</li>
                <li>• Teacher preferred slots vs. assigned slots — penalised by weight</li>
                <li>• Daily load balance across weekdays — penalised by variance</li>
                <li>• Student idle gaps between classes — penalised per gap period</li>
                <li>• Same subject twice on the same day — penalised</li>
              </ul>
            </Card>
          )}
        </div>
      </div>
    </div>
  );
}
