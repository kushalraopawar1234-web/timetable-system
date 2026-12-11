export interface Department {
  id: number;
  name: string;
  code?: string | null;
}
export interface Teacher {
  id: number;
  name: string;
  email?: string | null;
  department_id: number;
  max_periods_per_day: number;
  max_periods_per_week: number;
}
export interface Section {
  id: number;
  name: string;
  department_id: number;
  semester: number;
  strength: number;
}
export interface Subject {
  id: number;
  code: string;
  name: string;
  department_id: number;
  is_lab: boolean;
  periods_per_week: number;
  lab_block_size: number;
}
export interface Room {
  id: number;
  name: string;
  capacity: number;
  is_lab: boolean;
  department_id?: number | null;
}
export interface Assignment {
  id: number;
  subject_id: number;
  section_id: number;
  teacher_id: number;
}
export interface TeacherAvailability {
  id: number;
  teacher_id: number;
  day: number;
  period: number;
  available: boolean;
}
export interface TeacherPreference {
  id: number;
  teacher_id: number;
  day: number;
  period: number;
  weight: number;
}
export interface TimeConfig {
  days_per_week: number;
  periods_per_day: number;
  break_after_periods: number[];
}

export interface Reason {
  code: string;
  message: string;
  entities: Array<Record<string, unknown>>;
}

export interface ValidationReport {
  ok: boolean;
  reasons: Reason[];
  stats: Record<string, number | string | Record<string, number>>;
}

export interface TimetableSummary {
  id: number;
  name: string;
  created_at: string;
  status: string;
  solver_used: string;
  gen_time_ms: number;
  hard_violations: number;
  soft_score: number;
  seed: number;
  config_snapshot?: Record<string, unknown>;
  notes?: string | null;
  entry_count?: number;
}

export interface EntryRead {
  id: number;
  assignment_id: number;
  teacher_id: number;
  teacher_name: string;
  section_id: number;
  section_name: string;
  subject_id: number;
  subject_code: string;
  subject_name: string;
  is_lab: boolean;
  room_id: number;
  room_name: string;
  day: number;
  period: number;
  block_id?: string | null;
  block_index?: number | null;
  block_size: number;
}

export interface ViewResponse {
  timetable: TimetableSummary;
  mode: "section" | "teacher" | "room";
  entity_id: number;
  days_per_week: number;
  periods_per_day: number;
  break_after_periods: number[];
  grid: Array<Array<EntryRead | null>>;
  subjects: Array<{ id: number; code: string; name: string }>;
  conflicts: Array<{
    kind: string;
    entity_id: number;
    day: number;
    period: number;
    entry_ids: number[];
  }>;
}

export interface GenerateResponse {
  ok: boolean;
  timetable: TimetableSummary;
  metrics: {
    hard_violations: number;
    soft_score: number;
    soft_breakdown: {
      total: number;
      components: Record<string, { raw: number; weight: number; weighted: number }>;
      raw: Record<string, number>;
    };
    gen_time_ms: number;
    solver: string;
    seed: number;
    entries: number;
    stats: Record<string, unknown>;
  };
}

export interface Job {
  id: string;
  kind: string;
  status: "pending" | "running" | "done" | "failed";
  timetable_id?: number | null;
  result?: {
    timetable_id: number;
    metrics: GenerateResponse["metrics"];
  } | null;
  error?: { reasons: Reason[] } | null;
  created_at: string;
  updated_at: string;
}

export interface OptimizeResponse {
  ok: boolean;
  timetable_id: number;
  score_before: number;
  score_after: number;
  improvement: number;
  breakdown_before: {
    total: number;
    components: Record<string, { raw: number; weight: number; weighted: number }>;
  };
  breakdown_after: OptimizeResponse["breakdown_before"];
  stats: Record<string, number>;
  timetable: TimetableSummary;
}

export interface DiffEntry {
  assignment_id: number;
  subject_id: number;
  subject_code: string;
  section_id: number;
  section_name: string;
  teacher_id: number;
  teacher_name: string;
  day: number;
  period: number;
  room_id: number;
  room_name: string;
  block_id?: string | null;
}

export interface AbsenceResponse {
  ok: boolean;
  dry_run: boolean;
  timetable_id: number;
  diff: {
    removed: DiffEntry[];
    added: DiffEntry[];
    unresolved: Array<Record<string, unknown> & { message?: string }>;
    substituted: Array<Record<string, unknown>>;
    reason?: string | null;
  };
  hard_violations: number;
  soft_score_before: number;
  soft_score_after: number;
  reasons?: Reason[];
}

export interface BenchmarkRow {
  departments: number;
  sections: number;
  solver: string;
  variables: number;
  ok: boolean;
  gen_time_ms: number;
  hard_violations: number | null;
  soft_before: number | null;
  soft_after: number | null;
  optimize_ms: number;
  nodes: number | null;
  reason: string | null;
}

export interface BenchmarkResponse {
  rows: BenchmarkRow[];
  meta: {
    note: string;
    timeout_s: number;
    seed: number;
    rows: number;
    manual_effort_estimate_hours: number;
  };
}

export interface SoftWeights {
  consecutive: number;
  preference: number;
  balance: number;
  idle_gap: number;
  same_subject_same_day: number;
}

export interface SettingsResponse {
  soft_weights: SoftWeights;
}
