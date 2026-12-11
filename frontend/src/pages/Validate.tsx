import { useEffect, useState } from "react";
import type { ReactNode } from "react";
import { api, errorMessage, errorReasons } from "../api";
import type { Reason, ValidationReport } from "../types";
import {
  Badge,
  Button,
  Card,
  ErrorBanner,
  PageHeader,
  Spinner,
  Stat,
  SuccessBanner,
} from "../components/ui";

export function ValidatePage() {
  const [report, setReport] = useState<ValidationReport | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<unknown>(null);
  const [reasons, setReasons] = useState<Reason[]>([]);

  const run = async () => {
    setLoading(true);
    setError(null);
    setReasons([]);
    try {
      const result = await api.post<ValidationReport>("/validate");
      setReport(result);
    } catch (err) {
      setError(err);
      setReasons(errorReasons(err));
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    run();
  }, []);

  const stats = report?.stats ?? {};
  return (
    <div>
      <PageHeader
        title="Validation report"
        description="Necessary-condition checks run before any generation. Generation returns HTTP 422 with these reasons instead of hanging."
        actions={
          <Button onClick={run} loading={loading}>
            Run validation
          </Button>
        }
      />

      <div className="space-y-5">
        <ErrorBanner error={error} reasons={reasons} />

        {loading && !report ? (
          <div className="flex items-center gap-3 rounded-xl border border-slate-200 bg-white p-8 text-sm text-slate-500">
            <Spinner /> Counting rooms, slots, availability and weekly demand…
          </div>
        ) : report ? (
          <>
            {report.ok ? (
              <SuccessBanner>
                <span className="font-semibold">Ready to generate.</span> Every counting check
                passed — supply always exceeds demand for the current dataset.
              </SuccessBanner>
            ) : (
              <div className="rounded-xl border border-rose-200 bg-rose-50 p-5">
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <h2 className="text-base font-semibold text-rose-800">
                    {report.reasons.length} blocking issue{report.reasons.length === 1 ? "" : "s"}
                  </h2>
                  <Badge tone="red">Generation will return 422</Badge>
                </div>
                <ul className="mt-3 space-y-2">
                  {report.reasons.map((reason, index) => (
                    <li key={`${reason.code}-${index}`} className="rounded-lg bg-white/70 p-3">
                      <div className="flex flex-wrap items-center gap-2">
                        <code className="rounded bg-rose-100 px-1.5 py-0.5 text-[10px] font-bold text-rose-700">
                          {reason.code}
                        </code>
                        <p className="text-sm text-rose-800">{reason.message}</p>
                      </div>
                      {reason.entities.length > 0 && (
                        <pre className="mt-2 overflow-x-auto rounded bg-rose-100/60 p-2 text-[10px] text-rose-900">
                          {JSON.stringify(reason.entities, null, 2)}
                        </pre>
                      )}
                    </li>
                  ))}
                </ul>
              </div>
            )}

            <div className="grid grid-cols-2 gap-3 sm:grid-cols-3 lg:grid-cols-6">
              <Stat label="Sections" value={String(stats.sections ?? "–")} />
              <Stat label="Teachers" value={String(stats.teachers ?? "–")} />
              <Stat label="Rooms" value={String(stats.rooms ?? "–")} hint={`${stats.lab_rooms ?? 0} lab`} />
              <Stat label="Sessions" value={String(stats.sessions ?? "–")} hint="decision variables" />
              <Stat
                label="Required periods"
                value={String(stats.required_periods ?? "–")}
                hint={`of ${stats.section_capacity ?? "–"} section slots`}
              />
              <Stat
                label="Theory periods"
                value={String(stats.theory_periods ?? "–")}
                hint="no lab blocks"
              />
            </div>

            <Card
              title="Dataset shape"
              subtitle="What the solver will see. A lab block is one variable, theory periods are single-period variables."
            >
              <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
                <Fact label="Days per week" value={stats.days as number | undefined} />
                <Fact label="Periods per day" value={stats.periods as number | undefined} />
                <Fact
                  label="Breaks after"
                  value={
                    Array.isArray(stats.breaks_after) && stats.breaks_after.length
                      ? (stats.breaks_after as number[]).join(", ")
                      : "none"
                  }
                />
                <Fact
                  label="Lab blocks"
                  value={
                    stats.lab_blocks && typeof stats.lab_blocks === "object"
                      ? Object.entries(stats.lab_blocks as Record<string, number>)
                          .map(([size, count]) => `${count} × ${size}p`)
                          .join(", ") || "none"
                      : "none"
                  }
                />
              </div>
              <div className="mt-5 rounded-lg bg-slate-50 p-4 text-xs leading-relaxed text-slate-600">
                <p className="font-semibold text-slate-700">What is checked</p>
                <p className="mt-1">
                  Required periods per teacher vs. available slots and weekly/daily limits; per
                  section totals vs. days × periods; lab periods vs. break-aware lab-room starts;
                  theory periods vs. theory-room capacity; section strength vs. compatible room
                  capacity; lab divisibility.
                </p>
              </div>
            </Card>
          </>
        ) : null}
      </div>
    </div>
  );
}

function Fact({ label, value }: { label: string; value: ReactNode }) {
  return (
    <div>
      <p className="text-[11px] font-semibold uppercase tracking-wide text-slate-400">{label}</p>
      <p className="mt-0.5 text-sm font-medium text-slate-800">{String(value ?? "–")}</p>
    </div>
  );
}
