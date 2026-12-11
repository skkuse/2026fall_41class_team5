// SSE reader for POST /chat/messages (SDD 6.5). EventSource cannot POST, so we parse fetch streams.
import { ApiClientError, authHeaders } from './api';
import type { ChatEvent } from './types';

/** Parse complete SSE frames out of a buffer; returns events and the unconsumed rest. */
export function parseFrames(buffer: string): { events: ChatEvent[]; rest: string } {
  const events: ChatEvent[] = [];
  const text = buffer.replace(/\r\n/g, '\n');
  const parts = text.split('\n\n');
  const rest = parts.pop() ?? '';
  for (const frame of parts) {
    if (!frame.trim() || frame.startsWith(':')) continue; // `: ping` heartbeat
    const event = frame
      .split('\n')
      .find((l) => l.startsWith('event:'))
      ?.slice(6)
      .trim();
    const data = frame
      .split('\n')
      .filter((l) => l.startsWith('data:'))
      .map((l) => l.slice(5).trimStart())
      .join('\n');
    if (event && data) events.push({ event, data: JSON.parse(data) } as ChatEvent);
  }
  return { events, rest };
}

export const CLIENT_TIMEOUT_MS = 30_000;

export async function streamChat(
  sessionId: string,
  question: string,
  onEvent: (e: ChatEvent) => void,
  signal: AbortSignal,
): Promise<void> {
  const res = await fetch('/api/v1/chat/messages', {
    method: 'POST',
    headers: { ...authHeaders(), Accept: 'text/event-stream' },
    body: JSON.stringify({ sessionId, question }),
    signal,
  });
  if (!res.ok || !res.body) {
    const body = await res.json().catch(() => null);
    const e = body?.error;
    throw new ApiClientError(
      res.status,
      e?.code ?? 'ERROR',
      e?.message ?? '채팅 서버에 연결하지 못했어요.',
      e?.fields,
      e?.retryable ?? res.status >= 500,
    );
  }
  const reader = res.body.getReader();
  const decoder = new TextDecoder();
  let buffer = '';
  try {
    for (;;) {
      const { value, done } = await reader.read();
      buffer += decoder.decode(value, { stream: !done });
      const { events, rest } = parseFrames(buffer);
      buffer = rest;
      events.forEach(onEvent);
      if (done) break;
    }
  } finally {
    reader.releaseLock();
  }
}
