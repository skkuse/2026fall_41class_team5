import { describe, expect, it } from 'vitest';
import { eventStatusLabel, orderHomeEvents, type HomeEvent } from './logic';

const event = (overrides: Partial<HomeEvent>): HomeEvent => ({
  eventId: 'event',
  eventType: 'assignment_due',
  title: '일정',
  description: '',
  startAt: '2026-12-03T09:00:00+09:00',
  dueAt: '2026-12-04T09:00:00+09:00',
  status: 'upcoming',
  source: 'mock',
  provenance: 'synthetic',
  priority: 'normal',
  ...overrides,
});

describe('home event presentation', () => {
  it('translates internal statuses into Korean labels', () => {
    expect(eventStatusLabel('past')).toBe('지난 일정');
    expect(eventStatusLabel('due_today')).toBe('오늘 마감');
    expect(eventStatusLabel('upcoming')).toBe('다가오는 일정');
    expect(eventStatusLabel('unknown')).toBe('날짜 확인 필요');
  });

  it('orders unresolved imminent deadlines before completed or later items', () => {
    const items = orderHomeEvents([
      event({ eventId: 'complete', dueAt: '2026-12-03T10:00:00+09:00', status: 'complete' }),
      event({ eventId: 'later', dueAt: '2026-12-10T10:00:00+09:00' }),
      event({ eventId: 'soon', dueAt: '2026-12-03T11:00:00+09:00' }),
    ]);
    expect(items.map((item) => item.eventId)).toEqual(['soon', 'later', 'complete']);
  });
});
