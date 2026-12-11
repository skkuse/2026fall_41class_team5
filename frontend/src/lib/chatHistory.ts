// Ask Campus history (beta): server turns -> the same TurnState the live stream produces.
import type { TurnState } from './chatState';
import type { DoneEvent } from './types';

export interface SessionSummary {
  sessionId: string;
  title: string;
  createdAt: string;
  updatedAt: string;
  turns: number;
}

export interface StoredTurn {
  chatId: number;
  question: string;
  answer: string;
  status: 'answered' | 'held' | 'out_of_scope' | 'error' | 'interrupted';
  sources: DoneEvent['sources'];
  deadline: string | null;
  rating: 'up' | 'down' | null;
  department: DoneEvent['department'];
  deadlineNoticeId: number | null;
}

export interface StoredSession {
  sessionId: string;
  title: string;
  turns: StoredTurn[];
}

export const INTERRUPTED_MESSAGE = '답변이 끝나기 전에 연결이 끊겼어요. 다시 시도해 주세요.';
export const FAILED_MESSAGE = '이 질문에는 답하지 못했어요. 다시 시도해 주세요.';

/** A stored turn as render state. Unfinished turns never come back as answers: they are retryable errors. */
export function restoredTurn(t: StoredTurn): TurnState {
  const base = { stage: null, detail: null } as const;
  if (t.status === 'interrupted' || t.status === 'error') {
    return {
      ...base,
      phase: 'error',
      text: '',
      done: null,
      error: {
        code: t.status === 'interrupted' ? 'INTERRUPTED' : 'FAILED',
        message: t.status === 'interrupted' ? INTERRUPTED_MESSAGE : FAILED_MESSAGE,
        retryable: true,
      },
    };
  }
  return {
    ...base,
    phase: 'done',
    text: t.answer,
    error: null,
    done: {
      chatId: t.chatId,
      status: t.status,
      sources: t.sources,
      department: t.department ?? null,
      deadline: t.deadline,
      deadlineNoticeId: t.deadlineNoticeId,
    },
  };
}

/** Which conversation to open: the one in the URL if it is still ours, else the most recent, else none. */
export function sessionToOpen(fromUrl: string | null, sessions: SessionSummary[]): string | null {
  if (fromUrl && sessions.some((s) => s.sessionId === fromUrl)) return fromUrl;
  return sessions[0]?.sessionId ?? null;
}

export function validTitle(title: string): string | null {
  const t = title.split(/\s+/).filter(Boolean).join(' ');
  return t.length >= 1 && t.length <= 40 ? t : null;
}
