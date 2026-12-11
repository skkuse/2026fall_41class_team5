import {
  ArrowRight,
  BookOpen,
  CalendarCheck,
  ClipboardList,
  Clock3,
  ExternalLink,
  PencilLine,
  Sparkles,
} from 'lucide-react';
import type { ReactNode } from 'react';
import { Link } from 'react-router-dom';
import { useApi } from '../../lib/useApi';
import { Empty, ErrorView, Loading } from '../../ui/StateViews';
import BriefingList from './BriefingList';
import { CampusIllustration, Mascot } from '../campus-life/art';
import { eventTypeLabel, type HomeEvent } from '../campus-life/logic';
import { sourceLabel } from './source';
import { briefingLines, daysUntil, dLabel, isDateOnly, kstDay, summarize } from './summary';

type Notice = {
  id: number;
  category: string;
  title: string;
  url: string;
  deadline: string;
  checkedAt: string;
  matchedInterests?: string[];
};
type Notices = { school: Notice[]; opportunities: Notice[] };
type Lounge = { profiles: unknown[]; meetups: { meetupId: string; title: string; date: string }[] };

const panel = 'min-w-0 rounded-2xl border border-line bg-surface p-5 shadow-sm';
const KST = { timeZone: 'Asia/Seoul' } as const;
const shortDate = (value: string) =>
  new Date(value).toLocaleDateString('ko-KR', { ...KST, month: 'numeric', day: 'numeric' });
const clock = (value: string) =>
  new Date(value).toLocaleTimeString('ko-KR', {
    ...KST,
    hour: '2-digit',
    minute: '2-digit',
    hour12: false,
  });

function PanelHead({ title, to, action }: { title: string; to?: string; action?: string }) {
  return (
    <div className="flex items-center justify-between gap-2">
      <h2 className="text-lg font-semibold text-brand">{title}</h2>
      {to && (
        <Link to={to} className="inline-flex min-h-11 items-center gap-1 text-sm text-muted">
          {action} <ArrowRight size={14} />
        </Link>
      )}
    </div>
  );
}

function Stat({
  icon,
  label,
  value,
  urgent,
}: {
  icon: ReactNode;
  label: string;
  value: string;
  urgent?: boolean;
}) {
  return (
    <div className="flex items-center gap-3 rounded-2xl border border-line bg-surface p-3 shadow-sm sm:p-4">
      <span className="flex h-11 w-11 shrink-0 items-center justify-center rounded-full bg-brand-soft text-brand">
        {icon}
      </span>
      <div className="min-w-0">
        <p className="text-xs text-muted">{label}</p>
        <p className={`text-2xl font-semibold ${urgent ? 'text-danger' : 'text-ink'}`}>{value}</p>
      </div>
    </div>
  );
}

function Deadlines({ events, now }: { events: HomeEvent[]; now: Date }) {
  if (!events.length) return <Empty>다가오는 마감이 없어요.</Empty>;
  return (
    <ul className="mt-2 space-y-2">
      {events.slice(0, 4).map((event) => {
        const due = event.dueAt ?? event.startAt;
        const days = daysUntil(due, now);
        const tone = days === 0 ? 'bg-danger/10' : days === 1 ? 'bg-gold/20' : 'bg-brand-soft';
        return (
          <li key={event.eventId} className={`flex items-center gap-3 rounded-xl p-3 ${tone}`}>
            <BookOpen size={18} className="shrink-0 text-brand" />
            <div className="min-w-0 flex-1">
              <p className="truncate font-medium">{event.title}</p>
              <p className="text-xs text-muted">
                {eventTypeLabel[event.eventType] ?? '일정'} · {sourceLabel(event)}
              </p>
            </div>
            <p
              className={`shrink-0 text-right text-sm font-semibold ${days === 0 ? 'text-danger' : 'text-brand'}`}
            >
              {days === 0 ? '오늘' : days === 1 ? '내일' : dLabel(due, now)}
              <span className="block text-xs font-normal text-muted">
                {shortDate(due)} {isDateOnly(event) ? '시각 미표기' : clock(due)}
              </span>
            </p>
          </li>
        );
      })}
    </ul>
  );
}

/** Home shows only courses added by hand on the timetable page (beta draft); saved auto designs are not shown (#18). */
export function classesEmptyText(draftCount: number | null): string {
  if (draftCount === null) return '오늘 담아 둔 수업이 없어요.';
  return draftCount === 0
    ? '시간표에 담은 강의가 아직 없어요.'
    : `오늘은 수업이 없어요. 담은 강의 ${draftCount}개는 다른 요일에 있어요.`;
}

function Classes({ events, draftCount }: { events: HomeEvent[]; draftCount: number | null }) {
  const note = (
    <p className="mt-2 text-xs text-muted">
      시간표 화면에서 직접 담은 강의만 홈에 보여요. 자동 설계로 저장한 시간표는 홈에 나오지 않아요.
    </p>
  );
  if (!events.length)
    return (
      <div className="mt-2">
        <Empty>{classesEmptyText(draftCount)}</Empty>
        <Link
          to="/timetable"
          className="inline-flex min-h-11 items-center text-sm text-brand underline"
        >
          {draftCount ? '전체 시간표 보기' : '시간표에서 강의 담기'}
        </Link>
        {note}
      </div>
    );
  return (
    <div>
      <ul className="mt-2 space-y-2">
        {events.map((event) => (
          <li key={event.eventId} className="flex gap-3 rounded-xl bg-canvas p-3">
            <span className="w-1 shrink-0 rounded-full bg-brand" />
            <time className="w-12 shrink-0 text-sm font-semibold text-brand">
              {clock(event.startAt)}
            </time>
            <div className="min-w-0">
              <p className="truncate font-medium">{event.title}</p>
              <p className="text-xs text-muted">{event.description}</p>
              <p className="text-xs text-muted">
                {event.provenance === 'user_selected'
                  ? `내 시간표${event.source === 'synthetic' ? ' · 합성 강의' : ' · 2026-2 카탈로그 기준'}`
                  : sourceLabel(event)}
              </p>
            </div>
          </li>
        ))}
      </ul>
      {note}
    </div>
  );
}

function NoticeList({ items, now, empty }: { items: Notice[]; now: Date; empty: string }) {
  if (!items.length) return <Empty>{empty}</Empty>;
  return (
    <ul className="mt-2 divide-y divide-line">
      {items.slice(0, 4).map((item) => (
        <li key={item.id} className="py-3">
          <a href={item.url} target="_blank" rel="noreferrer" className="group block min-h-11">
            <span className="flex items-start justify-between gap-3">
              <span className="min-w-0 break-keep font-medium group-hover:underline">
                {item.title}
              </span>
              <span className="shrink-0 rounded-full bg-brand-soft px-2 py-1 text-xs font-semibold text-brand">
                {dLabel(item.deadline, now)}
              </span>
            </span>
            <span className="mt-1 flex flex-wrap items-center gap-x-2 text-xs text-muted">
              <span>
                마감 {shortDate(item.deadline)} {clock(item.deadline)}
              </span>
              <span>skku.edu 원문 확인 {shortDate(item.checkedAt)}</span>
              {item.matchedInterests && (
                <span>
                  {item.matchedInterests.length ? '내 관심사와 일치' : '관심사 일치 없음'}
                </span>
              )}
              <ExternalLink size={12} aria-label="새 창" />
            </span>
          </a>
        </li>
      ))}
    </ul>
  );
}

export default function BetaHome() {
  const events = useApi<{ events: HomeEvent[] }>('/events/today');
  const notices = useApi<Notices>('/campus/notices');
  const me = useApi<{ nickname: string }>('/social/profile');
  const lounge = useApi<Lounge>('/social/lounge');
  const draft = useApi<{ items: unknown[] }>('/timetables/beta/draft');
  if (events.loading && !events.data) return <Loading label="오늘 일정을 불러오고 있어요" />;
  if (events.error && !events.data)
    return <ErrorView error={events.error} onRetry={events.reload} />;
  if (!events.data) return null;
  const now = new Date();
  const summary = summarize(events.data.events, now);
  const [head, rest] = briefingLines(summary, now);
  const today = now.toLocaleDateString('ko-KR', {
    ...KST,
    month: 'long',
    day: 'numeric',
    weekday: 'short',
  });
  const synthetic = events.data.events.some((e) => e.provenance === 'synthetic');
  const exam = summary.nextExam;
  const noticeState = (list: Notice[] | undefined, empty: string) =>
    notices.loading && !notices.data ? (
      <Loading />
    ) : notices.error ? (
      <ErrorView error={notices.error} onRetry={notices.reload} />
    ) : (
      <NoticeList items={list ?? []} now={now} empty={empty} />
    );

  return (
    <div className="mx-auto grid max-w-[1400px] gap-4 py-2 min-[1500px]:grid-cols-[minmax(0,1fr)_19rem]">
      <section className="min-w-0 space-y-4" aria-label="오늘의 홈">
        <header className="relative overflow-hidden rounded-3xl bg-brand-soft">
          <div className="absolute inset-y-0 right-0 w-3/5 opacity-90" aria-hidden="true">
            <CampusIllustration compact />
          </div>
          <div className="relative w-fit rounded-r-3xl bg-gradient-to-r from-canvas via-canvas to-canvas/0 py-5 pl-5 pr-10 sm:py-7 sm:pl-7 sm:pr-16">
            <p className="font-semibold text-ink">{today}</p>
            <h1 className="mt-1 text-3xl font-bold tracking-tight text-brand sm:text-4xl">
              Campus Life
            </h1>
            <p className="mt-1 text-sm text-muted">
              {me.data?.nickname || '캠퍼스 메이트'}님, 좋은 하루예요.
            </p>
          </div>
        </header>

        <section
          className="relative overflow-hidden rounded-3xl bg-brand p-5 text-surface sm:p-6"
          aria-labelledby="briefing"
        >
          <div className="max-w-[calc(100%-4.5rem)] sm:max-w-[calc(100%-8rem)]">
            <h2 id="briefing" className="flex flex-wrap items-center gap-2 font-semibold">
              <Sparkles size={18} className="text-gold" /> 오늘의 브리핑
              <span className="rounded-full bg-surface/15 px-2 py-0.5 text-xs font-normal">
                규칙 기반
              </span>
              {synthetic && (
                <span className="rounded-full bg-surface/15 px-2 py-0.5 text-xs font-normal">
                  합성 일정 포함
                </span>
              )}
            </h2>
            <p className="mt-3 break-keep text-lg font-semibold">{head}</p>
            <p className="mt-1 break-keep text-sm text-surface/80">{rest}</p>
            <div className="mt-4 flex flex-wrap gap-2 text-sm">
              <a
                href="#deadlines"
                className="inline-flex min-h-11 items-center rounded-full bg-gold px-4 font-semibold text-brand"
              >
                오늘 마감 {summary.dueToday.length}개
              </a>
              <Link
                to="/timetable"
                className="inline-flex min-h-11 items-center rounded-full bg-surface/15 px-4"
              >
                오늘 수업 {summary.classes.length}개
              </Link>
            </div>
          </div>
          <div
            className="absolute bottom-0 right-0 h-28 w-24 origin-bottom-right scale-[0.7] sm:scale-100"
            aria-hidden="true"
          >
            <Mascot />
          </div>
        </section>

        <div className="grid grid-cols-2 gap-3 xl:grid-cols-4">
          <Stat
            icon={<ClipboardList size={20} />}
            label="오늘 마감 과제"
            value={`${summary.dueToday.length}개`}
            urgent={summary.dueToday.length > 0}
          />
          <Stat
            icon={<BookOpen size={20} />}
            label="이번 주 과제"
            value={`${summary.weekAssignments.length}개`}
          />
          <Stat
            icon={<PencilLine size={20} />}
            label="다음 시험"
            value={exam ? dLabel(exam.dueAt ?? exam.startAt, now) : '없음'}
          />
          <Stat
            icon={<CalendarCheck size={20} />}
            label="오늘 수업"
            value={`${summary.classes.length}개`}
          />
        </div>

        <div className="grid gap-4 md:grid-cols-2">
          <section id="deadlines" className={panel}>
            <PanelHead title="다가오는 마감" to="/campus-life" action="일정 관리" />
            <Deadlines events={summary.deadlines} now={now} />
            <Link
              to="/campus-life"
              className="inline-flex min-h-11 items-center text-sm text-brand underline"
            >
              iCampus 일정 가져오기
            </Link>
          </section>
          <section className={panel} aria-label="오늘의 시간표">
            <PanelHead title="오늘의 시간표" to="/timetable" action="전체 시간표" />
            <Classes
              events={summary.classes}
              draftCount={draft.data ? draft.data.items.length : null}
            />
          </section>
        </div>

        <section className={panel} aria-label="놓치지 말 공지">
          <PanelHead title="놓치지 말 공지" to="/notifications" action="알림" />
          <p className="text-xs text-muted">핀을 누르면 고정하고 알림을 받아요.</p>
          <BriefingList limit={3} />
        </section>

        <div className="grid gap-4 md:grid-cols-2">
          <section className={panel} aria-label="학사·장학 공지">
            <PanelHead title="학사·장학 공지" />
            <p className="text-xs text-muted">
              마감이 제목에 명시되고 원문에서 확인된 공지만 보여요.
            </p>
            {noticeState(notices.data?.school, '지금 확인된 학사·장학 공지가 없어요.')}
          </section>
          <section className={panel} aria-label="모집·활동 기회">
            <PanelHead title="모집·활동 기회" to="/activities" action="활동" />
            <p className="text-xs text-muted">
              출처가 확인된 모집 공고를 관심사, 마감 순으로 보여요.
            </p>
            {noticeState(notices.data?.opportunities, '지금 확인된 모집 공고가 없어요.')}
          </section>
        </div>
      </section>

      <aside
        className="grid content-start gap-4 md:max-[1499px]:grid-cols-2"
        aria-label="일정과 교류"
      >
        <MonthCalendar events={events.data.events} now={now} />
        <section className={panel}>
          <PanelHead title="캠퍼스 광장" to="/plaza" action="열기" />
          <p className="text-xs text-muted">합성 프로필 · 실시간 접속 아님</p>
          {lounge.error && (
            <p className="mt-2 text-sm text-danger">광장 소식을 불러오지 못했어요.</p>
          )}
          {lounge.data && !lounge.data.meetups.length && <Empty>열린 모임이 없어요.</Empty>}
          <ul className="mt-2 space-y-2">
            {lounge.data?.meetups.slice(0, 2).map((meetup) => (
              <li key={meetup.meetupId} className="rounded-xl bg-brand-soft p-3 text-sm">
                {meetup.title}
                <span className="block text-xs text-muted">{meetup.date}</span>
              </li>
            ))}
          </ul>
        </section>
      </aside>
    </div>
  );
}

function MonthCalendar({ events, now }: { events: HomeEvent[]; now: Date }) {
  const [year, month, date] = kstDay(now).split('-').map(Number);
  const offset = new Date(Date.UTC(year, month - 1, 1)).getUTCDay();
  const length = new Date(Date.UTC(year, month, 0)).getUTCDate();
  const marked = new Set(
    events.filter((e) => e.eventType !== 'timetable').map((e) => kstDay(e.dueAt ?? e.startAt)),
  );
  return (
    <section className={panel}>
      <h2 className="flex items-center gap-2 text-lg font-semibold text-brand">
        <Clock3 size={18} /> {year}년 {month}월
      </h2>
      <div className="mt-3 grid grid-cols-7 text-center text-xs">
        {['일', '월', '화', '수', '목', '금', '토'].map((d) => (
          <span key={d} className="pb-1 text-muted">
            {d}
          </span>
        ))}
        {Array.from({ length: offset }, (_, i) => (
          <span key={`blank-${i}`} />
        ))}
        {Array.from({ length }, (_, i) => {
          const day = i + 1;
          const has = marked.has(
            `${year}-${String(month).padStart(2, '0')}-${String(day).padStart(2, '0')}`,
          );
          return (
            <span key={day} className="flex flex-col items-center py-0.5">
              <span
                className={`flex h-7 w-7 items-center justify-center rounded-full ${day === date ? 'bg-brand text-surface' : ''}`}
              >
                {day}
              </span>
              <span className={`h-1 w-1 rounded-full ${has ? 'bg-danger' : ''}`} />
            </span>
          );
        })}
      </div>
      <p className="mt-2 text-xs text-muted">점은 일정이 있는 날이에요.</p>
    </section>
  );
}
