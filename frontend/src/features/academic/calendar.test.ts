import { describe, expect, it } from 'vitest';
import type { HomeEvent } from '../campus-life/logic';
import { dayTitle, monthGrid, shiftMonth, timeLabel } from './calendar';

const event = (over: Partial<HomeEvent>): HomeEvent => ({
  eventId: 'e',
  eventType: 'assignment_due',
  title: 't',
  description: '',
  startAt: '2026-12-10T00:00:00+09:00',
  dueAt: '2026-12-10T23:59:00+09:00',
  status: 'upcoming',
  source: 'user-imported ICS',
  provenance: 'user_imported',
  priority: 'normal',
  ...over,
});

const cell = (events: HomeEvent[], date: string) =>
  monthGrid(2026, 12, events)
    .flat()
    .find((c) => c.date === date)!;

describe('month grid', () => {
  it('covers whole Sunday-first weeks around the month', () => {
    const weeks = monthGrid(2026, 12, []);
    expect(weeks.every((w) => w.length === 7)).toBe(true);
    expect(weeks[0][0].date).toBe('2026-11-29'); // 2026-12-01 is a Tuesday
    expect(weeks.at(-1)!.at(-1)!.date).toBe('2027-01-02');
    expect(weeks.flat().filter((c) => c.inMonth)).toHaveLength(31);
  });

  it('puts a date-only deadline on its own day, not the next', () => {
    const e = event({ eventId: 'd' });
    expect(cell([e], '2026-12-10').events).toHaveLength(1);
    expect(cell([e], '2026-12-11').events).toHaveLength(0);
    expect(timeLabel(e)).toBe('시각 미표기');
  });

  it('files a UTC time on the Korean day and shows Korean time', () => {
    // 2026-12-10T15:30Z is 2026-12-11 00:30 in Seoul
    const e = event({
      eventId: 'u',
      startAt: '2026-12-11T00:30:00+09:00',
      dueAt: '2026-12-11T00:30:00+09:00',
    });
    expect(cell([e], '2026-12-11').events).toHaveLength(1);
    expect(cell([e], '2026-12-10').events).toHaveLength(0);
    expect(timeLabel(e)).toBe('00:30');
  });

  it('keeps classes out and orders a day by time', () => {
    const late = event({
      eventId: 'l',
      title: 'b',
      dueAt: '2026-12-10T23:00:00+09:00',
      startAt: '2026-12-10T22:00:00+09:00',
    });
    const early = event({
      eventId: 'a',
      title: 'a',
      dueAt: '2026-12-10T09:00:00+09:00',
      startAt: '2026-12-10T08:00:00+09:00',
    });
    const klass = event({ eventId: 'c', eventType: 'timetable' });
    expect(cell([late, early, klass], '2026-12-10').events.map((e) => e.eventId)).toEqual([
      'a',
      'l',
    ]);
  });

  it('moves between months across a year end', () => {
    expect(shiftMonth(2026, 12, 1)).toEqual([2027, 1]);
    expect(shiftMonth(2027, 1, -1)).toEqual([2026, 12]);
    expect(dayTitle('2026-12-10')).toBe('12월 10일 (목)');
  });
});
