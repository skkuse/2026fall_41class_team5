import { describe, expect, it } from 'vitest';
import { ApiClientError } from './api';
import { enqueue, flushQueue, loadQueue, QUEUE_KEY, type KV } from './queue';
import type { ChecklistUpdateResponse } from './types';

const mem = (): KV & { data: Record<string, string> } => {
  const data: Record<string, string> = {};
  return { data, getItem: (k) => data[k] ?? null, setItem: (k, v) => void (data[k] = v) };
};
const ok = (itemId: number, done: boolean, applied = true): ChecklistUpdateResponse => ({
  itemId,
  done,
  applied,
  updatedAt: 'x',
});

describe('offline queue', () => {
  it('coalesces to the newest change per item and orders by time', () => {
    const s = mem();
    enqueue(s, { itemId: 1, done: true, changedAt: '2026-12-02T10:00:00+09:00' });
    enqueue(s, { itemId: 2, done: true, changedAt: '2026-12-02T10:01:00+09:00' });
    enqueue(s, { itemId: 1, done: false, changedAt: '2026-12-02T10:02:00+09:00' });
    expect(loadQueue(s).map((c) => [c.itemId, c.done])).toEqual([
      [2, true],
      [1, false],
    ]);
  });

  it('survives corrupt storage', () => {
    const s = mem();
    s.data[QUEUE_KEY] = '{not json';
    expect(loadQueue(s)).toEqual([]);
  });

  it('flushes in order and reports stale (applied:false) responses', async () => {
    const s = mem();
    enqueue(s, { itemId: 1, done: true, changedAt: '2026-12-02T10:00:00+09:00' });
    enqueue(s, { itemId: 2, done: true, changedAt: '2026-12-02T10:01:00+09:00' });
    const sent: number[] = [];
    const r = await flushQueue(
      s,
      async (c) => (sent.push(c.itemId), ok(c.itemId, false, c.itemId !== 1)),
    );
    expect(sent).toEqual([1, 2]);
    expect(r.synced.map((x) => x.response.applied)).toEqual([false, true]);
    expect(r.remaining).toBe(0);
    expect(loadQueue(s)).toEqual([]);
  });

  it('stops on network/5xx errors and keeps the remainder', async () => {
    const s = mem();
    enqueue(s, { itemId: 1, done: true, changedAt: '2026-12-02T10:00:00+09:00' });
    enqueue(s, { itemId: 2, done: true, changedAt: '2026-12-02T10:01:00+09:00' });
    const r = await flushQueue(s, async () => {
      throw new TypeError('Failed to fetch');
    });
    expect(r.remaining).toBe(2);
    expect(loadQueue(s)).toHaveLength(2);
  });

  it('drops permanently rejected (404) changes but continues', async () => {
    const s = mem();
    enqueue(s, { itemId: 1, done: true, changedAt: '2026-12-02T10:00:00+09:00' });
    enqueue(s, { itemId: 2, done: true, changedAt: '2026-12-02T10:01:00+09:00' });
    const r = await flushQueue(s, async (c) => {
      if (c.itemId === 1) throw new ApiClientError(404, 'NOT_FOUND', 'x');
      return ok(2, true);
    });
    expect(r.dropped.map((c) => c.itemId)).toEqual([1]);
    expect(r.synced).toHaveLength(1);
    expect(r.remaining).toBe(0);
  });
});
