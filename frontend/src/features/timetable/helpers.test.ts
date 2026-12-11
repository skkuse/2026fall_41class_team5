import { describe, expect, it } from 'vitest';
import {
  dataSourceOf,
  reviewMetrics,
  splitGraduationTodos,
  effectiveFreeDays,
  groupByDay,
  periodClock,
  reviewChip,
  summaryBody,
  isAiSummary,
  toggleDay,
  SAVE_EXISTS_CODE,
  asksSaveMode,
  changedCourses,
  transcriptMissing,
  cellKey,
  planCopyText,
  savedCopyText,
  slotsFromCells,
  toggleCell,
  PICKER_PERIODS,
  REQUEST_MAX,
  courseTone,
  hasScheduleConflict,
  gridEntriesForPeriod,
  clockBlocks,
  type Day,
  clockText,
  hasClockConflict,
} from './helpers';

const course = (name: string, day: 'MON' | 'TUE', s: number, e: number) => ({
  courseId: name,
  courseName: name,
  schedule: [{ day, startPeriod: s, endPeriod: e }],
});

describe('periodClock', () => {
  it('maps periods to the data-derived 75-minute blocks', () => {
    expect(periodClock(1, 1)).toBe('09:00~10:15');
    expect(periodClock(1, 2)).toBe('09:00~11:45');
    expect(periodClock(5, 6)).toBe('15:00~17:45');
  });
  it('never throws for periods outside the table', () => {
    expect(periodClock(13, 14)).toBe('시각 미정');
  });
});

describe('effectiveFreeDays', () => {
  it('sends nothing unless the user toggled a chip', () => {
    expect(effectiveFreeDays(false, ['FRI'])).toEqual([]);
    expect(effectiveFreeDays(true, ['MON'])).toEqual(['MON']);
  });
});

describe('toggleDay', () => {
  it('adds and removes', () => {
    expect(toggleDay([], 'MON')).toEqual(['MON']);
    expect(toggleDay(['MON', 'FRI'], 'MON')).toEqual(['FRI']);
  });
});

describe('groupByDay', () => {
  it('groups and sorts entries per day, keeping empty days', () => {
    const g = groupByDay([
      course('B', 'TUE', 5, 6),
      course('A', 'MON', 3, 4),
      course('C', 'TUE', 1, 2),
    ]);
    expect(g.map((d) => d.day)).toEqual(['MON', 'TUE', 'WED', 'THU', 'FRI']);
    expect(g[1].entries.map((x) => x.courseName)).toEqual(['C', 'B']);
    expect(g[2].entries).toEqual([]);
  });
});

it('exposes the 409 code', () => expect(SAVE_EXISTS_CODE).toBe('SAVED_TIMETABLE_EXISTS'));

describe('dataSourceOf', () => {
  it('reads the source label the API puts into notes', () => {
    expect(dataSourceOf(['x (source: real:everytime_2026-2)'])).toBe('real');
    expect(dataSourceOf(['카탈로그 미적재 (source: synthetic)'])).toBe('synthetic');
    expect(dataSourceOf([])).toBe('unknown');
  });
});

describe('reviewChip', () => {
  it('labels enough reviews as a rule-based summary, not an AI/real review', () => {
    expect(reviewChip(12)).toEqual({
      text: '규칙 기반 요약 · 후기 12개',
      insufficient: false,
      ai: false,
    });
  });
  it('labels a verified AI summary and strips the marker from the body', () => {
    const summary = 'AI 요약 · 실습 위주라 배우기 좋다는 평이 많아요.';
    expect(reviewChip(12, summary)).toEqual({
      text: 'AI 요약 · 후기 12개',
      insufficient: false,
      ai: true,
    });
    expect(summaryBody(summary)).toBe('실습 위주라 배우기 좋다는 평이 많아요.');
    expect(isAiSummary('후기 12개로 만든 규칙 기반 요약')).toBe(false);
    expect(reviewChip(2, summary).insufficient).toBe(true);
  });
  it('shows insufficient reviews under the threshold', () => {
    expect(reviewChip(2)).toEqual({ text: '후기 부족 · 후기 2개', insufficient: true, ai: false });
    expect(reviewChip(0).insufficient).toBe(true);
  });
});

describe('grid helpers', () => {
  it('keeps real integer-period entries available for the period grid', () => {
    const entries = [
      { courseId: 'a', courseName: 'A', startPeriod: 1, endPeriod: 3 },
      { courseId: 'b', courseName: 'B', startPeriod: 3, endPeriod: 4 },
    ];
    expect(gridEntriesForPeriod(entries, 1).map((entry) => entry.courseId)).toEqual(['a']);
    expect(gridEntriesForPeriod(entries, 3).map((entry) => entry.courseId)).toEqual(['b']);
  });

  it('assigns a stable course tone', () => {
    expect(courseTone('course-a')).toBe(courseTone('course-a'));
  });
  it('detects overlapping slots but allows adjacent periods', () => {
    const slot = (startPeriod: number, endPeriod: number) => ({
      day: 'MON' as const,
      startPeriod,
      endPeriod,
    });
    expect(hasScheduleConflict([{ schedule: [slot(1, 3)] }, { schedule: [slot(2, 4)] }])).toBe(
      true,
    );
    expect(hasScheduleConflict([{ schedule: [slot(1, 2)] }, { schedule: [slot(2, 3)] }])).toBe(
      false,
    );
  });
});

describe('asksSaveMode', () => {
  it('asks overwrite/append only for an existing saved timetable (409 SAVED_TIMETABLE_EXISTS)', () => {
    expect(asksSaveMode(SAVE_EXISTS_CODE)).toBe(true);
    expect(asksSaveMode('NOT_FOUND')).toBe(false);
    expect(asksSaveMode(undefined)).toBe(false);
  });
});

describe('avoid-slot grid', () => {
  it('toggles cells on and off', () => {
    const on = toggleCell([], cellKey('MON', 1));
    expect(on).toEqual(['MON-1']);
    expect(toggleCell(on, 'MON-1')).toEqual([]);
  });

  it('merges consecutive periods of one day into one slot, keeps gaps and days apart', () => {
    expect(slotsFromCells(['MON-2', 'MON-1', 'MON-4', 'WED-3', 'WED-4'])).toEqual([
      { day: 'MON', startPeriod: 1, endPeriod: 2 },
      { day: 'MON', startPeriod: 4, endPeriod: 4 },
      { day: 'WED', startPeriod: 3, endPeriod: 4 },
    ]);
    expect(slotsFromCells([])).toEqual([]);
  });

  it('offers exactly the periods in contracts/periods.json', () => {
    expect(PICKER_PERIODS).toEqual([1, 2, 3, 4, 5, 6]);
  });
});

describe('course code copy (FR-F5-09)', () => {
  it('copies one "CODE-SECTION name" line per course', () => {
    expect(
      planCopyText([
        { courseCode: 'SWE3002', section: '41', courseName: '소프트웨어공학개론' },
        { courseCode: 'GEC1002', section: '01', courseName: '대학영어' },
      ]),
    ).toBe('SWE3002-41 소프트웨어공학개론\nGEC1002-01 대학영어');
  });

  it('copies saved timetables as one code per line', () => {
    expect(savedCopyText(['SWE3002-41', 'GEC1002-01'])).toBe('SWE3002-41\nGEC1002-01');
  });
});

describe('request length', () => {
  it('matches the backend 500-character limit', () => {
    expect(REQUEST_MAX).toBe(500);
  });
});

describe('transcript warning', () => {
  it('opens the transcript panel only when the backend notes a missing transcript', () => {
    expect(transcriptMissing(['이수 내역을 등록하면 ... (transcript: missing)'])).toBe(true);
    expect(transcriptMissing(['졸업요건 기준: 2026 대학요람 (단일전공 기준)'])).toBe(false);
  });
});

describe('changedCourses', () => {
  it('lists the changed courses only for COURSE_CHANGED', () => {
    const fields = [
      { field: 'SWE-AI', message: 'SWE3011-41 인공지능개론: 폐강됐거나 목록에서 빠졌어요.' },
    ];
    expect(changedCourses('COURSE_CHANGED', fields)).toEqual([fields[0].message]);
    expect(changedCourses('SAVED_TIMETABLE_EXISTS', fields)).toBeNull();
    expect(changedCourses(undefined)).toBeNull();
  });
});

describe('splitGraduationTodos', () => {
  it('separates marked graduation notes and labels them by kind', () => {
    const notes = [
      '졸업요건 기준: 2026 대학요람 (단일전공 기준)',
      '남은 필수과목: 영어쓰기(GEDG001) (graduation: todo)',
      '택1 필수: 소통과사고 글쓰기 1과목 (graduation: todo)',
      '선택 필수: 1만라인프로젝트 지정과목 중 2과목 이상 (지금 1과목) (graduation: todo)',
      '복수전공이면 전공 기준이 달라져요: 전공 38 (graduation: todo)',
      '직접 확인: 졸업 평점평균 2.50 이상 (graduation: todo)',
      '확인 못 한 값: DS기반 (graduation: todo)',
    ];
    const { todos, rest } = splitGraduationTodos(notes);
    expect(rest).toEqual(['졸업요건 기준: 2026 대학요람 (단일전공 기준)']);
    expect(todos.map((t) => t.kind)).toEqual([
      'required',
      'choice',
      'choice',
      'info',
      'check',
      'unverified',
    ]);
    expect(todos[0].text).toBe('남은 필수과목: 영어쓰기(GEDG001)');
  });
});

describe('reviewMetrics', () => {
  it('reads the indicators appended to workload', () => {
    const m = reviewMetrics(
      '보통 (과제·팀플·시험 등 언급 빈도 기준) · 지표: 별점 4.3/5 · 과제 40% · 팀플 10% · 시험 60%',
    );
    expect(m).toEqual({
      rating: 4.3,
      loads: [
        { label: '과제', percent: 40 },
        { label: '팀플', percent: 10 },
        { label: '시험', percent: 60 },
      ],
      workload: '보통 (과제·팀플·시험 등 언급 빈도 기준)',
    });
    expect(reviewMetrics('데이터 부족')).toBeNull();
    expect(reviewMetrics('높음 · 지표: 과제 0% · 팀플 0% · 시험 0%')?.rating).toBeNull();
  });
});

describe('clock blocks (Everytime-style timeline)', () => {
  const course = (courseId: string, day: Day, s: number, e: number) => ({
    courseId,
    courseName: courseId,
    schedule: [{ day, startPeriod: s, endPeriod: e }],
  });
  it('prefers the catalog clock times and falls back to the period clock', () => {
    const blocks = clockBlocks([course('a', 'MON', 1, 1), course('b', 'TUE', 7, 7)], {
      a: [
        { day: '월', start: '09:00', end: '09:50' },
        { day: '월', start: '10:00', end: '10:50' },
      ],
    });
    expect(blocks.map((b) => [b.courseId, b.day, clockText(b.start), clockText(b.end)])).toEqual([
      ['a', 'MON', '09:00', '09:50'],
      ['a', 'MON', '10:00', '10:50'],
      ['b', 'TUE', '18:00', '19:15'],
    ]);
  });
  it('detects only real minute overlaps between different courses', () => {
    const at = (courseId: string, start: number, end: number) => ({
      courseId,
      courseName: courseId,
      day: 'MON' as Day,
      start,
      end,
    });
    expect(hasClockConflict([at('a', 540, 590), at('b', 600, 650)])).toBe(false);
    expect(hasClockConflict([at('a', 540, 615), at('b', 600, 650)])).toBe(true);
    expect(hasClockConflict([at('a', 540, 590), at('a', 600, 650)])).toBe(false);
  });
});
