import { describe, expect, it } from 'vitest';
import {
  citedNumbers,
  CHAT_CONTEXT_NOTICE,
  initialTurn,
  reduceTurn,
  validQuestion,
  type TurnAction,
} from './chatState';
import { isWithinDays, kstIso } from './time';

const ev = (event: string, data: object = {}) =>
  ({ type: 'event', event: { event, data } }) as TurnAction;
const run = (...a: TurnAction[]) => a.reduce(reduceTurn, initialTurn);

describe('chat turn reducer', () => {
  it('explains that follow-up context is not available yet', () => {
    expect(CHAT_CONTEXT_NOTICE).toContain('후속 질문');
    expect(CHAT_CONTEXT_NOTICE).toContain('시간표 설계는 같은 대화에서');
    expect(CHAT_CONTEXT_NOTICE).toContain('다시 적어');
  });

  it('streams deltas and finishes with done', () => {
    const s = run(
      ev('status', { stage: 'searching', detail: '찾는 중' }),
      ev('delta', { text: '안녕 ' }),
      ev('delta', { text: '[1]' }),
      ev('done', { chatId: 3, status: 'answered', sources: [] }),
    );
    expect(s).toMatchObject({ phase: 'done', text: '안녕 [1]', stage: null });
    expect(s.done?.chatId).toBe(3);
  });

  it('reset discards shown text and returns to loading', () => {
    const s = run(
      ev('delta', { text: '잘못된 초안 [9]' }),
      ev('status', { stage: 'retrying' }),
      ev('reset'),
    );
    expect(s).toMatchObject({ phase: 'loading', text: '', stage: 'retrying' });
  });

  it('error event is terminal and later events are ignored', () => {
    const s = run(
      ev('error', { code: 'LLM_UNAVAILABLE', message: 'm', retryable: true }),
      ev('delta', { text: 'late' }),
    );
    expect(s.phase).toBe('error');
    expect(s.text).toBe('');
    expect(s.error?.retryable).toBe(true);
  });

  it('stream ending before done is a retryable connection error', () => {
    const s = run(ev('delta', { text: 'a' }), { type: 'end' });
    expect(s).toMatchObject({
      phase: 'error',
      error: { code: 'CONNECTION_LOST', retryable: true },
    });
  });

  it('client timeout surfaces as TIMEOUT', () => {
    const s = run({ type: 'fail', code: 'TIMEOUT', message: 't', retryable: true });
    expect(s.error?.code).toBe('TIMEOUT');
  });

  it('extracts citation numbers and validates 1-500 chars', () => {
    expect(citedNumbers('a [2] b [1] c [2]')).toEqual([2, 1]);
    expect(validQuestion('')).toBe(false);
    expect(validQuestion('   ')).toBe(false);
    expect(validQuestion('a'.repeat(500))).toBe(true);
    expect(validQuestion('a'.repeat(501))).toBe(false);
  });
});

describe('time helpers', () => {
  it('formats KST ISO that sorts lexicographically', () => {
    expect(kstIso(new Date('2026-12-02T00:00:00Z'))).toBe('2026-12-02T09:00:00+09:00');
    expect(
      kstIso(new Date('2026-12-02T00:00:01Z')) > kstIso(new Date('2026-12-02T00:00:00Z')),
    ).toBe(true);
  });

  it('isWithinDays covers the 7-day "업데이트됨" window', () => {
    const now = new Date('2026-12-10T00:00:00Z');
    expect(isWithinDays('2026-12-03T00:00:00Z', 7, now)).toBe(true);
    expect(isWithinDays('2026-12-02T23:59:59Z', 7, now)).toBe(false);
    expect(isWithinDays('garbage', 7, now)).toBe(false);
  });
});
