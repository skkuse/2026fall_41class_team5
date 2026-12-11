import { describe, expect, it } from 'vitest';
import { parseReason } from './source';

describe('parseReason', () => {
  it('marks real notices with source id and dates', () => {
    const p = parseReason('마감 D-5 · 관심 주제 | real:src_a | 게시 2026-12-01 | 수집 2026-12-02');
    expect(p.kind).toBe('real');
    expect(p.label).toBe('src_a');
    expect(p.reason).toBe('마감 D-5 · 관심 주제');
    expect(p.dates).toEqual(['게시 2026-12-01', '수집 2026-12-02']);
  });
  it('marks synthetic rows', () => {
    expect(parseReason('내 대상 | synthetic').kind).toBe('synthetic');
  });
  it('leaves untagged reasons (fake mode) untouched', () => {
    const p = parseReason('마감 임박');
    expect(p).toEqual({ kind: 'none', label: '', reason: '마감 임박', dates: [] });
  });
});
