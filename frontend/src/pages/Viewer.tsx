import { useEffect, useMemo, useState } from "react";
import { useSearchParams } from "react-router-dom";
import { api, errorMessage } from "../api";
import { useApi, dayName, formatMs, subjectPalette } from "../hooks";
import type {
  Assignment,
  EntryRead,
  Room,
  Section,
  Subject,
  Teacher,
  TimetableSummary,
  ViewResponse,
} from "../types";
import {
  Badge,
  Button,
  Card,
  EmptyState,
  ErrorBanner,
  Field,
  PageHeader,
  Select,
  Spinner,
  Tabs,
} from "../components/ui";

type Mode = "section" | "teacher" | "room";

export function ViewerPage() {
  const [params, setParams] = useSearchParams();
  const initialTt = params.get("tt");
  const [timetableId, setTimetableId] = useState<number | null>(
    initialTt ? Number(initialTt) : null,
  );
  const [mode, setMode] = useState<Mode>("section");
  const [entityId, setEntityId] = useState<number | null>(null);

  const timetables = useApi<TimetableSummary[]>("/timetables");
  const sections = useApi<Section[]>("/sections");
  const teachers = useApi<Teacher[]>("/teachers");
  const rooms = useApi<Room[]>("/rooms");
  const subjects = useApi<Subject[]>("/subjects");
  const assignments = useApi<Assignment[]>("/teaching-assignments");

  const [editing, setEditing] = useState<{ day: number; period: number } | null>(null);
  const [assignId, setAssignId] = useState<number | null>(null);
  const [roomId, setRoomId] = useState<number | null>(null);
  const [saving, setSaving] = useState(false);
  const [saveError, setSaveError] = useState<string | null>(null);

  useEffect(() => {
    if (timetableId === null && timetables.data && timetables.data.length > 0) {
      setTimetableId(timetables.data[0].id);
    }
  }, [timetables.data, timetableId]);

  const entities = useMemo(() => {
    if (mode === "section") return (sections.data ?? []).map((s) => ({ id: s.id, label: s.name }));
    if (mode === "teacher") return (teachers.data ?? []).map((t) => ({ id: t.id, label: t.name }));
    return (rooms.data ?? []).map((r) => ({ id: r.id, label: `${r.name}${r.is_lab ? " (lab)" : ""}` }));
  }, [mode, sections.data, teachers.data, rooms.data]);

  useEffect(() => {
    if (entities.length > 0 && !entities.some((e) => e.id === entityId)) {
      setEntityId(entities[0].id);
    }
  }, [entities, entityId]);

  const viewPath =
    timetableId && entityId
      ? `/timetables/${timetableId}/view?mode=${mode}&entity_id=${entityId}`
      : null;
  const view = useApi<ViewResponse>(viewPath);

  useEffect(() => {
    if (timetableId) {
      params.set("tt", String(timetableId));
      setParams(params, { replace: true });
    }
  }, [timetableId]);

  const current = timetables.data?.find((t) => t.id === timetableId);
  const entityLabel = entities.find((e) => e.id === entityId)?.label ?? "entity";
  const relevantAssignments = (assignments.data ?? []).filter((assignment) => {
    if (mode === "section") return assignment.section_id === entityId;
    if (mode === "teacher") return assignment.teacher_id === entityId;
    return true;
  });

  async function handleSave() {
    if (!editing || !timetableId || !assignId || !roomId) return;
    setSaving(true);
    setSaveError(null);
    try {
      await api.post(`/timetables/${timetableId}/entries`, {
        assignment_id: assignId,
        room_id: roomId,
        day: editing.day,
        period: editing.period,
      });
      setEditing(null);
      setAssignId(null);
      setRoomId(null);
      view.reload();
    } catch (err) {
      setSaveError(errorMessage(err));
    } finally {
      setSaving(false);
    }
  }

  return (
    <div>
      <PageHeader
        title="Timetable viewer"
        description="Read-only grid by section, teacher or room. Conflicts are shown explicitly — a clean timetable never has any."
        actions={
          timetableId ? (
            <>
              <Button
                variant="secondary"
                onClick={() =>
                  api.download(`/timetables/${timetableId}/export/xlsx`, "timetable.xlsx")
                }
              >
                Excel
              </Button>
              <Button
                variant="secondary"
                onClick={() =>
                  api.download(`/timetables/${timetableId}/export/pdf`, "timetable.pdf")
                }
              >
                PDF
              </Button>
            </>
          ) : undefined
        }
      />

      <div className="space-y-5">
        <Card>
          <div className="grid gap-4 lg:grid-cols-[1.4fr_1fr_1fr_auto] lg:items-end">
            <Field label="Timetable">
              <Select
                value={timetableId ?? ""}
                onChange={(event) => setTimetableId(Number(event.target.value))}
              >
                <option value="">Select…</option>
                {(timetables.data ?? []).map((tt) => (
                  <option key={tt.id} value={tt.id}>
                    {tt.name} · {new Date(tt.created_at).toLocaleDateString()}
                  </option>
                ))}
              </Select>
            </Field>
            <Field label="View by">
              <Tabs
                tabs={[
                  { id: "section", label: "Section" },
                  { id: "teacher", label: "Teacher" },
                  { id: "room", label: "Room" },
                ]}
                value={mode}
                onChange={(id) => setMode(id as Mode)}
              />
            </Field>
            <Field label={mode === "section" ? "Section" : mode === "teacher" ? "Teacher" : "Room"}>
              <Select
                value={entityId ?? ""}
                onChange={(event) => setEntityId(Number(event.target.value))}
              >
                <option value="">Select…</option>
                {entities.map((entity) => (
                  <option key={entity.id} value={entity.id}>
                    {entity.label}
                  </option>
                ))}
              </Select>
            </Field>
            <Button variant="secondary" onClick={() => view.reload()} disabled={!viewPath}>
              Refresh
            </Button>
          </div>
        </Card>

        <ErrorBanner error={view.error} />
        <ErrorBanner error={timetables.error} />

        {!timetableId ? (
          <EmptyState
            title="No timetable selected"
            description="Generate a timetable first, then open it here."
          />
        ) : view.loading ? (
          <div className="flex items-center gap-3 rounded-xl border border-slate-200 bg-white p-8 text-sm text-slate-500">
            <Spinner /> Loading grid…
          </div>
        ) : view.data ? (
          <>
            <div className="flex flex-wrap items-center justify-between gap-3">
              <div>
                <h2 className="text-lg font-semibold text-slate-900">
                  {entityLabel}{" "}
                  <span className="text-sm font-normal text-slate-500">
                    ({view.data.mode})
                  </span>
                </h2>
                <p className="text-xs text-slate-500">
                  {current?.solver_used} · seed {current?.seed} · {formatMs(current?.gen_time_ms)} ·
                  generated {current ? new Date(current.created_at).toLocaleString() : ""}
                </p>
              </div>
              <div className="flex flex-wrap gap-2">
                <Badge tone={view.data.conflicts.length === 0 ? "green" : "red"}>
                  {view.data.conflicts.length} conflict{view.data.conflicts.length === 1 ? "" : "s"}
                </Badge>
                <Badge tone="indigo">soft {current?.soft_score.toFixed(2) ?? "–"}</Badge>
                <Badge tone="slate">{current?.entry_count ?? 0} entries</Badge>
              </div>
            </div>

            <Card padded={false} className="overflow-hidden">
              <div className="overflow-x-auto p-4">
                <table className="w-full min-w-[820px] border-collapse text-xs">
                  <thead>
                    <tr>
                      <th className="sticky left-0 z-10 w-28 border border-slate-200 bg-slate-50 px-2 py-2 text-left font-semibold text-slate-500">
                        Day / Period
                      </th>
                      {Array.from({ length: view.data.periods_per_day }, (_, i) => {
                        const period = i + 1;
                        const isAfterBreak = view.data!.break_after_periods.includes(period);
                        return (
                          <th
                            key={period}
                            className={`border border-slate-200 px-2 py-2 text-center font-semibold ${
                              isAfterBreak ? "bg-amber-50 text-amber-700" : "bg-slate-50 text-slate-500"
                            }`}
                          >
                            P{period}
                            {isAfterBreak && (
                              <span className="ml-1 block text-[9px] font-normal">break after</span>
                            )}
                          </th>
                        );
                      })}
                    </tr>
                  </thead>
                  <tbody>
                    {view.data.grid.map((row, dayIndex) => (
                      <tr key={dayIndex}>
                        <th className="sticky left-0 z-10 border border-slate-200 bg-slate-50 px-2 py-2 text-left font-semibold text-slate-600">
                          {dayName(dayIndex + 1)}
                        </th>
                        {row.map((cell, periodIndex) => (
                          <td
                            key={periodIndex}
                            className="border border-slate-200 p-1 align-top"
                            style={{ minWidth: 96, height: 74 }}
                          >
                            {cell ? (
                              <Cell entry={cell} />
                            ) : (
                              <button
                                type="button"
                                onClick={() => {
                                  setEditing({
                                    day: dayIndex + 1,
                                    period: periodIndex + 1,
                                  });
                                  setAssignId(null);
                                  setRoomId(null);
                                  setSaveError(null);
                                }}
                                className="flex h-full w-full items-center justify-center rounded-md border border-dashed border-slate-200 text-slate-300 transition hover:border-indigo-300 hover:bg-indigo-50 hover:text-indigo-500"
                                title="Add class"
                              >
                                +
                              </button>
                            )}
                          </td>
                        ))}
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            </Card>

            {view.data.subjects.length > 0 && (
              <Card title="Legend" subtitle="Subject colours used in this view">
                <div className="flex flex-wrap gap-2">
                  {view.data.subjects.map((subject) => {
                    const palette = subjectPalette(subject.id);
                    return (
                      <span
                        key={subject.id}
                        className="inline-flex items-center gap-2 rounded-full border px-3 py-1 text-xs"
                        style={{ background: palette.background, borderColor: palette.border }}
                      >
                        <span className="font-semibold">{subject.code}</span>
                        <span className="text-slate-600">{subject.name}</span>
                      </span>
                    );
                  })}
                </div>
              </Card>
            )}

            {view.data.conflicts.length > 0 && (
              <Card title="Conflicts" subtitle="Any row here is a bug — hard constraints should forbid it.">
                <ul className="space-y-2 text-sm">
                  {view.data.conflicts.map((conflict, index) => (
                    <li key={index} className="rounded-lg bg-rose-50 px-3 py-2 text-rose-800">
                      <code className="mr-2 rounded bg-rose-100 px-1.5 py-0.5 text-[10px] font-bold">
                        {conflict.kind}
                      </code>
                      {dayName(conflict.day)} period {conflict.period} — entries{" "}
                      {conflict.entry_ids.join(", ")}
                    </li>
                  ))}
                </ul>
              </Card>
            )}
          </>
        ) : null}
      </div>

      {editing && (
        <div className="fixed inset-0 z-50 flex items-center justify-center bg-slate-900/40 p-4">
          <div className="w-full max-w-md rounded-xl border border-slate-200 bg-white p-5 shadow-xl">
            <div className="mb-4 flex items-center justify-between">
              <h3 className="text-base font-semibold text-slate-900">
                Add class — Day {editing.day}, P{editing.period}
              </h3>
              <button
                type="button"
                onClick={() => setEditing(null)}
                className="rounded-md px-2 py-1 text-sm text-slate-500 hover:bg-slate-100"
              >
                ✕
              </button>
            </div>

            <div className="space-y-4">
              <Field label="Assignment">
                <Select
                  value={assignId ?? ""}
                  onChange={(event) => setAssignId(Number(event.target.value))}
                >
                  <option value="">Select assignment…</option>
                  {relevantAssignments.map((a) => {
                    const subject = (subjects.data ?? []).find(
                      (s) => s.id === a.subject_id,
                    );
                    const section = (sections.data ?? []).find(
                      (s) => s.id === a.section_id,
                    );
                    const teacher = (teachers.data ?? []).find(
                      (t) => t.id === a.teacher_id,
                    );
                    return (
                      <option key={a.id} value={a.id}>
                        {subject?.code ?? `Subject ${a.subject_id}`} ·{" "}
                        {section?.name ?? `Section ${a.section_id}`} ·{" "}
                        {teacher?.name ?? `Teacher ${a.teacher_id}`}
                      </option>
                    );
                  })}
                </Select>
              </Field>

              <Field label="Room">
                <Select
                  value={roomId ?? ""}
                  onChange={(event) => setRoomId(Number(event.target.value))}
                >
                  <option value="">Select room…</option>
                  {(rooms.data ?? []).map((room) => (
                    <option key={room.id} value={room.id}>
                      {room.name} {room.is_lab ? "(lab)" : ""} · cap {room.capacity}
                    </option>
                  ))}
                </Select>
              </Field>

              {saveError && (
                <p className="rounded-md bg-rose-50 px-3 py-2 text-sm text-rose-700">
                  {saveError}
                </p>
              )}

              <div className="flex justify-end gap-2">
                <Button
                  variant="secondary"
                  onClick={() => setEditing(null)}
                  disabled={saving}
                >
                  Cancel
                </Button>
                <Button
                  onClick={handleSave}
                  disabled={saving || !assignId || !roomId}
                >
                  {saving ? "Saving…" : "Add entry"}
                </Button>
              </div>
            </div>
          </div>
        </div>
      )}
    </div>
  );
}

function Cell({ entry }: { entry: EntryRead }) {
  const palette = subjectPalette(entry.subject_id);
  const isBlockStart = entry.block_size > 1 && entry.block_index === 0;
  return (
    <div
      className="h-full rounded-md border p-1.5 text-[11px] leading-tight"
      style={{ background: palette.background, borderColor: palette.border }}
    >
      <p className="font-semibold text-slate-800">{entry.subject_code}</p>
      {entry.is_lab && (
        <span className="mt-0.5 inline-block rounded bg-white/70 px-1 text-[9px] font-semibold text-slate-600">
          LAB {entry.block_size}p
        </span>
      )}
      <p className="mt-1 truncate text-slate-600" title={entry.teacher_name}>
        {entry.teacher_name}
      </p>
      <p className="truncate text-slate-500" title={entry.room_name}>
        {entry.room_name}
      </p>
      {entry.section_name && (
        <p className="truncate text-[10px] text-slate-400">{entry.section_name}</p>
      )}
      {isBlockStart && <span className="sr-only">Block continues</span>}
    </div>
  );
}
