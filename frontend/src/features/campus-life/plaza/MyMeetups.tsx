// 공강 광장: open a meetup, manage the requests to mine (accept/decline), cancel it, and put it in my calendar.
import { useState } from 'react';
import { api, ApiClientError } from '../../../lib/api';
import { useApi } from '../../../lib/useApi';
import { Button } from '../../../ui/Button';
import { Card } from '../../../ui/Card';
import { ErrorView } from '../../../ui/StateViews';
import { applicationFailureMessage, KIND_LABEL, timeRange, type PlazaMeetup } from './model';

type Mine = PlazaMeetup & {
  applications: { applicationId: string; nickname: string; status: string }[];
};

const field = 'min-h-11 rounded-lg border border-line bg-surface px-3 text-sm';
const STATUS = { pending: '대기', accepted: '수락함', rejected: '거절함' } as Record<
  string,
  string
>;

export function MyMeetups({ onChanged, today }: { onChanged: () => void; today: string }) {
  const mine = useApi<{ meetups: Mine[] }>('/social/meetups/mine');
  const [open, setOpen] = useState(false);
  const [form, setForm] = useState({
    title: '',
    kind: 'study' as keyof typeof KIND_LABEL,
    date: today,
    time: '17:00',
    durationMinutes: 60,
    campus: '자연과학',
    place: '',
    capacity: 4,
  });
  const [note, setNote] = useState('');
  const [busy, setBusy] = useState(false);

  const run = async (work: () => Promise<unknown>, done: string) => {
    setBusy(true);
    setNote('');
    try {
      await work();
      setNote(done);
      mine.reload();
      onChanged();
    } catch (e) {
      setNote(
        e instanceof ApiClientError
          ? (applicationFailureMessage[e.code] ?? e.message)
          : '처리하지 못했어요.',
      );
    } finally {
      setBusy(false);
    }
  };

  return (
    <Card>
      <div className="flex flex-wrap items-center justify-between gap-2">
        <h2 className="font-semibold">내가 연 모임</h2>
        <Button variant="secondary" onClick={() => setOpen((v) => !v)}>
          {open ? '닫기' : '모임 열기'}
        </Button>
      </div>
      {open && (
        <form
          aria-label="모임 열기"
          className="mt-3 grid gap-2 sm:grid-cols-2"
          onSubmit={(event) => {
            event.preventDefault();
            void run(async () => {
              await api('POST', '/social/meetups', { ...form, interestTags: [] });
              setOpen(false);
            }, '모임을 올렸어요.');
          }}
        >
          <label className="grid gap-1 text-sm sm:col-span-2">
            제목
            <input
              className={field}
              required
              maxLength={60}
              value={form.title}
              onChange={(e) => setForm({ ...form, title: e.target.value })}
            />
          </label>
          <label className="grid gap-1 text-sm">
            종류
            <select
              className={field}
              value={form.kind}
              onChange={(e) => setForm({ ...form, kind: e.target.value as typeof form.kind })}
            >
              {Object.entries(KIND_LABEL).map(([k, v]) => (
                <option key={k} value={k}>
                  {v}
                </option>
              ))}
            </select>
          </label>
          <label className="grid gap-1 text-sm">
            캠퍼스
            <select
              className={field}
              value={form.campus}
              onChange={(e) => setForm({ ...form, campus: e.target.value })}
            >
              <option value="자연과학">자연과학캠퍼스</option>
              <option value="인문사회">인문사회과학캠퍼스</option>
            </select>
          </label>
          <label className="grid gap-1 text-sm">
            날짜
            <input
              type="date"
              className={field}
              required
              min={today}
              value={form.date}
              onChange={(e) => setForm({ ...form, date: e.target.value })}
            />
          </label>
          <label className="grid gap-1 text-sm">
            시작
            <input
              type="time"
              className={field}
              required
              value={form.time}
              onChange={(e) => setForm({ ...form, time: e.target.value })}
            />
          </label>
          <label className="grid gap-1 text-sm">
            길이(분)
            <input
              type="number"
              className={field}
              min={15}
              max={240}
              step={15}
              value={form.durationMinutes}
              onChange={(e) => setForm({ ...form, durationMinutes: Number(e.target.value) })}
            />
          </label>
          <label className="grid gap-1 text-sm">
            인원
            <input
              type="number"
              className={field}
              min={2}
              max={30}
              value={form.capacity}
              onChange={(e) => setForm({ ...form, capacity: Number(e.target.value) })}
            />
          </label>
          <label className="grid gap-1 text-sm sm:col-span-2">
            장소
            <input
              className={field}
              maxLength={40}
              placeholder="예: 학술정보관 1층"
              value={form.place}
              onChange={(e) => setForm({ ...form, place: e.target.value })}
            />
          </label>
          <Button type="submit" disabled={busy}>
            올리기
          </Button>
        </form>
      )}
      {note && (
        <p role="status" className="mt-2 text-sm text-brand">
          {note}
        </p>
      )}
      {mine.error && <ErrorView error={mine.error} onRetry={mine.reload} />}
      <ul className="mt-2 divide-y divide-line">
        {(mine.data?.meetups ?? []).map((m) => (
          <li key={m.meetupId} className="space-y-2 py-3">
            <div className="flex flex-wrap items-center justify-between gap-2">
              <span>
                <strong className={m.status === 'cancelled' ? 'text-muted line-through' : ''}>
                  {m.title}
                </strong>
                <span className="block text-xs text-muted">
                  {m.date} {timeRange(m.time, m.durationMinutes)} · {m.campus}
                  {m.place ? ` · ${m.place}` : ''} · 확정 {m.acceptedCount ?? 0}/{m.capacity}
                  {m.status === 'cancelled' ? ' · 취소됨' : ''}
                </span>
              </span>
              {m.status !== 'cancelled' && (
                <span className="flex gap-2">
                  <Button
                    variant="secondary"
                    disabled={busy || m.inCalendar}
                    onClick={() =>
                      void run(
                        () => api('POST', `/social/meetups/${m.meetupId}/calendar`),
                        '내 일정에 넣었어요.',
                      )
                    }
                  >
                    {m.inCalendar ? '일정에 있음' : '일정에 추가'}
                  </Button>
                  <Button
                    variant="ghost"
                    disabled={busy}
                    onClick={() =>
                      void run(
                        () => api('POST', `/social/meetups/${m.meetupId}/cancel`),
                        '모임을 취소했어요.',
                      )
                    }
                  >
                    모임 취소
                  </Button>
                </span>
              )}
            </div>
            {m.applications.length > 0 && (
              <ul aria-label={`${m.title} 신청`} className="space-y-1 text-sm">
                {m.applications.map((a) => (
                  <li key={a.applicationId} className="flex items-center justify-between gap-2">
                    <span>
                      {a.nickname} · {STATUS[a.status] ?? a.status}
                    </span>
                    {a.status === 'pending' && m.status !== 'cancelled' && (
                      <span className="flex gap-2">
                        <Button
                          disabled={busy}
                          onClick={() =>
                            void run(
                              () =>
                                api(
                                  'PATCH',
                                  `/social/meetups/${m.meetupId}/applications/${a.applicationId}`,
                                  { status: 'accepted' },
                                ),
                              `${a.nickname} 님을 수락했어요.`,
                            )
                          }
                        >
                          수락
                        </Button>
                        <Button
                          variant="ghost"
                          disabled={busy}
                          onClick={() =>
                            void run(
                              () =>
                                api(
                                  'PATCH',
                                  `/social/meetups/${m.meetupId}/applications/${a.applicationId}`,
                                  { status: 'rejected' },
                                ),
                              '거절했어요.',
                            )
                          }
                        >
                          거절
                        </Button>
                      </span>
                    )}
                  </li>
                ))}
              </ul>
            )}
          </li>
        ))}
      </ul>
      {!mine.loading && !mine.data?.meetups.length && (
        <p className="mt-2 text-sm text-muted">
          연 모임이 없어요. Ask Campus에 &quot;소공개 시험 스터디 열고 싶어&quot;라고 해도 돼요.
        </p>
      )}
    </Card>
  );
}
