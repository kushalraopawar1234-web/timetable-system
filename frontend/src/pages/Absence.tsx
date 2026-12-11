import { useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { api, errorReasons } from "../api";
import { dayName, nextMondayISO, todayISO, useApi } from "../hooks";
import type { AbsenceResponse, Reason, Teacher, TimetableSummary } from "../types";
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
  Stat,
  SuccessBanner,
  TableShell,
  Td,
  Th,
} from "../components/ui";

export function AbsencePage() {
  const [timetableId, setTimetableId] = useState<number | null>(null);
  const [teacherId, setTeacherId] = useState<number | null>(null);
  const [dayFrom, setDayFrom] = useState(nextMondayISO());
  const [dayTo, setDayTo] = useState(nextMondayISO());
  const [reason, setReason] = useState("Medical leave");
  const [running, setRunning] = useState(false);
  const [applying, setApplying] = useState(false);
  const [error, setError] = useState<unknown>(null);
  const [reasons, setReasons] = useState<Reason[]>([]);
  const [preview, setPreview] = useState<AbsenceResponse | null>(null);
  const [applied, setApplied] = useState(false);

  const timetables = useApi<TimetableSummary[]>("/timetables");
  const teachers = useApi<Teacher[]>("/teachers");

  useEffect(() => {
    if (timetableId === null && timetables.data && timetables.data.length > 0) {
      setTimetableId(timetables.data[0].id);
    }
  }, [timetables.data, timetableId]);
  useEffect(() => {
    if (teacherId === null && teachers.data && teachers.data.length > 0) {
      setTeacherId(teachers.data[0].id);
    }
  }, [teachers.data, teacherId]);

  const weekday = (iso: string) => {
    const date = new Date(`${iso}T00:00:00`);
    return Number.isNaN(date.getTime()) ? "–" : dayName(date.getDay() === 0 ? 7 : date.getDay());
  };

  const payload = {
    teacher_id: teacherId,
    day_from: dayFrom,
    day_to: dayTo,
    reason,
  };

  const run = async (dry_run: boolean) => {
    if (!timetableId || !teacherId) return;
    dry_run ? setRunning(true) : setApplying(true);
    setError(null);
    setReasons([]);
    setApplied(false);
    if (dry_run) setPreview(null);
    try {
      const response = await api.post<AbsenceResponse>(`/timetables/${timetableId}/absence`, {
        ...payload,
        dry_run,
      });
      setPreview(response);
      if (!dry_run && response.ok) {
        setApplied(true);
        timetables.reload();
      }
      if (!response.ok) {
        setError(new Error("The absence patch is not feasible; nothing was applied."));
        setReasons(response.reasons ?? []);
      }
    } catch (err) {
      setError(err);
      setReasons(errorReasons(err));
    } finally {
      setRunning(false);
      setApplying(false);
    }
  };

  return (
    <div>
      <PageHeader
        title="Teacher absence"
        description="Only the absent teacher's sessions on the affected weekdays are re-solved; everything else is locked. Same-department substitutes are tried, then the user sees a precise diff."
        actions={
          preview?.ok && !applied ? (
            <Button onClick={() => run(false)} loading={applying} variant="danger">
              Apply patch
            </Button>
          ) : undefined
        }
      />

      <div className="grid gap-5 lg:grid-cols-[380px_1fr]">
        <Card title="Absence details">
          <div className="space-y-4">
            <Field label="Timetable">
              <Select
                value={timetableId ?? ""}
                onChange={(event) => setTimetableId(Number(event.target.value))}
              >
                <option value="">Select…</option>
                {(timetables.data ?? []).map((tt) => (
                  <option key={tt.id} value={tt.id}>
                    {tt.name}
                  </option>
                ))}
              </Select>
            </Field>
            <Field label="Absent teacher">
              <Select
                value={teacherId ?? ""}
                onChange={(event) => setTeacherId(Number(event.target.value))}
              >
                <option value="">Select…</option>
                {(teachers.data ?? []).map((teacher) => (
                  <option key={teacher.id} value={teacher.id}>
                    {teacher.name}
                  </option>
                ))}
              </Select>
            </Field>
            <div className="grid grid-cols-2 gap-3">
              <Field label="From" hint={weekday(dayFrom)}>
                <Input type="date" value={dayFrom} onChange={(event) => setDayFrom(event.target.value)} />
              </Field>
              <Field label="To" hint={weekday(dayTo)}>
                <Input type="date" value={dayTo} onChange={(event) => setDayTo(event.target.value)} />
              </Field>
            </div>
            <Field label="Reason">
              <Input value={reason} onChange={(event) => setReason(event.target.value)} />
            </Field>
            <div className="flex flex-wrap gap-2">
              <Button onClick={() => run(true)} loading={running} className="flex-1">
                Preview diff
              </Button>
              <Button variant="secondary" onClick={() => { setDayFrom(todayISO()); setDayTo(todayISO()); }}>
                Today
              </Button>
            </div>
            <p className="text-[11px] leading-relaxed text-slate-400">
              Preview performs the full solve but rolls back. Apply persists only when the patched
              timetable has zero hard violations and every affected session is covered.
            </p>
          </div>
        </Card>

        <div className="space-y-5">
          <ErrorBanner error={error} reasons={reasons} onDismiss={() => setError(null)} />
          {applied && (
            <SuccessBanner>
              <span className="font-semibold">Patch applied.</span> The absence was recorded and the
              timetable updated. <Link className="underline" to={`/viewer?tt=${timetableId}`}>Open viewer</Link>
            </SuccessBanner>
          )}

          {!preview ? (
            <EmptyState
              title="No preview yet"
              description="Choose a teacher and date range, then preview the diff. Nothing is written until you apply."
            />
          ) : (
            <>
              <div className="grid grid-cols-2 gap-3 lg:grid-cols-4">
                <Stat label="Status" value={preview.ok ? "Feasible" : "Needs attention"} tone={preview.ok ? "good" : "bad"} />
                <Stat label="Hard violations" value={preview.hard_violations} tone={preview.hard_violations === 0 ? "good" : "bad"} />
                <Stat label="Sessions affected" value={preview.diff.removed.length} />
                <Stat
                  label="Soft score"
                  value={`${preview.soft_score_before.toFixed(1)} → ${preview.soft_score_after.toFixed(1)}`}
                  hint="lower is better"
                />
              </div>

              {preview.diff.removed.length === 0 ? (
                <Card>
                  <p className="text-sm text-slate-600">
                    {String(preview.diff.reason ?? "No sessions fall on the affected weekdays.")}
                  </p>
                </Card>
              ) : (
                <Card
                  title="Diff"
                  subtitle={`${preview.diff.removed.length} removed · ${preview.diff.added.length} added · ${preview.diff.unresolved.length} unresolved`}
                >
                  <TableShell>
                    <thead>
                      <tr>
                        <Th>Change</Th>
                        <Th>Section</Th>
                        <Th>Subject</Th>
                        <Th>Teacher</Th>
                        <Th>Slot</Th>
                        <Th>Room</Th>
                      </tr>
                    </thead>
                    <tbody>
                      {preview.diff.removed.map((entry, index) => (
                        <tr key={`removed-${index}`} className="bg-rose-50/40">
                          <Td><Badge tone="red">removed</Badge></Td>
                          <Td>{entry.section_name}</Td>
                          <Td>{entry.subject_code}</Td>
                          <Td>{entry.teacher_name}</Td>
                          <Td>{dayName(entry.day)} P{entry.period}</Td>
                          <Td>{entry.room_name}</Td>
                        </tr>
                      ))}
                      {preview.diff.added.map((entry, index) => (
                        <tr key={`added-${index}`} className="bg-emerald-50/40">
                          <Td><Badge tone="green">added</Badge></Td>
                          <Td>{entry.section_name}</Td>
                          <Td>{entry.subject_code}</Td>
                          <Td>{entry.teacher_name}</Td>
                          <Td>{dayName(entry.day)} P{entry.period}</Td>
                          <Td>{entry.room_name}</Td>
                        </tr>
                      ))}
                    </tbody>
                  </TableShell>

                  {preview.diff.substituted.length > 0 && (
                    <div className="mt-4 space-y-1.5">
                      <p className="text-xs font-semibold uppercase tracking-wide text-slate-400">
                        Substitutions
                      </p>
                      {preview.diff.substituted.map((item, index) => (
                        <p key={index} className="rounded-lg bg-slate-50 px-3 py-2 text-xs text-slate-700">
                          {String(item.subject_code ?? "")} ({String(item.section_name ?? "")}):{" "}
                          <span className="font-medium">{String(item.from_teacher ?? "")}</span> →{" "}
                          <span className="font-medium text-indigo-700">{String(item.to_teacher ?? "")}</span>{" "}
                          on {dayName(Number(item.day ?? 1))} P{String(item.period ?? "")}
                        </p>
                      ))}
                    </div>
                  )}

                  {preview.diff.unresolved.length > 0 && (
                    <div className="mt-4 rounded-lg border border-amber-200 bg-amber-50 p-3 text-xs text-amber-800">
                      <p className="font-semibold">{preview.diff.unresolved.length} unresolved session(s)</p>
                      <ul className="mt-1 list-disc pl-4">
                        {preview.diff.unresolved.map((item, index) => (
                          <li key={index}>{String(item.message ?? "No legal substitute slot.")}</li>
                        ))}
                      </ul>
                    </div>
                  )}
                </Card>
              )}
            </>
          )}
        </div>
      </div>
    </div>
  );
}
