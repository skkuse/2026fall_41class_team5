import { useCallback, useEffect, useState, type ReactNode } from 'react';
import { Link } from 'react-router-dom';
import { api, ApiClientError, get, post } from '../../../lib/api';
import { Button } from '../../../ui/Button';
import { Empty, ErrorView, Loading } from '../../../ui/StateViews';
import { conflicts, minutes, WEEKDAYS, type Time } from './grid';
import { scopeChip, type Evidence } from '../reviewEvidence';

type Course = {
  id: string;
  code: string;
  name: string;
  professor: string | null;
  credits: number;
  section: string;
  times: Time[];
  room: string | null;
  irregular: boolean;
  addable: boolean;
  review: { rating: number | null; sampleCount: number } | null;
};
type SearchResult = { items: Course[]; total: number; source: string };
type Draft = { items: Course[]; source: string };

const LIMIT = 30;
const DAY_START = 9 * 60;
const HOUR_PX = 48;
const timeText = (times: Time[]) =>
  times.map((t) => `${t.day} ${t.start}–${t.end}`).join(', ') || '등록 정보 없음';
const tab = (on: boolean) =>
  `min-h-11 flex-1 rounded-lg border px-3 text-sm ${on ? 'border-brand bg-brand text-surface' : 'border-line bg-surface'}`;

function WeekGrid({ items, onPick }: { items: Course[]; onPick: (course: Course) => void }) {
  const last = Math.max(18 * 60, ...items.flatMap((c) => c.times.map((t) => minutes(t.end))));
  const hours = Array.from(
    { length: Math.ceil((last - DAY_START) / 60) },
    (_, i) => DAY_START / 60 + i,
  );
  const height = hours.length * HOUR_PX;
  return (
    <div className="mt-3 grid grid-cols-[2.25rem_repeat(5,minmax(0,1fr))] text-xs">
      <span />
      {WEEKDAYS.map((day) => (
        <span key={day} className="pb-1 text-center font-semibold">
          {day}
        </span>
      ))}
      <div className="relative" style={{ height }}>
        {hours.map((hour, i) => (
          <span key={hour} className="absolute text-muted" style={{ top: i * HOUR_PX }}>
            {hour}
          </span>
        ))}
      </div>
      {WEEKDAYS.map((day) => (
        <div key={day} className="relative border-l border-line" style={{ height }}>
          {hours.map((hour, i) => (
            <div
              key={hour}
              className="absolute inset-x-0 border-t border-line"
              style={{ top: i * HOUR_PX }}
            />
          ))}
          {items.flatMap((course) =>
            course.times
              .filter((t) => t.day === day)
              .map((t) => (
                <button
                  key={`${course.id}-${t.start}`}
                  type="button"
                  onClick={() => onPick(course)}
                  className="absolute inset-x-0.5 overflow-hidden rounded-md border border-brand/30 bg-brand-soft p-1 text-left leading-tight"
                  style={{
                    top: ((minutes(t.start) - DAY_START) / 60) * HOUR_PX,
                    height: ((minutes(t.end) - minutes(t.start)) / 60) * HOUR_PX,
                  }}
                >
                  <strong className="block break-all">{course.name}</strong>
                  <span className="text-muted">{t.start}</span>
                </button>
              )),
          )}
        </div>
      ))}
    </div>
  );
}

function Detail({
  course,
  draft,
  synthetic,
  busy,
  message,
  onToggle,
  onClose,
}: {
  course: Course;
  draft: Course[];
  synthetic: boolean;
  busy: boolean;
  message: string;
  onToggle: () => void;
  onClose: () => void;
}) {
  const added = draft.some((c) => c.id === course.id);
  const clash = added ? [] : conflicts(course.times, draft);
  const rows: [string, string][] = [
    ['담당 교수', course.professor || '등록 정보 없음'],
    ['학점', String(course.credits)],
    ['시간', timeText(course.times)],
    ['강의실', course.room || '등록 정보 없음'],
    ['과제량·시험 방식', '확인 가능한 정보 없음'],
    ['졸업요건 기여', '확인 불가 (공식 근거가 있는 규칙이 아직 없어요)'],
  ];
  return (
    <div
      role="dialog"
      aria-modal="true"
      aria-label={`${course.name} 상세`}
      className="fixed inset-0 z-20 flex items-end bg-ink/30 sm:items-center sm:justify-center"
      onClick={onClose}
      onKeyDown={(e) => e.key === 'Escape' && onClose()}
    >
      <div
        className="max-h-[85vh] w-full overflow-auto rounded-t-2xl bg-surface p-5 sm:max-w-lg sm:rounded-2xl"
        onClick={(e) => e.stopPropagation()}
      >
        <div className="flex items-start justify-between gap-3">
          <div>
            <p className="text-xs text-muted">
              {course.code} · 분반 {course.section}
              {synthetic && ' · 합성 데이터'}
            </p>
            <h2 className="text-xl font-semibold text-brand">{course.name}</h2>
          </div>
          <Button variant="ghost" autoFocus onClick={onClose}>
            닫기
          </Button>
        </div>
        <dl className="mt-3 grid grid-cols-2 gap-3 text-sm">
          {rows.map(([label, value]) => (
            <div key={label}>
              <dt className="text-muted">{label}</dt>
              <dd>{value}</dd>
            </div>
          ))}
        </dl>
        <p className="mt-3 rounded-lg bg-brand-soft p-3 text-sm">
          {course.review
            ? `강의평 집계 · 평균 ${course.review.rating ?? '없음'} · 표본 ${course.review.sampleCount}개`
            : '강의평 집계 정보 없음'}
        </p>
        <p className="mt-3 text-sm">
          {course.irregular
            ? '수업 시간이 없거나 주말 수업이라 월~금 시간표에는 추가할 수 없어요.'
            : added
              ? '내 시간표에 담긴 강의예요.'
              : clash.length
                ? `시간 겹침: ${clash.map((c) => c.name).join(', ')}`
                : '현재 담은 강의와 겹치지 않아요.'}
        </p>
        {message && (
          <p role="alert" className="mt-2 text-sm text-danger">
            {message}
          </p>
        )}
        <div className="mt-3 flex flex-wrap items-center gap-3">
          <Button
            disabled={busy || (!added && (!course.addable || !!clash.length))}
            onClick={onToggle}
          >
            {added ? '시간표에서 삭제' : '시간표에 추가'}
          </Button>
          <Link
            className="inline-flex min-h-11 items-center text-sm text-brand underline"
            to={`/chat?course=${encodeURIComponent(course.name)}`}
          >
            Ask Campus에 물어보기
          </Link>
        </div>
      </div>
    </div>
  );
}

export default function BetaPage({ planner }: { planner: ReactNode }) {
  // Ask Campus "자동설계에서 비교" links here with ?plans=… : open the planner with those candidates.
  const [mode, setMode] = useState<'draft' | 'planner'>(() =>
    new URLSearchParams(window.location.search).has('plans') ? 'planner' : 'draft',
  );
  const [evidence, setEvidence] = useState<Record<string, Evidence>>({});
  const [mobile, setMobile] = useState<'search' | 'grid'>('search');
  const [query, setQuery] = useState('');
  const [result, setResult] = useState<SearchResult | null>(null);
  const [draft, setDraft] = useState<Draft | null>(null);
  const [selected, setSelected] = useState<Course | null>(null);
  const [error, setError] = useState<ApiClientError | null>(null);
  const [message, setMessage] = useState('');
  const [busy, setBusy] = useState(false);

  const load = useCallback(async (q: string) => {
    try {
      setError(null);
      const [found, mine] = await Promise.all([
        get<SearchResult>(`/timetables/beta/courses?q=${encodeURIComponent(q)}&limit=${LIMIT}`),
        get<Draft>('/timetables/beta/draft'),
      ]);
      setResult(found);
      setDraft(mine);
      const ids = found.items.map((c) => c.id).slice(0, 60);
      if (ids.length)
        void get<{ items: Evidence[] }>(
          `/timetables/beta/review-evidence?ids=${encodeURIComponent(ids.join(','))}`,
        )
          .then((body) => setEvidence(Object.fromEntries(body.items.map((e) => [e.courseId, e]))))
          .catch(() => setEvidence({})); // chips are optional
    } catch (e) {
      setError(e as ApiClientError);
    }
  }, []);
  useEffect(() => {
    void load('');
  }, [load]);

  const items = draft?.items ?? [];
  const synthetic = result?.source === 'synthetic';
  const open = (course: Course) => {
    setMessage('');
    setSelected(course);
  };
  const toggle = async (course: Course) => {
    setBusy(true);
    setMessage('');
    const path = `/timetables/beta/draft/${encodeURIComponent(course.id)}`;
    try {
      setDraft(
        items.some((c) => c.id === course.id)
          ? await api<Draft>('DELETE', path)
          : await post<Draft>(path),
      );
    } catch (e) {
      setMessage(e instanceof ApiClientError ? e.message : '변경하지 못했어요.');
    } finally {
      setBusy(false);
    }
  };

  return (
    <div className="py-3">
      <div className="flex gap-2" role="group" aria-label="시간표 작업 선택">
        <button
          type="button"
          aria-pressed={mode === 'draft'}
          className={tab(mode === 'draft')}
          onClick={() => setMode('draft')}
        >
          직접 담기
        </button>
        <button
          type="button"
          aria-pressed={mode === 'planner'}
          className={tab(mode === 'planner')}
          onClick={() => setMode('planner')}
        >
          조건으로 자동 설계
        </button>
      </div>
      {mode === 'planner' ? (
        planner
      ) : (
        <section className="space-y-3 py-4">
          <header>
            <h1 className="text-2xl font-semibold text-brand">강의 탐색 · 시간표</h1>
            <p className="mt-1 text-sm text-muted">
              {synthetic
                ? '시연용 합성 강의예요. 실제 개설 강의가 아니에요.'
                : '2026-2 과거 학기 카탈로그예요. 2027-1 개설 여부는 수강신청 시스템에서 확인해 주세요.'}
            </p>
          </header>
          {error && <ErrorView error={error} onRetry={() => void load(query)} />}
          <div className="flex gap-2 md:hidden" role="group" aria-label="모바일 보기 전환">
            <button
              type="button"
              aria-pressed={mobile === 'search'}
              className={tab(mobile === 'search')}
              onClick={() => setMobile('search')}
            >
              강의 검색
            </button>
            <button
              type="button"
              aria-pressed={mobile === 'grid'}
              className={tab(mobile === 'grid')}
              onClick={() => setMobile('grid')}
            >
              내 시간표 ({items.length})
            </button>
          </div>
          <div className="grid gap-4 md:grid-cols-[minmax(15rem,20rem)_minmax(0,1fr)]">
            <aside
              aria-label="강의 검색 패널"
              className={`${mobile === 'grid' ? 'hidden md:block' : ''} rounded-2xl border border-line bg-surface p-3`}
            >
              <form
                className="flex gap-2"
                onSubmit={(e) => {
                  e.preventDefault();
                  void load(query);
                }}
              >
                <input
                  aria-label="강의 검색어"
                  className="min-h-11 min-w-0 flex-1 rounded-lg border border-line bg-canvas px-2"
                  placeholder="과목명·코드·교수·분반"
                  value={query}
                  onChange={(e) => setQuery(e.target.value)}
                />
                <Button type="submit">검색</Button>
              </form>
              {!result && !error && <Loading />}
              {result && (
                <p className="mt-2 text-xs text-muted">
                  {result.total}개 중 {result.items.length}개 표시
                  {result.total > result.items.length && ' · 검색어로 좁혀 주세요'}
                </p>
              )}
              {result?.total === 0 && <Empty>검색 결과가 없어요.</Empty>}
              <ul className="mt-2 max-h-[32rem] divide-y divide-line overflow-auto">
                {result?.items.map((course) => (
                  <li key={course.id}>
                    <button
                      type="button"
                      onClick={() => open(course)}
                      className="w-full py-3 text-left"
                    >
                      <span className="flex justify-between gap-2">
                        <strong>{course.name}</strong>
                        <span className="shrink-0 text-xs text-muted">
                          {course.credits}학점
                          {evidence[course.id] && ` · ${scopeChip(evidence[course.id])}`}
                        </span>
                      </span>
                      <span className="block text-xs text-muted">
                        {course.professor || '교수 정보 없음'} · {course.code}-{course.section}
                      </span>
                      <span className="block text-xs text-muted">{timeText(course.times)}</span>
                      {course.irregular && (
                        <span className="block text-xs text-danger">
                          시간 미정·주말 · 추가 불가
                        </span>
                      )}
                    </button>
                  </li>
                ))}
              </ul>
            </aside>
            <div
              className={`${mobile === 'search' ? 'hidden md:block' : ''} rounded-2xl border border-line bg-surface p-3`}
            >
              <h2 className="font-semibold">
                내 베타 시간표{' '}
                <span className="text-sm font-normal text-muted">
                  {items.reduce((sum, c) => sum + c.credits, 0)}학점
                </span>
              </h2>
              <WeekGrid items={items} onPick={open} />
              {!items.length && (
                <p className="mt-2 text-sm text-muted">검색 결과에서 강의를 골라 담아 보세요.</p>
              )}
            </div>
          </div>
        </section>
      )}
      {selected && (
        <Detail
          course={selected}
          draft={items}
          synthetic={!!synthetic}
          busy={busy}
          message={message}
          onToggle={() => void toggle(selected)}
          onClose={() => setSelected(null)}
        />
      )}
    </div>
  );
}
