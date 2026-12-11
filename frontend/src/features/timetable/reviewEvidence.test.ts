import { changedCourseIds, commuteLines, dayCards } from './reviewEvidence';
import { describe, expect, it } from 'vitest';
import type { TimetablePlan } from '../../lib/types';
import {
  compareRows,
  courseKind,
  evidenceCaveats,
  mentionText,
  scopeChip,
  scopeText,
  type Evidence,
} from './reviewEvidence';

const ev = (over: Partial<Evidence>): Evidence => ({
  courseId: '1',
  courseCode: 'SWE1',
  section: '41',
  courseName: '과목',
  professor: '김교수',
  scope: 'none',
  own: null,
  otherProfessors: [],
  ...over,
});

describe('scope text', () => {
  it('same professor shows count, semesters and low sample', () => {
    const own = {
      reviewCount: 3,
      lowSample: true,
      semesters: '2025-2~2026-2',
      meanRating: 3,
      mentions: [],
    };
    expect(scopeText(ev({ scope: 'same_professor', own }))).toBe(
      '같은 교수 후기 3개 · 2025-2~2026-2 · 표본이 적어요',
    );
    expect(scopeChip(ev({ scope: 'same_professor', own }))).toBe('후기 3 · 표본 적음');
  });
  it('other professor is course reference only', () => {
    const t = scopeText(
      ev({ scope: 'other_professor', otherProfessors: [{ professor: '이교수', reviewCount: 9 }] }),
    );
    expect(t).toContain('과목 참고');
    expect(t).toContain('이교수 9개');
  });
  it('missing reviews are not a low score', () => {
    expect(scopeText(ev({}))).toBe('후기 미확보 · 평가가 낮다는 뜻이 아니에요');
    expect(scopeChip(ev({}))).toBe('후기 미확보');
  });
});

const plan = (id: number, courses: [string, string, string, boolean][]): TimetablePlan =>
  ({
    timetableId: id,
    totalCredits: courses.length * 3,
    reason: '',
    graduationStatus: [],
    courses: courses.map(([cid, name, day, reviewed]) => ({
      courseId: cid,
      courseCode: cid,
      section: '41',
      courseName: name,
      credits: 3,
      category: '전공',
      reason: '',
      classroom: null,
      reviewSummary: reviewed
        ? { reviewCount: 9, summary: '', pros: [], cons: [], workload: '' }
        : null,
      schedule: [{ day, startPeriod: 1, endPeriod: 2 }],
    })),
  }) as unknown as TimetablePlan;

describe('compareRows', () => {
  it('drops identical candidates and describes the difference', () => {
    const a = plan(1, [
      ['a', '운영체제', 'MON', true],
      ['b', '데이터베이스', 'TUE', false],
    ]);
    const same = plan(2, [
      ['b', '데이터베이스', 'TUE', false],
      ['a', '운영체제', 'MON', true],
    ]);
    const c = plan(3, [
      ['a', '운영체제', 'MON', true],
      ['c', '컴파일러', 'WED', true],
    ]);
    const rows = compareRows([a, same, c]);
    expect(rows.map((r) => r.timetableId)).toEqual([1, 3]);
    expect(rows[0]).toMatchObject({
      days: '월화',
      freeDays: '수목금',
      reviewed: '1/2',
      diff: '추천',
    });
    expect(rows[1]).toMatchObject({
      index: 2,
      freeDays: '화목금',
      reviewed: '2/2',
      diff: '+ 컴파일러',
    });
  });
});

describe('cross-major labels and review counts', () => {
  it('labels own major, another department and general education', () => {
    expect(courseKind('타과 · 경영학과', 'BIZ2021')).toBe('타과');
    expect(courseKind('2전공 · 프랑스어문학과', 'FRE2001')).toBe('2전공');
    expect(courseKind('전공코어', 'SWE2001')).toBe('본전공');
    expect(courseKind('창의', 'GEDT001')).toBe('교양');
  });
  it('writes counts as "n건 중 m건" and keeps the share when no count', () => {
    expect(mentionText({ key: 'team_project', label: '팀플', share: 0.58, count: 7 }, 12)).toBe(
      '팀플 12건 중 7건',
    );
    expect(mentionText({ key: 'exam', label: '시험', share: 0.5 }, 12)).toBe('시험 50%');
  });
  it('flags thin, split and old evidence', () => {
    const own = {
      reviewCount: 3,
      lowSample: true,
      semesters: '2020-1~2023-2',
      meanRating: 3,
      mentions: [],
      split: true,
      recent: false,
    };
    expect(evidenceCaveats(own)).toHaveLength(3);
  });
});

import { askLink, topicSummary, type TopicEvidence } from './reviewEvidence';

describe('topic evidence', () => {
  const base: TopicEvidence = {
    key: 'team_project',
    label: '팀플',
    reviews: 12,
    mentioned: 0,
    status: 'not_mentioned',
    facts: [],
    bySemester: [],
  };
  it('never says "none" for an unmentioned topic', () => {
    expect(topicSummary(base)).toContain('없다는 뜻은 아니에요');
  });
  it('lists counts for a mentioned topic', () => {
    const t = {
      ...base,
      status: 'evidence' as const,
      mentioned: 4,
      facts: [{ key: 'a', label: '서술형', count: 3 }],
    };
    expect(topicSummary(t)).toBe('팀플: 후기 12건 중 4건 언급 (서술형 3건)');
  });
  it('builds an ask link with course, professor and section', () => {
    const href = askLink({
      courseName: '관리회계',
      courseCode: 'BIZ2021',
      section: '01',
      professor: '조현권',
    });
    expect(decodeURIComponent(href)).toContain('BIZ2021-01, 조현권 교수');
  });
});

const mkPlan = (id: number, courses: [string, string[]][]): TimetablePlan =>
  ({
    timetableId: id,
    totalCredits: 3 * courses.length,
    reason: '',
    courses: courses.map(([cid, days]) => ({
      courseId: cid,
      courseName: cid,
      courseCode: cid,
      section: '01',
      credits: 3,
      category: '전공',
      schedule: days.map((day) => ({ day, startPeriod: 1, endPeriod: 2 })),
    })),
  }) as unknown as TimetablePlan;

describe('commute and candidate differences', () => {
  const a = mkPlan(1, [
    ['x', ['MON']],
    ['y', ['MON']],
  ]);
  const b = mkPlan(2, [
    ['x', ['MON']],
    ['z', ['TUE']],
  ]);
  it('shows the entered minutes and the day difference, never a weekly total', () => {
    const lines = commuteLines([a, b], 0, 35);
    expect(lines).toEqual([
      '입력한 통학시간 35분',
      '이 안은 등교 1일',
      '다른 안보다 등교 1일 감소',
    ]);
    expect(lines.join(' ')).not.toMatch(/70|왕복|주간/);
  });
  it('skips the minutes when missing', () => {
    expect(commuteLines([a, b], 1, null)[0]).toBe('이 안은 등교 2일');
  });
  it('finds only the courses that differ between candidates', () => {
    expect([...changedCourseIds([a, b])].sort()).toEqual(['y', 'z']);
    expect(changedCourseIds([a]).size).toBe(0);
  });
  it('builds day cards in time order', () => {
    const cards = dayCards(
      [
        { day: 'MON', start: 600, end: 660, courseName: 'B' },
        { day: 'MON', start: 540, end: 600, courseName: 'A' },
      ],
      (m) => `${m / 60}`,
    );
    expect(cards).toEqual([{ day: 'MON', items: ['A 9~10', 'B 10~11'] }]);
  });
});
