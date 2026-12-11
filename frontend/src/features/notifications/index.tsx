// OWNER: P6 · DG-2 MOCK in-app notifications (SDD 6.14, FR-NOT-02/04) + fake push subscribe (FR-NOT-01/05).
import { Bell } from 'lucide-react';
import { useState } from 'react';
import { NavLink } from 'react-router-dom';
import { ApiClientError, api, put } from '../../lib/api';
import type { components } from '../../lib/api-types.gen';
import { useApi } from '../../lib/useApi';
import { Button } from '../../ui/Button';
import { Card } from '../../ui/Card';
import { Empty, ErrorView, Loading } from '../../ui/StateViews';
import { useToast } from '../../ui/Toast';
import { formatSentAt, OFFSETS, toggleOffset, type Offset } from './logic';

type S = components['schemas'];
const FAKE_ENDPOINT = 'https://push.example.test/mock-device';

/** Header bell with the unread count. Renders a plain bell while loading or on error. */
export function NotificationBell() {
  const { data } = useApi<S['NotificationList']>('/notifications');
  const unread = data?.unreadCount ?? 0;
  return (
    <NavLink
      to="/notifications"
      aria-label={unread > 0 ? `알림 ${unread}개 읽지 않음` : '알림'}
      className="relative inline-flex min-h-11 min-w-11 items-center justify-center text-brand"
    >
      <Bell size={22} />
      {unread > 0 && (
        <span className="absolute -right-2 -top-2 rounded-full bg-danger px-1.5 text-[10px] leading-4 text-surface">
          {unread}
        </span>
      )}
    </NavLink>
  );
}

export default function Notifications() {
  const toast = useToast();
  const { data, error, loading, reload } = useApi<S['NotificationList']>('/notifications');
  const [subscribed, setSubscribed] = useState(false);

  const act = async (fn: () => Promise<unknown>, done?: string) => {
    try {
      await fn();
      if (done) toast(done);
      reload();
    } catch (e) {
      toast(e instanceof ApiClientError ? e.message : '요청을 처리하지 못했어요.', 'error');
    }
  };

  const subscribe = () =>
    act(async () => {
      await api('POST', '/push/subscriptions', {
        endpoint: FAKE_ENDPOINT,
        keys: { p256dh: 'MOCK-p256dh', auth: 'MOCK-auth' },
        deviceInfo: 'MOCK browser',
      });
      setSubscribed(true);
    }, '[MOCK] 푸시 구독을 등록했어요. 실제 알림은 전송되지 않아요.');

  const unsubscribe = () =>
    act(async () => {
      await api('DELETE', '/push/subscriptions', { endpoint: FAKE_ENDPOINT });
      setSubscribed(false);
    }, '푸시 구독을 해제했어요.');

  if (loading && !data) return <Loading />;
  if (error) return <ErrorView error={error} onRetry={reload} />;
  if (!data) return null;

  return (
    <div className="space-y-4 py-2">
      <div role="note" className="rounded-xl border border-warn/40 bg-brand-soft p-3 text-sm">
        <strong className="text-warn">MOCK</strong> · 고정한 공지의 마감 기준으로 만든 데모
        알림이에요. 푸시는 실제로 전송되지 않아요.
      </div>
      <h1 className="text-lg font-semibold">알림</h1>

      {data.notifications.length === 0 ? (
        <Empty>
          아직 알림이 없어요. 홈에서 마감이 있는 공지를 고정하면 D-3·D-1에 알림이 생겨요.
        </Empty>
      ) : (
        <ul className="space-y-2">
          {data.notifications.map((n) => (
            <li key={n.notificationId}>
              <Card className={n.readAt ? 'opacity-60' : ''}>
                <div className="flex items-start justify-between gap-3">
                  <div>
                    <p className="font-medium">{n.title}</p>
                    <p className="text-sm text-muted">
                      {n.body} · {formatSentAt(n.sentAt)}
                    </p>
                  </div>
                  {n.readAt ? (
                    <span className="text-xs text-muted">읽음</span>
                  ) : (
                    <Button
                      variant="ghost"
                      onClick={() => act(() => put(`/notifications/${n.notificationId}/read`))}
                    >
                      읽음 표시
                    </Button>
                  )}
                </div>
              </Card>
            </li>
          ))}
        </ul>
      )}

      <Card className="space-y-2">
        <h2 className="font-medium">알림 시점</h2>
        <div role="group" aria-label="알림 시점" className="flex gap-2">
          {OFFSETS.map((o) => {
            const on = data.notifyOffsets.includes(o);
            return (
              <button
                key={o}
                type="button"
                aria-pressed={on}
                onClick={() =>
                  act(() =>
                    put('/notifications/settings', {
                      notifyOffsets: toggleOffset(data.notifyOffsets as Offset[], o),
                    }),
                  )
                }
                className={`rounded-full border px-3 py-1 text-sm ${on ? 'border-brand bg-brand text-surface' : 'border-line text-muted'}`}
              >
                {o}
              </button>
            );
          })}
        </div>
      </Card>

      <Card className="space-y-2">
        <h2 className="font-medium">푸시 알림 (MOCK)</h2>
        <p className="text-sm text-muted">구독 정보만 저장하는 가짜 기능이에요.</p>
        {subscribed ? (
          <Button variant="secondary" onClick={unsubscribe}>
            푸시 구독 해제
          </Button>
        ) : (
          <Button variant="secondary" onClick={subscribe}>
            푸시 구독 (MOCK)
          </Button>
        )}
      </Card>
    </div>
  );
}
