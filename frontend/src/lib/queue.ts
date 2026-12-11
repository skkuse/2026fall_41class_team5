// Offline checklist queue (UC-04 E2). Pure logic over a Storage-like object so it is unit-testable.
import { ApiClientError } from './api';
import type { ChecklistUpdateResponse } from './types';

export interface QueuedChange {
  itemId: number;
  done: boolean;
  changedAt: string;
}
export interface KV {
  getItem(key: string): string | null;
  setItem(key: string, value: string): void;
}
export const QUEUE_KEY = 'cp-guide-queue';

export function loadQueue(store: KV): QueuedChange[] {
  try {
    const raw = JSON.parse(store.getItem(QUEUE_KEY) ?? '[]');
    return Array.isArray(raw)
      ? raw.filter((c) => typeof c?.itemId === 'number' && typeof c?.changedAt === 'string')
      : [];
  } catch {
    return [];
  }
}

const save = (store: KV, q: QueuedChange[]) => store.setItem(QUEUE_KEY, JSON.stringify(q));

/** Keep only the newest change per item (toggle on/off while offline collapses to the last state). */
export function enqueue(store: KV, change: QueuedChange): QueuedChange[] {
  const q = loadQueue(store).filter((c) => c.itemId !== change.itemId);
  q.push(change);
  q.sort((a, b) => a.changedAt.localeCompare(b.changedAt));
  save(store, q);
  return q;
}

export interface FlushResult {
  synced: { change: QueuedChange; response: ChecklistUpdateResponse }[];
  dropped: QueuedChange[]; // rejected permanently (4xx), e.g. item no longer exists
  remaining: number;
}

/** Send queued changes in order. Network/5xx errors stop the flush and keep the rest queued. */
export async function flushQueue(
  store: KV,
  send: (c: QueuedChange) => Promise<ChecklistUpdateResponse>,
): Promise<FlushResult> {
  const pending = loadQueue(store);
  const result: FlushResult = { synced: [], dropped: [], remaining: 0 };
  const keep: QueuedChange[] = [];
  let blocked = false;
  for (const change of pending) {
    if (blocked) {
      keep.push(change);
      continue;
    }
    try {
      result.synced.push({ change, response: await send(change) });
    } catch (e) {
      const permanent =
        e instanceof ApiClientError && e.status >= 400 && e.status < 500 && e.status !== 429;
      if (permanent) result.dropped.push(change);
      else {
        blocked = true;
        keep.push(change);
      }
    }
  }
  save(store, keep);
  result.remaining = keep.length;
  return result;
}
