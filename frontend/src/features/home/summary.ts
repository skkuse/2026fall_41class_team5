import type { HomeEvent } from '../campus-life/logic';

const day = new Intl.DateTimeFormat('sv-SE', { timeZone: 'Asia/Seoul' });
export const kstDay = (value: string | Date) => day.format(new Date(value));
const epochDay = (value: string | Date) => Date.parse(`${kstDay(value)}T00:00:00Z`) / 86400000;
export const daysUntil = (value: string, now: Date) => Math.round(epochDay(value) - epochDay(now));

/** Monday-based week index in KST (1970-01-05 was a Monday, epoch day 4). */
const week = (value: string | Date) => Math.floor((epochDay(value) - 4) / 7);

const dueAt = (event: HomeEvent) => event.dueAt ?? event.startAt;

const kstClock = new Intl.DateTimeFormat('sv-SE', { timeZone: 'Asia/Seoul', timeStyle: 'short' });
/** An imported date-only entry is stored as 00:00–23:59; its file named no time, so none is shown. */
export const isDateOnly = (event: HomeEvent) =>
  event.provenance === 'user_imported' &&
  event.dueAt !== null &&
  kstDay(event.startAt) === kstDay(event.dueAt) &&
  kstClock.format(new Date(event.startAt)) === '00:00' &&
  kstClock.format(new Date(event.dueAt)) === '23:59';

/** Home numbers, derived only from the events the API returned. */
export function summarize(events: HomeEvent[], now: Date) {
  const future = (event: HomeEvent) => Date.parse(dueAt(event)) >= now.getTime();
  const byDue = (a: HomeEvent, b: HomeEvent) => Date.parse(dueAt(a)) - Date.parse(dueAt(b));
  const assignments = events.filter((e) => e.eventType === 'assignment_due');
  const deadlines = events
    .filter(
      (e) =>
        (e.eventType === 'assignment_due' ||
          e.eventType === 'exam' ||
          (e.eventType === 'personal' && e.dueAt !== null)) &&
        future(e),
    )
    .sort(byDue);
  const nextExam = deadlines.find((e) => e.eventType === 'exam') ?? null;
  const classes = events
    .filter((e) => e.eventType === 'timetable' && kstDay(e.startAt) === kstDay(now))
    .sort((a, b) => Date.parse(a.startAt) - Date.parse(b.startAt));
  return {
    dueToday: assignments.filter((e) => future(e) && daysUntil(dueAt(e), now) === 0),
    weekAssignments: assignments.filter((e) => week(dueAt(e)) === week(now)),
    nextExam,
    deadlines,
    classes,
  };
}

export type Summary = ReturnType<typeof summarize>;

export const dLabel = (value: string, now: Date) => {
  const days = daysUntil(value, now);
  return days === 0 ? 'D-Day' : `D-${days}`;
};

/** Rule-based sentences; no model is involved. */
export function briefingLines(s: Summary, now: Date): [string, string] {
  const head = s.dueToday.length
    ? `오늘 마감인 과제가 ${s.dueToday.length}개 있어요.`
    : s.deadlines.length
      ? `가장 가까운 마감은 ‘${s.deadlines[0].title}’(${dLabel(dueAt(s.deadlines[0]), now)})예요.`
      : '다가오는 마감이 없어요.';
  const exam = s.nextExam
    ? `${s.nextExam.title}까지 ${dLabel(dueAt(s.nextExam), now)}.`
    : '예정된 시험은 없어요.';
  const lessons = s.classes.length
    ? `오늘 시간표에는 수업 ${s.classes.length}개가 담겨 있어요.`
    : '오늘 시간표에 담은 수업은 없어요.';
  return [head, `${exam} ${lessons}`];
}
