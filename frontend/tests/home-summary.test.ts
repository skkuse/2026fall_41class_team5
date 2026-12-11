import { describe, expect, it } from 'vitest';
import type { HomeEvent } from '../src/features/campus-life/logic';
import { briefingLines, summarize } from '../src/features/home/summary';

const event = (
  eventId: string,
  eventType: string,
  startAt: string,
  dueAt: string | null = null,
): HomeEvent => ({
  eventId,
  eventType,
  title: eventId,
  description: '',
  startAt,
  dueAt,
  status: 'upcoming',
  source: 'test',
  provenance: 'synthetic',
  priority: 'normal',
});

// Friday 2026-12-04 10:00 KST
const now = new Date('2026-12-04T01:00:00Z');
const at = (day: string, time = '23:59') => `2026-12-${day}T${time}:00+09:00`;

describe('home summary', () => {
  it('counts by KST day and Monday week and drops passed deadlines', () => {
    const s = summarize(
      [
        event('today', 'assignment_due', at('01'), at('04')),
        event('sunday', 'assignment_due', at('01'), at('06')),
        event('nextweek', 'assignment_due', at('01'), at('07', '00:00')),
        event('passed', 'assignment_due', at('01'), at('04', '09:00')),
        event('exam', 'exam', at('09', '10:00'), at('09', '12:00')),
        event('class', 'timetable', at('04', '09:00')),
        event('other-day', 'timetable', at('05', '09:00')),
      ],
      now,
    );
    expect(s.dueToday.map((e) => e.eventId)).toEqual(['today']);
    expect(s.weekAssignments.map((e) => e.eventId)).toEqual(['today', 'sunday', 'passed']);
    expect(s.deadlines.map((e) => e.eventId)).toEqual(['today', 'sunday', 'nextweek', 'exam']);
    expect(s.classes.map((e) => e.eventId)).toEqual(['class']);
    expect(briefingLines(s, now)[0]).toContain('1개');
    expect(briefingLines(s, now)[1]).toContain('D-5');
  });

  it('says there is nothing instead of inventing numbers', () => {
    const [head, rest] = briefingLines(summarize([], now), now);
    expect(head).toBe('다가오는 마감이 없어요.');
    expect(rest).toContain('예정된 시험은 없어요');
  });
});
