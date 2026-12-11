import periodsJson from '../../../../contracts/periods.json';
import type { components } from '../../lib/api-types.gen';

type S = components['schemas'];
export type Day = S['Slot']['day'];
export const DAYS: Day[] = ['MON', 'TUE', 'WED', 'THU', 'FRI'];
export const GRID_PERIODS = Array.from({ length: 12 }, (_, index) => index + 1);
export const DAY_LABEL: Record<Day, string> = {
  MON: '월',
  TUE: '화',
  WED: '수',
  THU: '목',
  FRI: '금',
};
export const SAVE_EXISTS_CODE = 'SAVED_TIMETABLE_EXISTS';
export const COMPLETED_REQUIRED_CODE = 'COMPLETED_COURSES_REQUIRED';
/** Enrolled student without a transcript: the backend warns in notes (team decision instead of a 409). */
export const transcriptMissing = (notes: string[]): boolean =>
  notes.some((n) => n.includes('transcript: missing'));
/** A 409 for an existing saved timetable asks overwrite/append; any other error is shown as an error. */
export const asksSaveMode = (code: string | undefined): boolean => code === SAVE_EXISTS_CODE;

/** 409 COURSE_CHANGED: a course closed/moved after generation; the UI lists them and offers to regenerate. */
export const COURSE_CHANGED_CODE = 'COURSE_CHANGED';
export const changedCourses = (
  code: string | undefined,
  fields: { message: string }[] = [],
): string[] | null => (code === COURSE_CHANGED_CODE ? fields.map((f) => f.message) : null);

/** Single source: contracts/periods.json (data-derived 75-minute blocks; official SKKU table unconfirmed, DG-8). */
const PERIOD_TABLE = periodsJson.periods;
const clockOf = (period: number, field: 'start' | 'end') =>
  PERIOD_TABLE.find((row) => row.period === period)?.[field];
/** "09:00~11:45"; unknown periods give '시각 미정' instead of throwing. */
export const periodClock = (start: number, end: number) => {
  const from = clockOf(start, 'start');
  const to = clockOf(end, 'end');
  return from && to ? `${from}~${to}` : '시각 미정';
};

/** Graduation items the credit bars cannot show (required courses, 택1, checks); the backend marks the notes. */
export const GRADUATION_TODO_MARK = '(graduation: todo)';
export type TodoKind = 'required' | 'choice' | 'check' | 'unverified' | 'info';
export interface GraduationTodo {
  kind: TodoKind;
  text: string;
}
const TODO_PREFIX: [string, TodoKind][] = [
  ['남은 필수과목', 'required'],
  ['택1 필수', 'choice'],
  ['선택 필수', 'choice'],
  ['직접 확인', 'check'],
  ['확인 못 한 값', 'unverified'],
];
export const splitGraduationTodos = (
  notes: string[],
): { todos: GraduationTodo[]; rest: string[] } => {
  const todos: GraduationTodo[] = [];
  const rest: string[] = [];
  for (const note of notes) {
    if (!note.endsWith(GRADUATION_TODO_MARK)) {
      rest.push(note);
      continue;
    }
    const text = note.slice(0, -GRADUATION_TODO_MARK.length).trim();
    const kind = TODO_PREFIX.find(([prefix]) => text.startsWith(prefix))?.[1] ?? 'info';
    todos.push({ kind, text });
  }
  return { todos, rest };
};

export type DataSource = 'real' | 'synthetic' | 'unknown';
/** The backend labels the course source in parsedConditions.notes (no contract field for it yet). */
export const dataSourceOf = (notes: string[]): DataSource =>
  notes.some((n) => n.includes('source: real:'))
    ? 'real'
    : notes.some((n) => n.includes('source: synthetic'))
      ? 'synthetic'
      : 'unknown';

/** User-toggled chips are authoritative; otherwise send [] so the natural-language request applies. */
export const effectiveFreeDays = (touched: boolean, selected: Day[]): Day[] =>
  touched ? selected : [];

export const toggleDay = (current: Day[], day: Day): Day[] =>
  current.includes(day) ? current.filter((d) => d !== day) : [...current, day];

export interface DayEntry {
  courseId: string;
  courseName: string;
  startPeriod: number;
  endPeriod: number;
}

export const gridEntriesForPeriod = (entries: DayEntry[], period: number): DayEntry[] =>
  entries.filter((entry) => entry.startPeriod === period);

export const courseTone = (courseId: string): string => {
  const tones = ['bg-brand-soft', 'bg-sage/30', 'bg-accent/10', 'bg-warn/15', 'bg-danger/10'];
  let hash = 0;
  for (const char of courseId) hash = (hash * 31 + char.charCodeAt(0)) % tones.length;
  return tones[hash];
};

export function hasScheduleConflict(courses: Array<{ schedule: S['Slot'][] }>): boolean {
  const slots = courses.flatMap((course) => course.schedule);
  return slots.some((slot, index) =>
    slots
      .slice(index + 1)
      .some(
        (other) =>
          slot.day === other.day &&
          slot.startPeriod < other.endPeriod &&
          other.startPeriod < slot.endPeriod,
      ),
  );
}

export function groupByDay(
  courses: Array<{ courseId: string; courseName: string; schedule: S['Slot'][] }>,
): Array<{ day: Day; entries: DayEntry[] }> {
  return DAYS.map((day) => ({
    day,
    entries: courses
      .flatMap((c) =>
        c.schedule
          .filter((s) => s.day === day)
          .map((s) => ({
            courseId: c.courseId,
            courseName: c.courseName,
            startPeriod: s.startPeriod,
            endPeriod: s.endPeriod,
          })),
      )
      .sort((a, b) => a.startPeriod - b.startPeriod),
  }));
}

/** Mirrors backend reviews.MIN_REVIEWS (rule-based summary, never an LLM or raw review). */
export const MIN_REVIEWS = 3;

/** Backend marks verified AI summaries with this prefix (ReviewSummary has no source field). */
export const AI_SUMMARY_PREFIX = 'AI 요약 · ';

export const isAiSummary = (summary = ''): boolean => summary.startsWith(AI_SUMMARY_PREFIX);

/** Summary text without the AI marker (the chip already says it). */
export const summaryBody = (summary: string): string =>
  isAiSummary(summary) ? summary.slice(AI_SUMMARY_PREFIX.length) : summary;

/** "보통 (…) · 지표: 별점 4.3/5 · 과제 40% · 팀플 10% · 시험 60%" -> card indicators + the plain workload text. */
export const REVIEW_METRICS_MARK = '지표:';
export interface ReviewMetrics {
  rating: number | null;
  loads: { label: string; percent: number }[];
  workload: string;
}
export const reviewMetrics = (workload: string): ReviewMetrics | null => {
  const at = workload.indexOf(REVIEW_METRICS_MARK);
  if (at < 0) return null;
  const parts = workload
    .slice(at + REVIEW_METRICS_MARK.length)
    .split('·')
    .map((p) => p.trim());
  let rating: number | null = null;
  const loads: { label: string; percent: number }[] = [];
  for (const part of parts) {
    const star = /^별점 ([\d.]+)\/5$/.exec(part);
    const load = /^(\S+) (\d+)%$/.exec(part);
    if (star) rating = Number(star[1]);
    else if (load) loads.push({ label: load[1], percent: Math.min(100, Number(load[2])) });
  }
  return { rating, loads, workload: workload.slice(0, at).replace(/[\s·]+$/, '') };
};

export function reviewChip(
  count: number,
  summary = '',
): { text: string; insufficient: boolean; ai: boolean } {
  if (count < MIN_REVIEWS)
    return { text: `후기 부족 · 후기 ${count}개`, insufficient: true, ai: false };
  return isAiSummary(summary)
    ? { text: `AI 요약 · 후기 ${count}개`, insufficient: false, ai: true }
    : { text: `규칙 기반 요약 · 후기 ${count}개`, insufficient: false, ai: false };
}

/** Periods shown in the avoid-slot picker (contracts/periods.json). */
export const PICKER_PERIODS = PERIOD_TABLE.map((row) => row.period);
export const REQUEST_MAX = 500; // mirrors TimetableRequest.request max_length

export const cellKey = (day: Day, period: number) => `${day}-${period}`;

export const toggleCell = (cells: string[], key: string): string[] =>
  cells.includes(key) ? cells.filter((c) => c !== key) : [...cells, key];

/** Selected grid cells -> avoidSlots; consecutive periods on one day become one slot. */
export function slotsFromCells(cells: string[]): S['Slot'][] {
  const slots: S['Slot'][] = [];
  for (const day of DAYS) {
    const periods = cells
      .filter((c) => c.startsWith(`${day}-`))
      .map((c) => Number(c.slice(day.length + 1)))
      .sort((a, b) => a - b);
    for (const period of periods) {
      const last = slots[slots.length - 1];
      if (last && last.day === day && last.endPeriod === period - 1) last.endPeriod = period;
      else slots.push({ day, startPeriod: period, endPeriod: period });
    }
  }
  return slots;
}

/** Clipboard text for the course-registration cart: one "CODE-SECTION 과목명" line per course. */
export const planCopyText = (
  courses: Array<{ courseCode: string; section: string; courseName: string }>,
): string => courses.map((c) => `${c.courseCode}-${c.section} ${c.courseName}`).join('\n');

/** Saved timetables carry only "CODE-SECTION" codes (no names in the API). */
export const savedCopyText = (codes: string[]): string => codes.join('\n');

/** One class meeting on the clock (minutes since 00:00), as Everytime draws it. */
export interface ClockBlock {
  courseId: string;
  courseName: string;
  day: Day;
  start: number;
  end: number;
}
export type CatalogTime = { day: string; start: string; end: string };
const KO_DAY: Record<string, Day> = { 월: 'MON', 화: 'TUE', 수: 'WED', 목: 'THU', 금: 'FRI' };
const toMinutes = (hhmm: string) => {
  const [h, m] = hhmm.split(':').map(Number);
  return h * 60 + m;
};
export const clockText = (minute: number) =>
  `${String(Math.floor(minute / 60)).padStart(2, '0')}:${String(minute % 60).padStart(2, '0')}`;

/** Period -> minutes; past the table the same 90-minute cadence continues (backend slots.py). */
export const periodMinutes = (start: number, end: number): [number, number] => {
  const from = clockOf(start, 'start');
  const to = clockOf(end, 'end');
  return [
    from ? toMinutes(from) : 540 + 90 * (start - 1),
    to ? toMinutes(to) : 540 + 90 * (end - 1) + 75,
  ];
};

/**
 * Real clock blocks of plan courses. The API Slot is period-based, so exact times come from the catalog
 * (`real`, keyed by courseId); a course missing there falls back to the clock of its periods.
 */
export function clockBlocks(
  courses: Array<{ courseId: string; courseName: string; schedule: S['Slot'][] }>,
  real: Record<string, CatalogTime[]>,
): ClockBlock[] {
  return courses.flatMap((c) => {
    const exact = (real[c.courseId] ?? []).filter((t) => KO_DAY[t.day]);
    if (exact.length)
      return exact.map((t) => ({
        courseId: c.courseId,
        courseName: c.courseName,
        day: KO_DAY[t.day],
        start: toMinutes(t.start),
        end: toMinutes(t.end),
      }));
    const seen = new Set<string>();
    return c.schedule.flatMap((s) => {
      const [start, end] = periodMinutes(s.startPeriod, s.endPeriod);
      const key = `${s.day}-${start}-${end}`;
      if (seen.has(key)) return [];
      seen.add(key);
      return [{ courseId: c.courseId, courseName: c.courseName, day: s.day, start, end }];
    });
  });
}

export const hasClockConflict = (blocks: ClockBlock[]): boolean =>
  blocks.some((a, i) =>
    blocks
      .slice(i + 1)
      .some(
        (b) => a.courseId !== b.courseId && a.day === b.day && a.start < b.end && b.start < a.end,
      ),
  );
