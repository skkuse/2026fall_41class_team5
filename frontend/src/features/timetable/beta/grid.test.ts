import { describe, expect, it } from 'vitest';
import { conflicts } from './grid';

const at = (day: string, start: string, end: string) => ({ times: [{ day, start, end }] });

describe('beta draft conflicts', () => {
  it('detects overlap on the same day only; touching ends do not conflict', () => {
    const mine = [at('월', '09:00', '10:15'), at('화', '09:00', '10:15')];
    expect(conflicts(at('월', '10:00', '11:00').times, mine)).toHaveLength(1);
    expect(conflicts(at('월', '10:15', '11:00').times, mine)).toHaveLength(0);
    expect(conflicts(at('수', '09:00', '10:15').times, mine)).toHaveLength(0);
  });
});
