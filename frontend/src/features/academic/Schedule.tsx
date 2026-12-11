// 학업 → 일정: month grid of imported and personal deadlines, with the selected day beside or below it.
import { ChevronLeft, ChevronRight } from 'lucide-react';
import { useState } from 'react';
import { Link } from 'react-router-dom';
import { useApi } from '../../lib/useApi';
import { Button } from '../../ui/Button';
import { Card } from '../../ui/Card';
import { Empty, ErrorView, Loading } from '../../ui/StateViews';
import IcsImport from '../campus-life/IcsImport';
import { eventTypeLabel, type HomeEvent } from '../campus-life/logic';
import { sourceLabel } from '../home/source';
import { dayTitle, monthGrid, monthKey, shiftMonth, timeLabel } from './calendar';

const today = () => new Intl.DateTimeFormat('sv-SE', { timeZone: 'Asia/Seoul' }).format(new Date());

const tone: Record<string, string> = {
  assignment_due: 'bg-brand-soft text-brand',
  exam: 'bg-danger/10 text-danger',
  academic_calendar: 'bg-gold/20 text-ink',
  personal: 'bg-canvas text-muted',
};

export default function Schedule() {
  const events = useApi<{ events: HomeEvent[] }>('/events/today');
  const [year, month] = today().split('-').map(Number);
  const [shown, setShown] = useState<[number, number]>([year, month]);
  const [picked, setPicked] = useState(today());

  const list = events.data?.events ?? [];
  const weeks = monthGrid(shown[0], shown[1], list);
  const chosen = weeks.flat().find((c) => c.date === picked);
  const go = (by: number) => {
    const [y, m] = shiftMonth(shown[0], shown[1], by);
    setShown([y, m]);
    setPicked(monthKey(y, m) === today().slice(0, 7) ? today() : `${monthKey(y, m)}-01`);
  };

  return (
    <section className="mx-auto max-w-6xl space-y-4 py-4 lg:py-8">
      <header>
        <Link to="/academic" className="text-sm text-muted">
          학업
        </Link>
        <h1 className="mt-1 text-3xl font-semibold text-brand">일정</h1>
        <p className="mt-1 text-sm text-muted">
          가져온 과제와 시험, 개인 일정을 날짜별로 봐요. 제출 여부는 알 수 없어 표시하지 않아요.
        </p>
      </header>

      {events.loading && !events.data && <Loading />}
      {events.error && !events.data && <ErrorView error={events.error} onRetry={events.reload} />}

      {events.data && (
        <div className="grid gap-4 lg:grid-cols-[minmax(0,1fr)_20rem]">
          <Card className="p-3 sm:p-4">
            <div className="mb-3 flex items-center justify-between gap-2">
              <Button variant="ghost" aria-label="이전 달" onClick={() => go(-1)}>
                <ChevronLeft size={18} />
              </Button>
              <h2 className="text-lg font-semibold" aria-live="polite">
                {shown[0]}년 {shown[1]}월
              </h2>
              <div className="flex gap-1">
                <Button
                  variant="secondary"
                  onClick={() => {
                    setShown([year, month]);
                    setPicked(today());
                  }}
                >
                  오늘
                </Button>
                <Button variant="ghost" aria-label="다음 달" onClick={() => go(1)}>
                  <ChevronRight size={18} />
                </Button>
              </div>
            </div>
            <div className="grid grid-cols-7 text-center text-xs text-muted">
              {['일', '월', '화', '수', '목', '금', '토'].map((d) => (
                <span key={d} className="pb-1">
                  {d}
                </span>
              ))}
            </div>
            <div className="grid grid-cols-7 gap-px overflow-hidden rounded-xl border border-line bg-line">
              {weeks.flat().map((cell) => {
                const day = Number(cell.date.slice(8));
                const isToday = cell.date === today();
                return (
                  <button
                    key={cell.date}
                    type="button"
                    aria-pressed={cell.date === picked}
                    aria-label={`${dayTitle(cell.date)}${cell.events.length ? `, 일정 ${cell.events.length}개` : ''}`}
                    onClick={() => setPicked(cell.date)}
                    className={`flex min-h-[4.75rem] min-w-0 flex-col items-stretch gap-0.5 p-1 text-left sm:min-h-[6.5rem] sm:p-1.5 ${
                      cell.date === picked ? 'bg-brand-soft' : 'bg-surface'
                    } ${cell.inMonth ? '' : 'opacity-45'}`}
                  >
                    <span
                      className={`flex h-6 w-6 items-center justify-center rounded-full text-xs ${
                        isToday ? 'bg-brand text-surface' : ''
                      }`}
                    >
                      {day}
                    </span>
                    {cell.events.slice(0, 2).map((e) => (
                      <span
                        key={e.eventId}
                        className={`truncate rounded px-1 text-[10px] leading-4 sm:text-xs ${tone[e.eventType] ?? tone.personal}`}
                      >
                        {e.title}
                      </span>
                    ))}
                    {cell.events.length > 2 && (
                      <span className="px-1 text-[10px] text-muted sm:text-xs">
                        +{cell.events.length - 2}
                      </span>
                    )}
                  </button>
                );
              })}
            </div>
          </Card>

          <Card aria-label="선택한 날짜의 일정" className="h-fit">
            <h2 className="text-lg font-semibold text-brand">{dayTitle(picked)}</h2>
            {chosen && chosen.events.length === 0 && <Empty>이 날은 일정이 없어요.</Empty>}
            <ul className="mt-2 space-y-2">
              {chosen?.events.map((e) => (
                <li key={e.eventId} className="rounded-xl border border-line p-3">
                  <p className="text-xs text-muted">
                    {eventTypeLabel[e.eventType] ?? '일정'} · {sourceLabel(e)}
                  </p>
                  <p className="mt-0.5 break-keep font-medium">{e.title}</p>
                  {e.description && (
                    <p className="mt-1 line-clamp-3 text-sm text-muted">{e.description}</p>
                  )}
                  <p className="mt-1 text-sm text-muted">
                    {e.dueAt ? '마감 ' : ''}
                    {timeLabel(e)}
                  </p>
                </li>
              ))}
            </ul>
          </Card>
        </div>
      )}

      <IcsImport events={list} onChanged={events.reload} />
    </section>
  );
}
