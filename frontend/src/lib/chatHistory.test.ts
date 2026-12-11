import { describe, expect, it } from 'vitest';
import {
  INTERRUPTED_MESSAGE,
  restoredTurn,
  sessionToOpen,
  validTitle,
  type StoredTurn,
} from './chatHistory';

const turn = (over: Partial<StoredTurn>): StoredTurn => ({
  chatId: 7,
  question: '장학금 알려줘',
  answer: '국가장학금은 [1]',
  status: 'answered',
  sources: [{ title: '공지', url: 'https://www.skku.edu/n/1', postedAt: null }],
  deadline: '2026-12-18',
  rating: null,
  department: null,
  deadlineNoticeId: null,
  ...over,
});

describe('restoredTurn', () => {
  it('restores a finished answer with its sources and deadline', () => {
    const s = restoredTurn(turn({}));
    expect(s.phase).toBe('done');
    expect(s.text).toBe('국가장학금은 [1]');
    expect(s.done?.chatId).toBe(7);
    expect(s.done?.deadline).toBe('2026-12-18');
    expect(s.done?.sources[0].url).toBe('https://www.skku.edu/n/1');
  });
  it('never shows an interrupted answer as finished', () => {
    const s = restoredTurn(turn({ status: 'interrupted', answer: '부분 답' }));
    expect(s.phase).toBe('error');
    expect(s.done).toBeNull();
    expect(s.text).toBe('');
    expect(s.error).toEqual({ code: 'INTERRUPTED', message: INTERRUPTED_MESSAGE, retryable: true });
  });
  it('keeps the held department', () => {
    const s = restoredTurn(
      turn({ status: 'held', department: { name: '학생지원팀', contact: '홈페이지' } }),
    );
    expect(s.done?.department?.name).toBe('학생지원팀');
  });
});

describe('sessionToOpen', () => {
  const list = [
    { sessionId: 'new', title: 'a', createdAt: '', updatedAt: '', turns: 1 },
    { sessionId: 'old', title: 'b', createdAt: '', updatedAt: '', turns: 1 },
  ];
  it('prefers the URL session when it is one of mine', () => {
    expect(sessionToOpen('old', list)).toBe('old');
  });
  it('falls back to the most recent', () => {
    expect(sessionToOpen('someone-else', list)).toBe('new');
    expect(sessionToOpen(null, list)).toBe('new');
  });
  it('opens nothing when there is no history', () => {
    expect(sessionToOpen(null, [])).toBeNull();
  });
});

describe('validTitle', () => {
  it('trims and limits to 40 characters', () => {
    expect(validTitle('  장학   정리 ')).toBe('장학 정리');
    expect(validTitle('   ')).toBeNull();
    expect(validTitle('가'.repeat(41))).toBeNull();
  });
});
