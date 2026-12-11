import { useEffect, useMemo, useRef, useState } from "react";
import type { ReactNode } from "react";
import { api, errorMessage, errorReasons } from "../api";
import { useApi, dayName } from "../hooks";
import type {
  Assignment,
  Department,
  Reason,
  Room,
  Section,
  Subject,
  Teacher,
  TeacherAvailability,
  TeacherPreference,
  TimeConfig,
} from "../types";
import {
  Button,
  Card,
  EmptyState,
  ErrorBanner,
  Field,
  Input,
  Modal,
  PageHeader,
  Select,
  Spinner,
  SuccessBanner,
  TableShell,
  Tabs,
  Td,
  Th,
} from "../components/ui";

type FieldType = "text" | "number" | "select" | "bool";
interface FieldDef {
  key: string;
  label: string;
  type: FieldType;
  options?: Array<{ value: string; label: string }>;
  step?: string;
  required?: boolean;
  hint?: string;
}
interface ColumnDef {
  key: string;
  label: string;
  // eslint-disable-next-line @typescript-eslint/no-explicit-any
  render?: (row: any) => ReactNode;
}

const TABS = [
  { id: "departments", label: "Departments" },
  { id: "teachers", label: "Teachers" },
  { id: "sections", label: "Sections" },
  { id: "subjects", label: "Subjects" },
  { id: "rooms", label: "Rooms" },
  { id: "assignments", label: "Assignments" },
  { id: "time", label: "Time config" },
  { id: "availability", label: "Availability" },
  { id: "preferences", label: "Preferences" },
];

export function DataEntryPage() {
  const [tab, setTab] = useState("departments");
  const [notice, setNotice] = useState<string | null>(null);
  const [importError, setImportError] = useState<{ error: unknown; reasons: Reason[] } | null>(null);
  const [importSummary, setImportSummary] = useState<Record<string, number> | null>(null);
  const [seeding, setSeeding] = useState(false);
  const [importing, setImporting] = useState(false);
  const fileRef = useRef<HTMLInputElement>(null);

  const departments = useApi<Department[]>("/departments");
  const teachers = useApi<Teacher[]>("/teachers");
  const sections = useApi<Section[]>("/sections");
  const subjects = useApi<Subject[]>("/subjects");
  const rooms = useApi<Room[]>("/rooms");
  const assignments = useApi<Assignment[]>("/teaching-assignments");
  const timeConfig = useApi<TimeConfig>("/time-config");
  const availability = useApi<TeacherAvailability[]>("/teacher-availability");
  const preferences = useApi<TeacherPreference[]>("/teacher-preferences");

  const reloadAll = () => {
    departments.reload();
    teachers.reload();
    sections.reload();
    subjects.reload();
    rooms.reload();
    assignments.reload();
    timeConfig.reload();
    availability.reload();
    preferences.reload();
  };

  const seed = async () => {
    if (!window.confirm("Replace the current academic data with the demo dataset?")) return;
    setSeeding(true);
    setNotice(null);
    try {
      const result = await api.post<{ sections: number; teachers: number; rooms: number }>(
        "/seed/demo",
      );
      setNotice(
        `Demo dataset loaded: ${result.sections} sections, ${result.teachers} teachers, ${result.rooms} rooms.`,
      );
      reloadAll();
    } catch (err) {
      setNotice(errorMessage(err));
    } finally {
      setSeeding(false);
    }
  };

  const upload = async (file: File) => {
    setImporting(true);
    setImportError(null);
    setImportSummary(null);
    try {
      const result = await api.upload<{ ok: boolean; summary: Record<string, number> }>(
        "/import/excel",
        file,
      );
      setImportSummary(result.summary);
      reloadAll();
    } catch (err) {
      setImportError({ error: err, reasons: errorReasons(err) });
    } finally {
      setImporting(false);
      if (fileRef.current) fileRef.current.value = "";
    }
  };

  const deptName = (id: unknown) =>
    departments.data?.find((d) => d.id === Number(id))?.name ?? `#${id}`;
  const teacherName = (id: unknown) =>
    teachers.data?.find((t) => t.id === Number(id))?.name ?? `#${id}`;
  const sectionName = (id: unknown) =>
    sections.data?.find((s) => s.id === Number(id))?.name ?? `#${id}`;
  const subjectName = (id: unknown) => {
    const subject = subjects.data?.find((s) => s.id === Number(id));
    return subject ? `${subject.code} · ${subject.name}` : `#${id}`;
  };

  const deptOptions = (departments.data ?? []).map((d) => ({ value: String(d.id), label: d.name }));
  const teacherOptions = (teachers.data ?? []).map((t) => ({ value: String(t.id), label: t.name }));
  const sectionOptions = (sections.data ?? []).map((s) => ({ value: String(s.id), label: s.name }));
  const subjectOptions = (subjects.data ?? []).map((s) => ({
    value: String(s.id),
    label: `${s.code} · ${s.name}`,
  }));

  const days = timeConfig.data?.days_per_week ?? 5;
  const periods = timeConfig.data?.periods_per_day ?? 8;
  const dayOptions = Array.from({ length: days }, (_, i) => ({
    value: String(i + 1),
    label: dayName(i + 1),
  }));
  const periodOptions = Array.from({ length: periods }, (_, i) => ({
    value: String(i + 1),
    label: `Period ${i + 1}`,
  }));

  const active = useMemo(() => {
    switch (tab) {
      case "teachers":
        return {
          title: "Teachers",
          endpoint: "/teachers",
          data: teachers,
          columns: [
            { key: "name", label: "Name" },
            { key: "email", label: "Email" },
            { key: "department_id", label: "Department", render: (r: Teacher) => deptName(r.department_id) },
            { key: "max_periods_per_day", label: "Max/day" },
            { key: "max_periods_per_week", label: "Max/week" },
          ] as ColumnDef[],
          fields: [
            { key: "name", label: "Name", type: "text", required: true },
            { key: "email", label: "Email", type: "text" },
            { key: "department_id", label: "Department", type: "select", options: deptOptions, required: true },
            { key: "max_periods_per_day", label: "Max periods/day", type: "number", required: true },
            { key: "max_periods_per_week", label: "Max periods/week", type: "number", required: true },
          ] as FieldDef[],
          defaults: { name: "", email: "", department_id: "", max_periods_per_day: 6, max_periods_per_week: 24 },
        };
      case "sections":
        return {
          title: "Sections",
          endpoint: "/sections",
          data: sections,
          columns: [
            { key: "name", label: "Name" },
            { key: "department_id", label: "Department", render: (r: Section) => deptName(r.department_id) },
            { key: "semester", label: "Semester" },
            { key: "strength", label: "Strength" },
          ] as ColumnDef[],
          fields: [
            { key: "name", label: "Name", type: "text", required: true },
            { key: "department_id", label: "Department", type: "select", options: deptOptions, required: true },
            { key: "semester", label: "Semester", type: "number", required: true },
            { key: "strength", label: "Strength", type: "number", required: true },
          ] as FieldDef[],
          defaults: { name: "", department_id: "", semester: 1, strength: 60 },
        };
      case "subjects":
        return {
          title: "Subjects",
          endpoint: "/subjects",
          data: subjects,
          columns: [
            { key: "code", label: "Code" },
            { key: "name", label: "Name" },
            { key: "department_id", label: "Department", render: (r: Subject) => deptName(r.department_id) },
            { key: "is_lab", label: "Type", render: (r: Subject) => (r.is_lab ? "Lab" : "Theory") },
            { key: "periods_per_week", label: "Periods/week" },
            { key: "lab_block_size", label: "Lab block" },
          ] as ColumnDef[],
          fields: [
            { key: "code", label: "Code", type: "text", required: true },
            { key: "name", label: "Name", type: "text", required: true },
            { key: "department_id", label: "Department", type: "select", options: deptOptions, required: true },
            { key: "is_lab", label: "Lab subject", type: "bool" },
            { key: "periods_per_week", label: "Periods per week", type: "number", required: true },
            { key: "lab_block_size", label: "Lab block size", type: "number", required: true },
          ] as FieldDef[],
          defaults: { code: "", name: "", department_id: "", is_lab: false, periods_per_week: 3, lab_block_size: 2 },
        };
      case "rooms":
        return {
          title: "Rooms",
          endpoint: "/rooms",
          data: rooms,
          columns: [
            { key: "name", label: "Name" },
            { key: "capacity", label: "Capacity" },
            { key: "is_lab", label: "Type", render: (r: Room) => (r.is_lab ? "Lab" : "Theory") },
            {
              key: "department_id",
              label: "Department",
              render: (r: Room) => (r.department_id ? deptName(r.department_id) : "Shared"),
            },
          ] as ColumnDef[],
          fields: [
            { key: "name", label: "Name", type: "text", required: true },
            { key: "capacity", label: "Capacity", type: "number", required: true },
            { key: "is_lab", label: "Lab room", type: "bool" },
            {
              key: "department_id",
              label: "Department",
              type: "select",
              options: [{ value: "", label: "Shared / any department" }, ...deptOptions],
            },
          ] as FieldDef[],
          defaults: { name: "", capacity: 60, is_lab: false, department_id: "" },
        };
      case "assignments":
        return {
          title: "Teaching assignments",
          endpoint: "/teaching-assignments",
          data: assignments,
          columns: [
            { key: "subject_id", label: "Subject", render: (r: Assignment) => subjectName(r.subject_id) },
            { key: "section_id", label: "Section", render: (r: Assignment) => sectionName(r.section_id) },
            { key: "teacher_id", label: "Teacher", render: (r: Assignment) => teacherName(r.teacher_id) },
          ] as ColumnDef[],
          fields: [
            { key: "subject_id", label: "Subject", type: "select", options: subjectOptions, required: true },
            { key: "section_id", label: "Section", type: "select", options: sectionOptions, required: true },
            { key: "teacher_id", label: "Teacher", type: "select", options: teacherOptions, required: true },
          ] as FieldDef[],
          defaults: { subject_id: "", section_id: "", teacher_id: "" },
        };
      case "availability":
        return {
          title: "Teacher availability",
          endpoint: "/teacher-availability",
          data: availability,
          columns: [
            { key: "teacher_id", label: "Teacher", render: (r: TeacherAvailability) => teacherName(r.teacher_id) },
            { key: "day", label: "Day", render: (r: TeacherAvailability) => dayName(r.day) },
            { key: "period", label: "Period" },
            { key: "available", label: "Available", render: (r: TeacherAvailability) => (r.available ? "Yes" : "No") },
          ] as ColumnDef[],
          fields: [
            { key: "teacher_id", label: "Teacher", type: "select", options: teacherOptions, required: true },
            { key: "day", label: "Day", type: "select", options: dayOptions, required: true },
            { key: "period", label: "Period", type: "select", options: periodOptions, required: true },
            { key: "available", label: "Available", type: "bool" },
          ] as FieldDef[],
          defaults: { teacher_id: "", day: 1, period: 1, available: false },
        };
      case "preferences":
        return {
          title: "Teacher preferred slots",
          endpoint: "/teacher-preferences",
          data: preferences,
          columns: [
            { key: "teacher_id", label: "Teacher", render: (r: TeacherPreference) => teacherName(r.teacher_id) },
            { key: "day", label: "Day", render: (r: TeacherPreference) => dayName(r.day) },
            { key: "period", label: "Period" },
            { key: "weight", label: "Weight" },
          ] as ColumnDef[],
          fields: [
            { key: "teacher_id", label: "Teacher", type: "select", options: teacherOptions, required: true },
            { key: "day", label: "Day", type: "select", options: dayOptions, required: true },
            { key: "period", label: "Period", type: "select", options: periodOptions, required: true },
            { key: "weight", label: "Weight", type: "number", step: "0.1", required: true },
          ] as FieldDef[],
          defaults: { teacher_id: "", day: 1, period: 1, weight: 1 },
        };
      default:
        return {
          title: "Departments",
          endpoint: "/departments",
          data: departments,
          columns: [
            { key: "name", label: "Name" },
            { key: "code", label: "Code" },
          ] as ColumnDef[],
          fields: [
            { key: "name", label: "Name", type: "text", required: true },
            { key: "code", label: "Code", type: "text" },
          ] as FieldDef[],
          defaults: { name: "", code: "" },
        };
    }
  }, [
    tab,
    departments.data,
    teachers.data,
    sections.data,
    subjects.data,
    rooms.data,
    assignments.data,
    availability.data,
    preferences.data,
    timeConfig.data,
  ]);

  return (
    <div>
      <PageHeader
        title="Data entry"
        description="Manage the academic foundation, import it from Excel, or load a realistic demo dataset. All writes are validated server-side."
        actions={
          <>
            <Button variant="secondary" onClick={() => fileRef.current?.click()} loading={importing}>
              Import Excel
            </Button>
            <Button
              variant="secondary"
              onClick={() => api.download("/import/template", "timetable-template.xlsx")}
            >
              Template
            </Button>
            <Button onClick={seed} loading={seeding}>
              Load demo dataset
            </Button>
            <input
              ref={fileRef}
              type="file"
              accept=".xlsx"
              className="hidden"
              onChange={(event) => {
                const file = event.target.files?.[0];
                if (file) upload(file);
              }}
            />
          </>
        }
      />

      <div className="space-y-4">
        {notice && <SuccessBanner>{notice}</SuccessBanner>}
        {importSummary && (
          <SuccessBanner>
            Import complete.{" "}
            {Object.entries(importSummary)
              .filter(([, value]) => value > 0)
              .map(([key, value]) => `${value} ${key}`)
              .join(", ") || "No new rows (existing rows were updated)."}
          </SuccessBanner>
        )}
        {importError && (
          <ErrorBanner error={importError.error} reasons={importError.reasons} onDismiss={() => setImportError(null)} />
        )}

        <div className="flex flex-wrap items-center justify-between gap-3">
          <Tabs tabs={TABS} value={tab} onChange={setTab} />
        </div>

        {tab === "time" ? (
          <TimeConfigCard config={timeConfig.data} onSaved={() => { timeConfig.reload(); reloadAll(); }} />
        ) : (
          <CrudTab
            key={active.endpoint}
            title={active.title}
            endpoint={active.endpoint}
            data={(active.data.data ?? []) as unknown as Record<string, unknown>[]}
            loading={active.data.loading}
            error={active.data.error}
            reload={active.data.reload}
            columns={active.columns}
            fields={active.fields}
            defaults={active.defaults as Record<string, unknown>}
          />
        )}
      </div>
    </div>
  );
}

function CrudTab({
  title,
  endpoint,
  data,
  loading,
  error,
  reload,
  columns,
  fields,
  defaults,
}: {
  title: string;
  endpoint: string;
  data: Record<string, unknown>[];
  loading: boolean;
  error: unknown;
  reload: () => void;
  columns: ColumnDef[];
  fields: FieldDef[];
  defaults: Record<string, unknown>;
}) {
  const [open, setOpen] = useState(false);
  const [editing, setEditing] = useState<Record<string, unknown> | null>(null);
  const [form, setForm] = useState<Record<string, unknown>>(defaults);
  const [saving, setSaving] = useState(false);
  const [actionError, setActionError] = useState<unknown>(null);

  const startAdd = () => {
    setEditing(null);
    setForm(defaults);
    setActionError(null);
    setOpen(true);
  };
  const startEdit = (row: Record<string, unknown>) => {
    setEditing(row);
    setForm(row);
    setActionError(null);
    setOpen(true);
  };

  const submit = async () => {
    setSaving(true);
    setActionError(null);
    const payload: Record<string, unknown> = {};
    for (const field of fields) {
      const value = form[field.key];
      if (field.type === "number") payload[field.key] = value === "" || value === null ? null : Number(value);
      else if (field.type === "bool") payload[field.key] = Boolean(value);
      else if (field.type === "select" && field.key === "department_id" && value === "") payload[field.key] = null;
      else payload[field.key] = value;
    }
    try {
      if (editing) {
        await api.patch(`${endpoint}/${editing.id}`, payload);
      } else {
        await api.post(endpoint, payload);
      }
      setOpen(false);
      reload();
    } catch (err) {
      setActionError(err);
    } finally {
      setSaving(false);
    }
  };

  const remove = async (row: Record<string, unknown>) => {
    if (!window.confirm(`Delete this ${title.toLowerCase()} record?`)) return;
    try {
      await api.delete(`${endpoint}/${row.id}`);
      reload();
    } catch (err) {
      setActionError(err);
    }
  };

  return (
    <Card
      title={title}
      subtitle={`${data.length} record${data.length === 1 ? "" : "s"}`}
      actions={<Button size="sm" onClick={startAdd}>Add</Button>}
    >
      <div className="space-y-4">
        <ErrorBanner error={error} />
        <ErrorBanner error={actionError} onDismiss={() => setActionError(null)} />
        {loading ? (
          <div className="flex items-center gap-2 py-10 text-sm text-slate-500">
            <Spinner /> Loading {title.toLowerCase()}…
          </div>
        ) : data.length === 0 ? (
          <EmptyState
            title={`No ${title.toLowerCase()} yet`}
            description="Load the demo dataset from the top bar, import an Excel workbook, or add the first record."
            action={<Button onClick={startAdd}>Add record</Button>}
          />
        ) : (
          <TableShell>
            <thead>
              <tr>
                {columns.map((column) => (
                  <Th key={column.key}>{column.label}</Th>
                ))}
                <Th className="text-right">Actions</Th>
              </tr>
            </thead>
            <tbody>
              {data.slice(0, 800).map((row) => (
                <tr key={String(row.id)} className="hover:bg-slate-50/70">
                  {columns.map((column) => (
                    <Td key={column.key}>
                      {column.render ? column.render(row) : String(row[column.key] ?? "–")}
                    </Td>
                  ))}
                  <Td className="text-right">
                    <div className="flex justify-end gap-1">
                      <Button size="sm" variant="ghost" onClick={() => startEdit(row)}>
                        Edit
                      </Button>
                      <Button size="sm" variant="ghost" className="text-rose-600" onClick={() => remove(row)}>
                        Delete
                      </Button>
                    </div>
                  </Td>
                </tr>
              ))}
            </tbody>
          </TableShell>
        )}
        {data.length > 800 && (
          <p className="text-xs text-slate-400">Showing the first 800 rows. Use the API for bulk access.</p>
        )}
      </div>

      <Modal
        open={open}
        title={editing ? `Edit ${title.toLowerCase()}` : `Add ${title.toLowerCase()}`}
        onClose={() => setOpen(false)}
        footer={
          <>
            <Button variant="secondary" onClick={() => setOpen(false)}>
              Cancel
            </Button>
            <Button onClick={submit} loading={saving}>
              Save
            </Button>
          </>
        }
      >
        <div className="grid gap-4 sm:grid-cols-2">
          <div className="sm:col-span-2">
            <ErrorBanner error={actionError} />
          </div>
          {fields.map((field) => (
            <div key={field.key} className={field.key === "name" ? "sm:col-span-2" : ""}>
              <Field label={field.label} hint={field.required ? "(required)" : undefined}>
                {field.type === "select" ? (
                  <Select
                    value={String(form[field.key] ?? "")}
                    onChange={(event) => setForm({ ...form, [field.key]: event.target.value })}
                  >
                    <option value="">Select…</option>
                    {field.options?.map((option) => (
                      <option key={option.value} value={option.value}>
                        {option.label}
                      </option>
                    ))}
                  </Select>
                ) : field.type === "bool" ? (
                  <Select
                    value={String(Boolean(form[field.key]))}
                    onChange={(event) => setForm({ ...form, [field.key]: event.target.value === "true" })}
                  >
                    <option value="false">No</option>
                    <option value="true">Yes</option>
                  </Select>
                ) : (
                  <Input
                    type={field.type === "number" ? "number" : "text"}
                    step={field.step}
                    value={String(form[field.key] ?? "")}
                    onChange={(event) => setForm({ ...form, [field.key]: event.target.value })}
                  />
                )}
              </Field>
            </div>
          ))}
        </div>
      </Modal>
    </Card>
  );
}

function TimeConfigCard({ config, onSaved }: { config: TimeConfig | null; onSaved: () => void }) {
  const [days, setDays] = useState(config?.days_per_week ?? 5);
  const [periods, setPeriods] = useState(config?.periods_per_day ?? 8);
  const [breaks, setBreaks] = useState((config?.break_after_periods ?? [4]).join(", "));
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState<unknown>(null);
  const [saved, setSaved] = useState(false);

  useEffect(() => {
    if (!config) return;
    setDays(config.days_per_week);
    setPeriods(config.periods_per_day);
    setBreaks(config.break_after_periods.join(", "));
  }, [config]);

  const save = async () => {
    setSaving(true);
    setError(null);
    setSaved(false);
    try {
      await api.put("/time-config", {
        days_per_week: Number(days),
        periods_per_day: Number(periods),
        break_after_periods: breaks
          .split(",")
          .map((value) => Number(value.trim()))
          .filter((value) => Number.isFinite(value) && value > 0),
      });
      setSaved(true);
      onSaved();
    } catch (err) {
      setError(err);
    } finally {
      setSaving(false);
    }
  };

  return (
    <Card
      title="Time configuration"
      subtitle="Days, periods and breaks. Lab blocks can never cross a break boundary."
      className="max-w-3xl"
    >
      <div className="grid gap-4 sm:grid-cols-3">
        <Field label="Days per week">
          <Input type="number" min={1} max={7} value={days} onChange={(e) => setDays(Number(e.target.value))} />
        </Field>
        <Field label="Periods per day">
          <Input
            type="number"
            min={1}
            max={12}
            value={periods}
            onChange={(e) => setPeriods(Number(e.target.value))}
          />
        </Field>
        <Field label="Break after periods" hint="comma separated, e.g. 4">
          <Input value={breaks} onChange={(e) => setBreaks(e.target.value)} placeholder="4" />
        </Field>
      </div>
      <div className="mt-5 flex items-center gap-3">
        <Button onClick={save} loading={saving}>
          Save configuration
        </Button>
        {saved && <span className="text-xs font-medium text-emerald-600">Saved.</span>}
      </div>
      <div className="mt-4">
        <ErrorBanner error={error} />
      </div>
    </Card>
  );
}
