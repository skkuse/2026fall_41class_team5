import { describe, expect, it } from 'vitest';
import { canSubmitPersonalEvent } from './logic';

describe('personal event sheet', () => {
  it('enables add only when the deliberate form has a title and time', () => {
    expect(canSubmitPersonalEvent('', '2026-12-03T18:00')).toBe(false);
    expect(canSubmitPersonalEvent('  ', '2026-12-03T18:00')).toBe(false);
    expect(canSubmitPersonalEvent('스터디', '2026-12-03T18:00')).toBe(true);
  });
});
