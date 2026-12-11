// Pure reducer for one chat turn: status/delta/reset/done/error events -> render state.
import type { ChatEvent, DoneEvent } from './types';

export interface TurnState {
  phase: 'idle' | 'loading' | 'streaming' | 'done' | 'error';
  stage: 'searching' | 'verifying' | 'retrying' | null;
  detail: string | null;
  text: string;
  done: DoneEvent | null;
  error: { code: string; message: string; retryable: boolean } | null;
}

export const initialTurn: TurnState = {
  phase: 'loading',
  stage: 'searching',
  detail: null,
  text: '',
  done: null,
  error: null,
};

export type TurnAction =
  | { type: 'event'; event: ChatEvent }
  | { type: 'fail'; code: string; message: string; retryable: boolean }
  | { type: 'end' }; // stream closed; if it never reached done/error that is a dropped connection

export function reduceTurn(s: TurnState, a: TurnAction): TurnState {
  if (s.phase === 'done' || s.phase === 'error') return s; // terminal; ignore late events
  if (a.type === 'fail') {
    return {
      ...s,
      phase: 'error',
      error: { code: a.code, message: a.message, retryable: a.retryable },
    };
  }
  if (a.type === 'end') {
    return reduceTurn(s, {
      type: 'fail',
      code: 'CONNECTION_LOST',
      message: '연결이 끊겼어요. 다시 시도해 주세요.',
      retryable: true,
    });
  }
  const e = a.event;
  switch (e.event) {
    case 'status':
      return { ...s, stage: e.data.stage, detail: e.data.detail ?? null };
    case 'delta':
      return { ...s, phase: 'streaming', text: s.text + e.data.text };
    case 'reset': // Verifier rejected the draft: discard everything shown so far
      return { ...s, phase: 'loading', text: '' };
    case 'done':
      return { ...s, phase: 'done', stage: null, detail: null, done: e.data };
    case 'error':
      return { ...s, phase: 'error', error: { ...e.data } };
  }
}

/** [n] citation numbers present in text, in order of first appearance. */
export function citedNumbers(text: string): number[] {
  const seen: number[] = [];
  for (const m of text.matchAll(/\[(\d+)\]/g)) {
    const n = Number(m[1]);
    if (!seen.includes(n)) seen.push(n);
  }
  return seen;
}

export const MAX_QUESTION = 500;
export const CHAT_CONTEXT_NOTICE =
  '시간표 설계는 같은 대화에서 조건을 이어서 반영해요. 다른 후속 질문은 필요한 조건을 다시 적어 주세요.';
export function validQuestion(q: string): boolean {
  const t = q.trim();
  return t.length >= 1 && t.length <= MAX_QUESTION;
}

export const newSessionId = () => crypto.randomUUID();
