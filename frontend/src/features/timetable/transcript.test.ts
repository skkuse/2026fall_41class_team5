import { describe, expect, it } from 'vitest';
import {
  canSave,
  confirmAll,
  confirmRow,
  extractNotices,
  removeRow,
  toSaveRows,
  totalCredits,
  type ExtractRow,
} from './transcript';

const row = (code: string, needsCheck = false): ExtractRow => ({
  courseCode: code,
  courseName: `과목${code}`,
  credits: 3,
  category: '전공',
  area: '전공코어',
  semester: '2025-1',
  needsCheck,
});

describe('transcript uploader rules', () => {
  it('blocks saving while a row still needs checking, or when empty', () => {
    expect(canSave([])).toBe(false);
    expect(canSave([row('A'), row('B', true)])).toBe(false);
    expect(canSave([row('A')])).toBe(true);
  });

  it('confirming or removing a flagged row unblocks saving', () => {
    const rows = [row('A'), row('B', true)];
    expect(canSave(confirmRow(rows, 1))).toBe(true);
    expect(canSave(removeRow(rows, 1))).toBe(true);
    expect(canSave(confirmAll([row('A', true), row('B', true)]))).toBe(true);
    expect(removeRow(rows, 1).map((r) => r.courseCode)).toEqual(['A']);
  });

  it('maps extracted rows to the save payload with their source', () => {
    expect(toSaveRows([row('A')], 'pdf')).toEqual([
      {
        courseCode: 'A',
        courseName: '과목A',
        credits: 3,
        category: '전공',
        area: '전공코어',
        semester: '2025-1',
        source: 'pdf',
      },
    ]);
    expect(totalCredits([row('A'), row('B')])).toBe(6);
  });

  it('explains in-progress, credit mismatch, needs-check and nothing-found', () => {
    const notes = extractNotices({
      rows: [row('A', true)],
      needsCheckCount: 1,
      inProgressCount: 2,
      creditsMatch: false,
    });
    expect(notes.join(' ')).toContain('수강 중인 2과목');
    expect(notes.join(' ')).toContain('일부 과목을 읽지 못했을 수 있어요');
    expect(notes.join(' ')).toContain('확인 필요');
    expect(
      extractNotices({ rows: [], needsCheckCount: 0, inProgressCount: 0, creditsMatch: null }),
    ).toEqual(['과목을 찾지 못했어요. 텍스트로 붙여넣거나 검색해서 추가해 주세요.']);
  });
});
