import { useCallback, useEffect, useRef, useState } from 'react';
import { ApiClientError, get, put } from '../../lib/api';
import { enqueue, flushQueue, loadQueue } from '../../lib/queue';
import { kstIso } from '../../lib/time';
import type { Checklist, ChecklistItem, ChecklistUpdateResponse } from '../../lib/types';
import { useToast } from '../../ui/Toast';

const sendChange = (c: { itemId: number; done: boolean; changedAt: string }) =>
  put<ChecklistUpdateResponse>(`/guide/checklist/${c.itemId}`, {
    done: c.done,
    changedAt: c.changedAt,
  });

/** Checklist with optimistic toggle, offline queue (localStorage) and sync-on-reconnect. */
export function useChecklist() {
  const toast = useToast();
  const [items, setItems] = useState<ChecklistItem[] | null>(null);
  const [error, setError] = useState<ApiClientError | null>(null);
  const [loading, setLoading] = useState(true);
  const [pending, setPending] = useState<Set<number>>(
    new Set(loadQueue(localStorage).map((c) => c.itemId)),
  );
  const itemsRef = useRef(items);
  itemsRef.current = items;

  const load = useCallback(() => {
    setLoading(true);
    get<Checklist>('/guide/checklist')
      .then((d) => {
        // keep locally queued changes visible until they sync
        const queued = new Map(loadQueue(localStorage).map((c) => [c.itemId, c.done]));
        setItems(
          d.items.map((i) => (queued.has(i.itemId) ? { ...i, done: queued.get(i.itemId)! } : i)),
        );
        setError(null);
      })
      .catch((e) => setError(e as ApiClientError))
      .finally(() => setLoading(false));
  }, []);

  const sync = useCallback(async () => {
    if (loadQueue(localStorage).length === 0) return;
    const r = await flushQueue(localStorage, sendChange);
    setPending(new Set(loadQueue(localStorage).map((c) => c.itemId)));
    if (r.synced.length === 0 && r.dropped.length === 0) return;
    setItems(
      (xs) =>
        xs?.map((i) => {
          const hit = r.synced.find((s) => s.change.itemId === i.itemId);
          return hit ? { ...i, done: hit.response.done } : i;
        }) ?? xs,
    );
    const stale = r.synced.filter((s) => !s.response.applied).length;
    toast(
      stale
        ? `오프라인 변경 ${stale}건은 더 최근 변경이 있어 반영되지 않았어요.`
        : '오프라인 변경을 동기화했어요.',
    );
  }, [toast]);

  useEffect(() => {
    load();
    void sync();
    const onOnline = () => void sync();
    window.addEventListener('online', onOnline);
    return () => window.removeEventListener('online', onOnline);
  }, [load, sync]);

  const toggle = useCallback(
    async (item: ChecklistItem) => {
      const change = { itemId: item.itemId, done: !item.done, changedAt: kstIso() };
      const setDone = (done: boolean) =>
        setItems((xs) => xs?.map((i) => (i.itemId === item.itemId ? { ...i, done } : i)) ?? xs);
      setDone(change.done); // optimistic
      const queueIt = () => {
        enqueue(localStorage, change);
        setPending((p) => new Set(p).add(item.itemId));
        toast('오프라인이에요. 연결되면 자동으로 동기화할게요.');
      };
      if (!navigator.onLine) return queueIt();
      try {
        const res = await sendChange(change);
        setDone(res.done);
        if (!res.applied) toast('더 최근에 변경된 내용이 있어 그대로 유지했어요.');
      } catch (e) {
        if (e instanceof ApiClientError) {
          setDone(item.done); // server rejected: roll back
          toast(e.message, 'error');
        } else queueIt(); // network failure
      }
    },
    [toast],
  );

  return { items, error, loading, reload: load, toggle, pending };
}
