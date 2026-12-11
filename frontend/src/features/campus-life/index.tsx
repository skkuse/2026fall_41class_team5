import { useState } from 'react';
import { Link } from 'react-router-dom';
import { api } from '../../lib/api';
import type { ActivityRecommendations, BriefingToday } from '../../lib/types';
import { useApi } from '../../lib/useApi';
import { Button } from '../../ui/Button';
import { Card } from '../../ui/Card';
import { DemoBadge } from '../../ui/DemoBadge';
import IcsImport from './IcsImport';
import { Empty, ErrorView, Loading } from '../../ui/StateViews';
import {
  canSubmitPersonalEvent,
  eventStatusLabel,
  eventTypeLabel,
  orderHomeEvents,
  type HomeEvent,
} from './logic';

type Meetup = { meetupId: string; title: string; date: string; time: string; capacity: number };

const todayAtSix = () =>
  `${new Intl.DateTimeFormat('sv-SE', { timeZone: 'Asia/Seoul' }).format(new Date())}T18:00`;

export default function CampusLife() {
  const events = useApi<{ events: HomeEvent[]; timezone: string }>('/events/today');
  const briefing = useApi<BriefingToday>('/briefings/today');
  const activities = useApi<ActivityRecommendations>('/activities/recommendations?category=all');
  const lounge = useApi<{ profiles: { userId: string }[]; meetups: Meetup[] }>('/social/lounge');
  const [modalOpen, setModalOpen] = useState(false);
  const [title, setTitle] = useState('');
  const [startAt, setStartAt] = useState(todayAtSix);

  const addEvent = async () => {
    if (!canSubmitPersonalEvent(title, startAt)) return;
    await api('POST', '/events/personal', { title: title.trim(), startAt: `${startAt}:00+09:00` });
    setTitle('');
    setModalOpen(false);
    events.reload();
  };

  if (events.loading && !events.data) return <Loading />;
  if (events.error) return <ErrorView error={events.error} onRetry={events.reload} />;
  if (!events.data) return null;

  const ordered = orderHomeEvents(events.data.events);
  const deadlines = ordered.filter((item) => ['assignment_due', 'exam'].includes(item.eventType));
  const notices = ordered.filter((item) => item.eventType === 'academic_calendar');
  const classes = ordered.filter((item) => item.eventType === 'timetable');
  const personal = ordered.filter((item) => item.eventType === 'personal');
  const topBriefing = briefing.data?.briefings[0];
  const recommended = activities.data?.activities.slice(0, 3) ?? [];
  const sourceBadge = (synthetic: boolean) =>
    synthetic ? (
      <span className="rounded-full bg-brand-soft px-2 py-0.5 text-[11px] text-accent">데모</span>
    ) : null;

  return (
    <section className="space-y-4 py-2">
      <header className="flex items-start justify-between gap-3">
        <div>
          <p className="text-sm text-muted">
            {new Date().toLocaleDateString('ko-KR', { timeZone: 'Asia/Seoul', dateStyle: 'long' })}{' '}
            · {events.data.timezone}
          </p>
          <h1 className="text-2xl font-semibold text-brand">오늘의 캠퍼스</h1>
        </div>
        <DemoBadge />
      </header>

      <IcsImport events={events.data.events} onChanged={events.reload} />

      <Card className="border-brand/30 bg-brand-soft">
        <p className="text-xs font-medium text-accent">오늘의 브리핑 · 규칙 기반</p>
        {briefing.loading && <Loading label="브리핑을 준비하고 있어요" />}
        {briefing.error && <ErrorView error={briefing.error} onRetry={briefing.reload} />}
        {topBriefing ? (
          <div className="mt-2">
            <h2 className="font-semibold">{topBriefing.title}</h2>
            <p className="mt-1 text-sm text-muted">
              {topBriefing.summary || '지금 확인하면 좋은 일정이에요.'}
            </p>
            <span className="mt-2 inline-flex rounded-full bg-surface px-2 py-0.5 text-xs text-accent">
              확인 필요 · 출처 기반
            </span>
          </div>
        ) : !briefing.loading ? (
          <Empty>오늘의 브리핑이 없어요.</Empty>
        ) : null}
      </Card>

      <HomeSection title="임박한 마감·시험" action="전체 보기">
        {deadlines.length ? (
          <EventList events={deadlines.slice(0, 4)} sourceBadge={sourceBadge} />
        ) : (
          <Empty>임박한 마감이 없어요.</Empty>
        )}
      </HomeSection>
      <HomeSection title="중요 공지" action={notices.length ? `${notices.length}건` : undefined}>
        {notices.length ? (
          <EventList events={notices.slice(0, 3)} sourceBadge={sourceBadge} />
        ) : (
          <Empty>중요 공지가 없어요.</Empty>
        )}
      </HomeSection>
      <HomeSection title="오늘 수업">
        {classes.length ? (
          <EventList events={classes} sourceBadge={sourceBadge} />
        ) : (
          <Empty>등록된 오늘 수업이 없어요. 시간표에서 추가해 보세요.</Empty>
        )}
      </HomeSection>
      <HomeSection
        title="개인 일정"
        action={
          <Button variant="secondary" onClick={() => setModalOpen(true)}>
            + 일정 추가
          </Button>
        }
      >
        {personal.length ? (
          <EventList events={personal} sourceBadge={sourceBadge} />
        ) : (
          <Empty>아직 개인 일정이 없어요.</Empty>
        )}
      </HomeSection>
      <HomeSection
        title="추천 활동"
        action={
          <a href="/activities" className="text-sm text-brand underline">
            더 보기
          </a>
        }
      >
        {activities.loading && <Loading />}
        {activities.error && <ErrorView error={activities.error} onRetry={activities.reload} />}
        {recommended.length ? (
          <ul className="space-y-2">
            {recommended.map((item) => (
              <li key={item.activityId} className="rounded-xl border border-line p-3">
                <strong>{item.name}</strong>
                <p className="text-sm text-muted">{item.reason}</p>
              </li>
            ))}
          </ul>
        ) : !activities.loading ? (
          <Empty>추천 활동을 준비 중이에요.</Empty>
        ) : null}
      </HomeSection>
      <HomeSection
        title="캠퍼스 소셜"
        action={
          <Link to="/plaza" className="text-sm text-brand underline">
            광장으로 가기
          </Link>
        }
      >
        <div id="lounge" className="rounded-xl bg-brand-soft p-3">
          <p className="font-medium">가볍게 밥약을 시작해 보세요</p>
          <p className="mt-1 text-sm text-muted">
            연락처 없이 닉네임으로 참여하는 합성 라운지예요.
          </p>
          {lounge.data?.meetups.slice(0, 2).map((item) => (
            <p key={item.meetupId} className="mt-2 text-sm">
              {item.title} · {item.date} {item.time}
            </p>
          ))}
          {lounge.error && <p className="mt-2 text-xs text-muted">라운지를 불러오지 못했어요.</p>}
        </div>
      </HomeSection>

      {modalOpen && (
        <div
          className="fixed inset-0 z-20 flex items-end justify-center bg-ink/40 p-4 sm:items-center"
          role="presentation"
          onMouseDown={(e) => e.target === e.currentTarget && setModalOpen(false)}
        >
          <div
            role="dialog"
            aria-modal="true"
            aria-labelledby="add-event-title"
            className="w-full max-w-md rounded-2xl bg-surface p-5 shadow-xl"
          >
            <div className="flex items-center justify-between">
              <h2 id="add-event-title" className="text-lg font-semibold">
                개인 일정 추가
              </h2>
              <Button variant="ghost" aria-label="닫기" onClick={() => setModalOpen(false)}>
                닫기
              </Button>
            </div>
            <label className="mt-4 block text-sm">
              일정 제목
              <input
                autoFocus
                value={title}
                onChange={(e) => setTitle(e.target.value)}
                className="mt-1 w-full rounded-lg border border-line px-3 py-2"
                placeholder="예: 동아리 모임"
              />
            </label>
            <label className="mt-3 block text-sm">
              시작 시각
              <input
                type="datetime-local"
                value={startAt}
                onChange={(e) => setStartAt(e.target.value)}
                className="mt-1 w-full rounded-lg border border-line px-3 py-2"
              />
            </label>
            <div className="mt-4 flex justify-end gap-2">
              <Button variant="secondary" onClick={() => setModalOpen(false)}>
                취소
              </Button>
              <Button onClick={addEvent} disabled={!canSubmitPersonalEvent(title, startAt)}>
                추가
              </Button>
            </div>
          </div>
        </div>
      )}
    </section>
  );
}

function HomeSection({
  title,
  action,
  children,
}: {
  title: string;
  action?: React.ReactNode;
  children: React.ReactNode;
}) {
  return (
    <section aria-labelledby={`section-${title}`}>
      <div className="mb-2 flex items-center justify-between gap-2">
        <h2 id={`section-${title}`} className="text-lg font-semibold">
          {title}
        </h2>
        {action}
      </div>
      {children}
    </section>
  );
}

function EventList({
  events,
  sourceBadge,
}: {
  events: HomeEvent[];
  sourceBadge: (synthetic: boolean) => React.ReactNode;
}) {
  return (
    <ul className="space-y-2">
      {events.map((event) => (
        <li key={event.eventId}>
          <Card className="p-3">
            <div className="flex items-start justify-between gap-3">
              <div className="min-w-0">
                <p className="text-xs text-muted">
                  {eventTypeLabel[event.eventType] ?? '일정'} · {eventStatusLabel(event.status)}
                </p>
                <h3 className="truncate font-medium">{event.title}</h3>
                {event.description && (
                  <p className="line-clamp-2 text-sm text-muted">{event.description}</p>
                )}
                <p className="mt-1 text-xs text-muted">
                  {event.dueAt || event.startAt
                    ? new Date(event.dueAt ?? event.startAt).toLocaleString('ko-KR', {
                        timeZone: 'Asia/Seoul',
                      })
                    : '원문에서 날짜 확인'}
                </p>
              </div>
              {sourceBadge(event.provenance === 'synthetic')}
            </div>
          </Card>
        </li>
      ))}
    </ul>
  );
}
