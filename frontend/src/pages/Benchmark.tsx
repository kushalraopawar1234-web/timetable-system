import { useMemo, useState } from "react";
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
import { formatMs } from "../hooks";
import type { BenchmarkResponse, BenchmarkRow, Reason } from "../types";
import {
  Badge,
  Button,
  Card,
  ErrorBanner,
  Field,
  PageHeader,
  Select,
  Spinner,
  Stat,
  TableShell,
  Td,
  Th,
} from "../components/ui";

const PRESETS = [
  { id: "small", label: "Small — 1 dept, 4 sections", sizes: [{ departments: 1, sections: 4 }] },
  { id: "medium", label: "Medium — 2 depts, 12 sections", sizes: [{ departments: 2, sections: 12 }] },
  {
    id: "growth",
    label: "Scaling — 4→8→16→24 sections",
    sizes: [
      { departments: 1, sections: 4 },
      { departments: 2, sections: 8 },
      { departments: 4, sections: 16 },
      { departments: 4, sections: 24 },
    ],
  },
];

export function BenchmarkPage() {
  const [preset, setPreset] = useState("growth");
  const [solvers, setSolvers] = useState<Array<"backtracking" | "ga">>(["backtracking", "ga"]);
  const [timeoutS, setTimeoutS] = useState(20);
  const [seed, setSeed] = useState(7);
  const [running, setRunning] = useState(false);
  const [error, setError] = useState<unknown>(null);
  const [reasons, setReasons] = useState<Reason[]>([]);
  const [result, setResult] = useState<BenchmarkResponse | null>(null);

  const toggleSolver = (solver: "backtracking" | "ga") => {
    setSolvers((current) =>
      current.includes(solver) ? current.filter((s) => s !== solver) : [...current, solver],
    );
  };

  const run = async () => {
    if (solvers.length === 0) {
      setError(new Error("Choose at least one solver."));
      return;
    }
    setRunning(true);
    setError(null);
    setReasons([]);
    try {
      const sizes = PRESETS.find((p) => p.id === preset)?.sizes ?? PRESETS[0].sizes;
      const response = await api.post<BenchmarkResponse>("/benchmark", {
        sizes,
        solvers,
        timeout_s: Number(timeoutS),
        seed: Number(seed),
      });
      setResult(response);
    } catch (err) {
      setError(err);
      setReasons(errorReasons(err));
    } finally {
      setRunning(false);
    }
  };

  const chartData = useMemo(() => {
    if (!result) return [];
    const groups = new Map<string, { label: string; [key: string]: string | number }>();
    for (const row of result.rows) {
      const label = `${row.sections}s`;
      const entry = groups.get(label) ?? { label };
      entry[row.solver] = row.gen_time_ms;
      groups.set(label, entry);
    }
    return Array.from(groups.values());
  }, [result]);

  const summary = useMemo(() => {
    if (!result || result.rows.length === 0) return null;
    const allOk = result.rows.every((row) => row.ok);
    const maxVariables = Math.max(...result.rows.map((row) => row.variables));
    const bt = result.rows.filter((row) => row.solver === "backtracking");
    const ga = result.rows.filter((row) => row.solver === "ga");
    return {
      allOk,
      maxVariables,
      btAvg: bt.length ? bt.reduce((sum, r) => sum + r.gen_time_ms, 0) / bt.length : null,
      gaAvg: ga.length ? ga.reduce((sum, r) => sum + r.gen_time_ms, 0) / ga.length : null,
    };
  }, [result]);

  return (
    <div>
      <PageHeader
        title="Solver benchmark"
        description="Backtracking CSP vs. genetic algorithm on the same synthetic instances. All runs verify hard constraints independently."
        actions={
          <Button onClick={run} loading={running}>
            Run benchmark
          </Button>
        }
      />

      <div className="space-y-5">
        <Card title="Benchmark setup">
          <div className="grid gap-4 lg:grid-cols-4 lg:items-end">
            <Field label="Instance sizes">
              <Select value={preset} onChange={(event) => setPreset(event.target.value)}>
                {PRESETS.map((option) => (
                  <option key={option.id} value={option.id}>
                    {option.label}
                  </option>
                ))}
              </Select>
            </Field>
            <Field label="Solvers">
              <div className="flex gap-2">
                {(["backtracking", "ga"] as const).map((solver) => (
                  <button
                    key={solver}
                    onClick={() => toggleSolver(solver)}
                    className={`flex-1 rounded-lg border px-3 py-2 text-xs font-medium transition ${
                      solvers.includes(solver)
                        ? "border-indigo-300 bg-indigo-50 text-indigo-700"
                        : "border-slate-300 bg-white text-slate-500 hover:bg-slate-50"
                    }`}
                  >
                    {solver === "backtracking" ? "Backtracking" : "GA"}
                  </button>
                ))}
              </div>
            </Field>
            <Field label="Timeout per run (s)">
              <Select value={timeoutS} onChange={(event) => setTimeoutS(Number(event.target.value))}>
                {[5, 10, 20, 30, 60].map((value) => (
                  <option key={value} value={value}>
                    {value}s
                  </option>
                ))}
              </Select>
            </Field>
            <Field label="Seed">
              <Select value={seed} onChange={(event) => setSeed(Number(event.target.value))}>
                {[1, 3, 7, 11, 42].map((value) => (
                  <option key={value} value={value}>
                    {value}
                  </option>
                ))}
              </Select>
            </Field>
          </div>
        </Card>

        <ErrorBanner error={error} reasons={reasons} onDismiss={() => setError(null)} />

        {running && !result ? (
          <div className="flex items-center gap-3 rounded-xl border border-slate-200 bg-white p-8 text-sm text-slate-500">
            <Spinner /> Generating and verifying synthetic instances…
          </div>
        ) : result ? (
          <>
            <div className="grid grid-cols-2 gap-3 lg:grid-cols-4">
              <Stat
                label="Feasibility"
                value={summary?.allOk ? "All hard-feasible" : "Some runs failed"}
                tone={summary?.allOk ? "good" : "bad"}
              />
              <Stat label="Largest instance" value={`${summary?.maxVariables ?? 0} vars`} />
              <Stat label="Backtracking avg" value={formatMs(summary?.btAvg ?? null)} />
              <Stat label="GA avg" value={formatMs(summary?.gaAvg ?? null)} />
            </div>

            <Card title="Generation time by instance size" subtitle="Milliseconds — lower is better">
              <div className="h-72 w-full">
                <ResponsiveContainer width="100%" height="100%">
                  <BarChart data={chartData} margin={{ top: 8, right: 12, left: 0, bottom: 8 }}>
                    <CartesianGrid strokeDasharray="3 3" stroke="#e2e8f0" />
                    <XAxis dataKey="label" tick={{ fontSize: 11, fill: "#64748b" }} />
                    <YAxis tick={{ fontSize: 11, fill: "#64748b" }} />
                    <Tooltip
                      formatter={(value: number) => formatMs(value)}
                      contentStyle={{ fontSize: 12, borderRadius: 8 }}
                    />
                    <Legend wrapperStyle={{ fontSize: 12 }} />
                    {solvers.includes("backtracking") && (
                      <Bar dataKey="backtracking" name="Backtracking" fill="#4f46e5" radius={[4, 4, 0, 0]} />
                    )}
                    {solvers.includes("ga") && (
                      <Bar dataKey="ga" name="Genetic algorithm" fill="#f59e0b" radius={[4, 4, 0, 0]} />
                    )}
                  </BarChart>
                </ResponsiveContainer>
              </div>
            </Card>

            <Card title="Results" subtitle={`${result.rows.length} runs · seed ${result.meta.seed}`}>
              <TableShell>
                <thead>
                  <tr>
                    <Th>Sections</Th>
                    <Th>Solver</Th>
                    <Th>Variables</Th>
                    <Th>Time</Th>
                    <Th>Nodes</Th>
                    <Th>Hard</Th>
                    <Th>Soft before</Th>
                    <Th>Soft after</Th>
                    <Th>Status</Th>
                  </tr>
                </thead>
                <tbody>
                  {result.rows.map((row: BenchmarkRow, index: number) => (
                    <tr key={index} className="hover:bg-slate-50/70">
                      <Td>{row.sections}</Td>
                      <Td>
                        <Badge tone={row.solver === "backtracking" ? "indigo" : "amber"}>
                          {row.solver}
                        </Badge>
                      </Td>
                      <Td>{row.variables}</Td>
                      <Td>{formatMs(row.gen_time_ms)}</Td>
                      <Td>{row.nodes ?? "–"}</Td>
                      <Td>
                        <Badge tone={row.hard_violations === 0 ? "green" : "red"}>
                          {row.hard_violations ?? "–"}
                        </Badge>
                      </Td>
                      <Td>{row.soft_before ?? "–"}</Td>
                      <Td>{row.soft_after ?? "–"}</Td>
                      <Td>
                        {row.ok ? (
                          <span className="text-emerald-600">ok</span>
                        ) : (
                          <span className="text-rose-600">{row.reason ?? "failed"}</span>
                        )}
                      </Td>
                    </tr>
                  ))}
                </tbody>
              </TableShell>
              <p className="mt-4 rounded-lg bg-slate-50 p-3 text-xs leading-relaxed text-slate-500">
                {result.meta.note} Estimated manual effort for this run:{" "}
                <span className="font-semibold text-slate-700">
                  {result.meta.manual_effort_estimate_hours} hours
                </span>
                .
              </p>
            </Card>
          </>
        ) : (
          <Card title="Why compare?" subtitle="CSP search vs. metaheuristic">
            <p className="text-sm leading-relaxed text-slate-600">
              Backtracking with MRV/LCV/forward-checking is complete for feasible instances and
              finds a solution quickly on typical departmental data. The genetic algorithm explores
              a population in parallel but cannot guarantee feasibility, so its output is repaired
              and verified — it falls back to backtracking if any hard constraint would remain
              violated.
            </p>
          </Card>
        )}
      </div>
    </div>
  );
}
