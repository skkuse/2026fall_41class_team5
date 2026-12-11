import { describe, expect, it } from 'vitest';
import type { HomeEvent } from '../campus-life/logic';
import { isDateOnly } from './summary';

const event = (startAt: string, dueAt: string, provenance = 'user_imported') =>
  ({ startAt, dueAt, provenance }) as HomeEvent;

describe('imported date-only entries', () => {
  it('are recognised so no time is invented', () => {
    expect(isDateOnly(event('2026-12-10T00:00:00+09:00', '2026-12-10T23:59:00+09:00'))).toBe(true);
  });
  it('do not hide real times', () => {
    expect(isDateOnly(event('2026-12-10T13:40:00+09:00', '2026-12-10T13:40:00+09:00'))).toBe(false);
    expect(
      isDateOnly(event('2026-12-10T00:00:00+09:00', '2026-12-10T23:59:00+09:00', 'synthetic')),
    ).toBe(false);
  });
});
