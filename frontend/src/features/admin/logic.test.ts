import { describe, expect, it } from 'vitest';
import {
  formatCourses,
  formatCredits,
  formatRecommended,
  parseCourses,
  parseCredits,
  parseRecommended,
} from './logic';

describe('graduation rule text helpers', () => {
  it('round-trips credits', () => {
    const text = formatCredits({ 전공핵심: 30, 교양: 36 });
    expect(parseCredits(text)).toEqual({ ok: true, value: { 전공핵심: 30, 교양: 36 } });
  });
  it('reports a bad credit line with its line number', () => {
    expect(parseCredits('전공: abc')).toEqual({
      ok: false,
      error: '1번째 줄: "이름: 학점" 형식이어야 해요.',
    });
    expect(parseCredits('전공: -3').ok).toBe(false);
  });
  it('parses course codes separated by commas/spaces/newlines', () => {
    expect(parseCourses('SWE2001, SWE2015\nGEDT001')).toEqual(['SWE2001', 'SWE2015', 'GEDT001']);
    expect(formatCourses(['A1', 'B2'])).toBe('A1, B2');
    expect(parseCourses('')).toEqual([]);
  });
  it('round-trips recommended courses', () => {
    const rec = { '1-1': ['GEDT001'], '2-1': ['SWE2001', 'SWE2002'] };
    expect(parseRecommended(formatRecommended(rec))).toEqual({ ok: true, value: rec });
  });
  it('rejects a recommended line without a term', () => {
    expect(parseRecommended('GEDT001').ok).toBe(false);
  });
});
