import { isDateOnly } from '../home/summary';
import type { HomeEvent } from '../campus-life/logic';

const day = new Intl.DateTimeFormat('sv-SE', { timeZone: 'Asia/Seoul' });
const clock = new Intl.DateTimeFormat('ko-KR', {
  timeZone: 'Asia/Seoul',
  hour: '2-digit',
  minute: '2-digit',
  hour12: false,
});

export type CalendarDay = { date: string; inMonth: boolean; events: HomeEvent[] };

/** The calendar shows deadlines, exams and personal entries; today's classes live on the timetable. */
export const calendarEvents = (events: HomeEvent[]) =>
  events.filter((e) => e.eventType !== 'timetable');

/** KST calendar day an event belongs to: the due day, or the start day when it has none. */
export const eventDay = (event: HomeEvent) => day.format(new Date(event.dueAt ?? event.startAt));

export const pad = (n: number) => String(n).padStart(2, '0');
export const monthKey = (year: number, month: number) => `${year}-${pad(month)}`;
export const shiftMonth = (year: number, month: number, by: number): [number, number] => {
  const index = year * 12 + (month - 1) + by;
  return [Math.floor(index / 12), (index % 12) + 1];
};

/** Weeks (Sunday first) covering the month, with each day's events ordered by time. */
export function monthGrid(year: number, month: number, events: HomeEvent[]): CalendarDay[][] {
  const byDay = new Map<string, HomeEvent[]>();
  for (const event of calendarEvents(events)) {
    const key = eventDay(event);
    byDay.set(key, [...(byDay.get(key) ?? []), event]);
  }
  const first = new Date(Date.UTC(year, month - 1, 1));
  const length = new Date(Date.UTC(year, month, 0)).getUTCDate();
  const cells: CalendarDay[] = [];
  const add = (date: Date, inMonth: boolean) => {
    const key = `${date.getUTCFullYear()}-${pad(date.getUTCMonth() + 1)}-${pad(date.getUTCDate())}`;
    const list = (byDay.get(key) ?? []).sort(
      (a, b) =>
        (a.dueAt ?? a.startAt).localeCompare(b.dueAt ?? b.startAt) ||
        a.title.localeCompare(b.title),
    );
    cells.push({ date: key, inMonth, events: list });
  };
  for (let i = first.getUTCDay(); i > 0; i--)
    add(new Date(Date.UTC(year, month - 1, 1 - i)), false);
  for (let d = 1; d <= length; d++) add(new Date(Date.UTC(year, month - 1, d)), true);
  for (let n = 1; cells.length % 7; n++)
    add(new Date(Date.UTC(year, month - 1, length + n)), false);
  return Array.from({ length: cells.length / 7 }, (_, i) => cells.slice(i * 7, i * 7 + 7));
}

/** A date-only entry keeps its date and shows no time; anything else shows KST time. */
export const timeLabel = (event: HomeEvent) =>
  isDateOnly(event) ? '시각 미표기' : clock.format(new Date(event.dueAt ?? event.startAt));

export const dayTitle = (date: string) => {
  const [, m, d] = date.split('-').map(Number);
  const weekday = '일월화수목금토'[new Date(`${date}T00:00:00Z`).getUTCDay()];
  return `${m}월 ${d}일 (${weekday})`;
};
