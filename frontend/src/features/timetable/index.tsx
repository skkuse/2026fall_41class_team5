import { useEffect, useState } from 'react';
import { Link } from 'react-router-dom';
import { ApiClientError, get, post } from '../../lib/api';
import type { components } from '../../lib/api-types.gen';
import type { TimetablePlan, TimetableResponse } from '../../lib/types';
import { useApi, type ApiState } from '../../lib/useApi';
import { DemoBadge } from '../../ui/DemoBadge';
import BetaPage from './beta/BetaPage';
import { TranscriptPanel } from './TranscriptPanel';
import { ClockGrid } from './ClockGrid';
import { ReviewEvidencePanel } from './ReviewEvidencePanel';
import {
  changedCourseIds,
  commuteLines,
  compareRows,
  courseKind,
  dayCards,
  scopeChip,
  type SwapResponse,
} from './reviewEvidence';
import { Empty, ErrorView, Loading } from '../../ui/StateViews';
import {
  DAYS,
  DAY_LABEL,
  asksSaveMode,
  changedCourses,
  COMPLETED_REQUIRED_CODE,
  transcriptMissing,
  PICKER_PERIODS,
  REQUEST_MAX,
  cellKey,
  planCopyText,
  savedCopyText,
  slotsFromCells,
  toggleCell,
  dataSourceOf,
  effectiveFreeDays,
  clockBlocks,
  clockText,
  hasClockConflict,
  type CatalogTime,
  periodClock,
  toggleDay,
  type Day,
  reviewChip,
  summaryBody,
  isAiSummary,
  splitGraduationTodos,
  reviewMetrics,
  type TodoKind,
} from './helpers';

type SaveResponse = components['schemas']['SaveResponse'];
type SavedTimetables = components['schemas']['SavedTimetables'];
type Profile = components['schemas']['Profile'];
type Residence = 'commute' | 'dorm';

const TODO_TITLE: Record<TodoKind, string> = {
  required: '꼭 들어야 하는 과목',
  choice: '골라서 들어야 하는 과목',
  info: '참고',
  check: '이수내역으로는 알 수 없어요',
  unverified: '출처에서 확인하지 못한 값',
};
const TODO_ORDER: TodoKind[] = ['required', 'choice', 'info', 'check', 'unverified'];

/** "졸업까지 남은 것": graduation items the credit bars cannot show (backend notes marked as todo). */
function GraduationTodos({ notes }: { notes: string[] }) {
  const { todos } = splitGraduationTodos(notes);
  if (todos.length === 0) return null;
  return (
    <section
      aria-label="졸업까지 남은 것"
      data-testid="graduation-todos"
      className="rounded-xl border border-line p-3 text-sm"
    >
      <h3 className="font-semibold">졸업까지 남은 것</h3>
      {TODO_ORDER.filter((kind) => todos.some((t) => t.kind === kind)).map((kind) => (
        <div key={kind} className="mt-2">
          <p
            className={`text-xs ${kind === 'unverified' || kind === 'check' ? 'text-muted' : 'text-accent'}`}
          >
            {TODO_TITLE[kind]}
          </p>
          <ul className="mt-1 list-disc pl-5">
            {todos
              .filter((t) => t.kind === kind)
              .map((t) => (
                <li key={t.text}>{t.text}</li>
              ))}
          </ul>
        </div>
      ))}
    </section>
  );
}

/** Card indicators from review statistics: mean rating and how often reviews mention assignments/teams/exams. */
function ReviewMetricsBar({ workload }: { workload: string }) {
  const m = reviewMetrics(workload);
  if (!m) return null;
  return (
    <span data-testid="review-metrics" className="mt-1 flex flex-wrap items-center gap-3 text-xs">
      {m.rating !== null && (
        <span aria-label={`평균 별점 ${m.rating}점`} className="font-semibold text-accent">
          ★ {m.rating.toFixed(1)}
        </span>
      )}
      {m.loads.map((load) => (
        <span
          key={load.label}
          className="flex items-center gap-1"
          title="이 단어를 언급한 후기 비율"
        >
          {load.label}
          <span className="inline-block h-1.5 w-12 rounded-full bg-surface-alt">
            <span
              className="block h-1.5 rounded-full bg-accent"
              style={{ width: `${load.percent}%` }}
            />
          </span>
          <span className="text-muted">{load.percent}%</span>
        </span>
      ))}
    </span>
  );
}

const SaveMsg = ({ text }: { text: string }) => (
  <p role="status" className="mt-2 text-sm text-accent">
    {text}
  </p>
);

const BETA = import.meta.env.VITE_CP_BETA === '1';

function Plan({
  plan,
  onSaved,
  onRegenerate,
  onSwapped,
  openCourseId,
  onlyIds,
  notes,
}: {
  plan: TimetablePlan;
  onSaved: () => void;
  onRegenerate: () => void;
  onSwapped?: (result: SwapResponse) => void;
  /** Ask Campus link: open this section's review panel on arrival. */
  openCourseId?: string | null;
  /** "바뀐 과목만 보기": only these courses are listed. */
  onlyIds?: Set<string> | null;
  /** Commute lines for this candidate. */
  notes?: string[];
}) {
  const [saving, setSaving] = useState(false);
  const [changed, setChanged] = useState<string[] | null>(null);
  const [askSaveMode, setAskSaveMode] = useState(false);
  const [message, setMessage] = useState<string | null>(null);
  const [saveError, setSaveError] = useState<ApiClientError | null>(null);
  const [realTimes, setRealTimes] = useState<Record<string, CatalogTime[]>>({});
  const ids = plan.courses.map((course) => course.courseId).join(',');
  useEffect(() => {
    // The API Slot is period-based; the catalog has each section's real clock times (e.g. 09:00-09:50).
    let alive = true;
    get<{ items: Array<{ id: string; times: CatalogTime[] }> }>(
      `/timetables/beta/courses/by-id?ids=${encodeURIComponent(ids)}`,
    )
      .then((body) => {
        if (alive)
          setRealTimes(Object.fromEntries(body.items.map((item) => [item.id, item.times])));
      })
      .catch(() => undefined); // fall back to the clock of each period
    return () => {
      alive = false;
    };
  }, [ids]);
  const blocks = clockBlocks(plan.courses, realTimes);
  const [selectedCourseId, setSelectedCourseId] = useState<string | null>(
    openCourseId && plan.courses.some((c) => c.courseId === openCourseId) ? openCourseId : null,
  );
  const selectedCourse = plan.courses.find((course) => course.courseId === selectedCourseId);
  const timetableConflict = hasClockConflict(blocks);
  const save = async (mode?: 'overwrite' | 'append') => {
    setSaving(true);
    setSaveError(null);
    setMessage(null);
    setChanged(null);
    try {
      await post<SaveResponse>(`/timetables/${plan.timetableId}/save`, mode ? { mode } : {});
      setAskSaveMode(false);
      setMessage('저장했어요.');
      onSaved();
    } catch (caught) {
      const err = caught as ApiClientError;
      const moved = changedCourses(err.code, err.fields);
      setAskSaveMode(false);
      if (asksSaveMode(err.code)) setAskSaveMode(true);
      else if (moved) setChanged(moved);
      else setSaveError(err);
    } finally {
      setSaving(false);
    }
  };
  return (
    <article className="rounded-2xl border border-line bg-surface p-4">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div>
          <h2 className="font-semibold">{plan.totalCredits}학점</h2>
          <p className="text-sm text-muted">{plan.reason}</p>
        </div>
        <div className="flex gap-2">
          <button
            className="rounded-lg border border-line px-3 py-1 text-sm"
            onClick={() => void navigator.clipboard?.writeText(planCopyText(plan.courses))}
          >
            과목 코드 복사
          </button>
          <button
            disabled={saving}
            className="rounded-lg bg-accent px-3 py-1 text-sm text-white disabled:opacity-50"
            onClick={() => void save()}
          >
            {saving ? '저장 중…' : '이 시간표 저장'}
          </button>
        </div>
      </div>
      {askSaveMode && (
        <div role="alert" className="mt-3 rounded-lg border border-line bg-surface-alt p-3 text-sm">
          <p>이미 저장한 시간표가 있어요. 덮어쓸까요, 추가할까요?</p>
          <div className="mt-2 flex gap-2">
            <button
              className="rounded-lg border border-line px-3 py-1"
              onClick={() => void save('overwrite')}
            >
              덮어쓰기
            </button>
            <button
              className="rounded-lg border border-line px-3 py-1"
              onClick={() => void save('append')}
            >
              추가 저장
            </button>
            <button className="px-3 py-1 text-muted" onClick={() => setAskSaveMode(false)}>
              취소
            </button>
          </div>
        </div>
      )}
      {changed && (
        <div
          role="alert"
          className="mt-3 rounded-lg border border-danger/40 bg-danger/10 p-3 text-sm"
        >
          <p>시간표를 만든 뒤에 바뀐 과목이 있어서 저장하지 않았어요.</p>
          <ul className="mt-1 list-disc pl-5">
            {changed.map((line) => (
              <li key={line}>{line}</li>
            ))}
          </ul>
          <button
            className="mt-2 rounded-lg bg-accent px-3 py-1 text-white"
            onClick={() => {
              setChanged(null);
              onRegenerate();
            }}
          >
            같은 조건으로 다시 만들기
          </button>
        </div>
      )}
      {BETA && (
        <p className="mt-2 text-xs text-muted">
          저장하면 &lsquo;저장한 시간표&rsquo;에 남아요. 홈에 보이는 &lsquo;직접 담은
          시간표&rsquo;는 바뀌지 않아요. 과목 칸을 누르면 강의평 근거와 다른 분반을 볼 수 있어요.
        </p>
      )}
      {message && <SaveMsg text={message} />}
      {saveError && <ErrorView error={saveError} onRetry={() => void save()} />}
      {timetableConflict && (
        <p role="alert" className="mt-3 rounded-lg bg-danger/10 p-2 text-sm text-danger">
          시간 겹침이 감지됐어요. 저장 전 과목을 다시 확인해 주세요.
        </p>
      )}
      <p className="mt-4 text-xs text-muted">
        수업 시각은 2026-2 강좌시간표의 실제 시각이에요. 75분·50분 수업도 그 시각 그대로 보여요.
      </p>
      {BETA && notes && notes.length > 0 && (
        <ul className="mt-2 flex flex-wrap gap-2 text-xs" aria-label="통학 근거">
          {notes.map((n) => (
            <li key={n} className="rounded-full bg-surface-alt px-2 py-1">
              {n}
            </li>
          ))}
        </ul>
      )}
      {BETA && (
        <p className="mt-2 text-xs text-muted">
          캠퍼스 간 이동 가능 여부 확인 필요 · 이번 학기 공식 강의계획서 정보는 연결되지 않았어요.
        </p>
      )}
      <ClockGrid blocks={blocks} onPick={setSelectedCourseId} />
      {BETA && (
        <ul className="mt-3 grid gap-2 sm:hidden" aria-label="요일별 카드">
          {dayCards(blocks, clockText).map((d) => (
            <li key={d.day} className="rounded-xl border border-line p-3 text-sm">
              <p className="font-semibold">{DAY_LABEL[d.day]}요일</p>
              <ul className="mt-1 space-y-1">
                {d.items.map((it) => (
                  <li key={it}>{it}</li>
                ))}
              </ul>
            </li>
          ))}
        </ul>
      )}
      {BETA && (
        <ul className="mt-3 space-y-1 text-sm" aria-label="시간표 구성">
          {plan.courses
            .filter((c) => !onlyIds || onlyIds.has(c.courseId))
            .map((c) => {
              const kind = courseKind(c.category, c.courseCode);
              return (
                <li key={c.courseId} className="flex flex-wrap items-center gap-2">
                  <span
                    className={`rounded px-1 text-xs ${kind === '타과' || kind === '2전공' ? 'bg-accent text-white' : kind === '교양' ? 'bg-surface-alt' : 'bg-brand-soft text-brand'}`}
                  >
                    {kind === '타과' || kind === '2전공'
                      ? `${kind === '2전공' ? '2전공' : '타과 과목'}${c.category.replace(/^(타과|2전공)/, '')}`
                      : kind}
                  </span>
                  <span>
                    {c.courseName} · {c.credits}학점
                  </span>
                  {kind === '타과' && <span className="text-xs text-warn">수강 제한 미확인</span>}
                  <button
                    type="button"
                    className="min-h-11 text-xs text-accent underline"
                    onClick={() => setSelectedCourseId(c.courseId)}
                  >
                    강의평 보기
                  </button>
                </li>
              );
            })}
        </ul>
      )}
      {selectedCourse && (
        <div
          role="dialog"
          aria-modal="true"
          className="fixed inset-0 z-20 flex items-end bg-black/30 sm:items-stretch sm:justify-end"
          onClick={() => setSelectedCourseId(null)}
        >
          <div
            className="max-h-[85vh] w-full overflow-y-auto rounded-t-2xl bg-surface p-5 shadow-xl sm:max-h-none sm:max-w-md sm:rounded-none sm:rounded-l-2xl"
            onClick={(event) => event.stopPropagation()}
          >
            <div className="flex items-start justify-between gap-3">
              <div>
                <p className="text-xs text-muted">
                  {selectedCourse.courseCode} · 분반 {selectedCourse.section}
                </p>
                <h3 className="mt-1 text-lg font-semibold">{selectedCourse.courseName}</h3>
              </div>
              <button
                type="button"
                className="text-muted"
                onClick={() => setSelectedCourseId(null)}
              >
                닫기
              </button>
            </div>
            <dl className="mt-4 grid grid-cols-2 gap-3 text-sm">
              <div>
                <dt className="text-muted">학점</dt>
                <dd>{selectedCourse.credits}</dd>
              </div>
              <div>
                <dt className="text-muted">강의실</dt>
                <dd>{selectedCourse.classroom ?? '등록 정보 없음'}</dd>
              </div>
              <div className="col-span-2">
                <dt className="text-muted">시간</dt>
                <dd>
                  {blocks
                    .filter((b) => b.courseId === selectedCourse.courseId)
                    .map((b) => `${DAY_LABEL[b.day]} ${clockText(b.start)}~${clockText(b.end)}`)
                    .join(', ') || '등록 정보 없음'}
                </dd>
              </div>
              {!BETA && (
                <div>
                  <dt className="text-muted">담당 교수</dt>
                  <dd>등록 정보 없음</dd>
                </div>
              )}
            </dl>
            {BETA && (
              <ReviewEvidencePanel
                timetableId={plan.timetableId}
                courseId={selectedCourse.courseId}
                onSwapped={(result) => {
                  setSelectedCourseId(null);
                  onSwapped?.(result);
                }}
              />
            )}
            {selectedCourse.reviewSummary && (
              <p className="mt-4 rounded-lg bg-surface-alt p-3 text-sm">
                {
                  reviewChip(
                    selectedCourse.reviewSummary.reviewCount,
                    selectedCourse.reviewSummary.summary,
                  ).text
                }
                <br />
                {!reviewChip(selectedCourse.reviewSummary.reviewCount).insufficient &&
                  summaryBody(selectedCourse.reviewSummary.summary)}
                <ReviewMetricsBar workload={selectedCourse.reviewSummary.workload} />
              </p>
            )}
            <Link
              className="mt-4 inline-block text-sm text-accent underline"
              to={`/chat?course=${encodeURIComponent(selectedCourse.courseName)}`}
            >
              이 과목을 에이전트에게 물어보기
            </Link>
          </div>
        </div>
      )}
      {plan.courses.some((c) => c.reviewSummary) && (
        <div className="mt-4 space-y-2 text-sm">
          <p className="text-xs text-muted">
            {plan.courses.some((c) => isAiSummary(c.reviewSummary?.summary))
              ? '수강 후기 요약 · AI 요약은 후기를 바탕으로 AI가 쓰고 통계와 맞는지 확인한 글이에요. 규칙 기반 요약은 후기 통계로 만들었어요. 둘 다 실제 후기 원문이 아니에요'
              : '수강 후기 요약 · 후기 통계에서 규칙으로 만든 요약이며 실제 후기 원문이 아니에요'}
          </p>
          {plan.courses.map((c) => {
            const rs = c.reviewSummary;
            if (!rs) return null;
            const chip = reviewChip(rs.reviewCount, rs.summary);
            return (
              <div key={c.courseId}>
                <strong>{c.courseName}</strong>{' '}
                <span className="rounded border px-1 text-xs text-muted">{chip.text}</span>
                {!chip.insufficient && (
                  <>
                    <ReviewMetricsBar workload={rs.workload} />
                    <p className="text-xs text-muted">
                      {summaryBody(rs.summary)}
                      {rs.pros.length > 0 && ` · 장점: ${rs.pros.join(', ')}`}
                      {rs.cons.length > 0 && ` · 유의: ${rs.cons.join(', ')}`}
                      {` · 부담: ${reviewMetrics(rs.workload)?.workload ?? rs.workload}`}
                    </p>
                  </>
                )}
              </div>
            );
          })}
        </div>
      )}
      <div className="mt-4 grid gap-2 sm:grid-cols-2">
        {plan.graduationStatus.map((item) => (
          <div key={item.category}>
            <div className="flex justify-between text-sm">
              <span>{item.category}</span>
              <span>
                {item.completed + item.planned}/{item.required}
              </span>
            </div>
            <div className="mt-1 h-2 rounded-full bg-surface-alt">
              <div
                className="h-2 rounded-full bg-accent"
                style={{
                  width: `${Math.min(100, ((item.completed + item.planned) / Math.max(item.required, 1)) * 100)}%`,
                }}
              />
            </div>
          </div>
        ))}
      </div>
    </article>
  );
}

function SavedList({ state }: { state: ApiState<SavedTimetables> }) {
  const { data, loading, error, reload } = state;
  return (
    <section aria-label="저장한 시간표" className="space-y-2">
      <h2 className="text-lg font-semibold">저장한 시간표</h2>
      {loading && !data && <Loading label="저장한 시간표를 불러오는 중이에요" />}
      {error && <ErrorView error={error} onRetry={reload} />}
      {data && data.timetables.length === 0 && <Empty>아직 저장한 시간표가 없어요.</Empty>}
      {data?.timetables.map((t, index) => (
        <article
          key={`${t.timetableId}-${t.createdAt}-${index}`}
          className="rounded-xl border border-line bg-surface p-3 text-sm"
        >
          <p className="font-semibold">
            {t.semester} · {t.totalCredits}학점
          </p>
          <p className="mt-1 break-all text-muted">{t.courseCodes.join(', ')}</p>
          <button
            className="mt-2 rounded-lg border border-line px-3 py-1"
            onClick={() => void navigator.clipboard?.writeText(savedCopyText(t.courseCodes))}
          >
            과목 코드 복사
          </button>
        </article>
      ))}
    </section>
  );
}

function LegacyPage() {
  const [request, setRequest] = useState('AI 수업 듣고 싶고, 금요일은 공강');
  const [semester, setSemester] = useState('2027-1');
  const [courseQuery, setCourseQuery] = useState('');
  const [minCredits, setMinCredits] = useState(9);
  const [maxCredits, setMaxCredits] = useState(18);
  const [freeDays, setFreeDays] = useState<Day[]>([]);
  const [touched, setTouched] = useState(false);
  const saved = useApi<SavedTimetables>('/timetables/saved');
  const [keepLunch, setKeepLunch] = useState(false);
  const [avoidCells, setAvoidCells] = useState<string[]>([]);
  const profile = useApi<Profile>('/profile');
  const [residence, setResidence] = useState<Residence | null>(null);
  const [commuteMinutes, setCommuteMinutes] = useState<number | ''>('');
  const [commuteAware, setCommuteAware] = useState(true);
  const [onlyChanged, setOnlyChanged] = useState(false);
  const openCourse =
    typeof window === 'undefined'
      ? null
      : new URLSearchParams(window.location.search).get('course');
  const askResidence = profile.data != null && !profile.data.residence;
  const residenceMissing = askResidence && residence === null;
  const [response, setResponse] = useState<TimetableResponse | null>(null);
  const [error, setError] = useState<ApiClientError | null>(null);
  const [loading, setLoading] = useState(false);
  const [active, setActive] = useState(0);
  const [needTranscript, setNeedTranscript] = useState(false);
  const [linked, setLinked] = useState<TimetablePlan[] | null>(null);
  const [swapNote, setSwapNote] = useState<string | null>(null);
  // Ask Campus "자동설계에서 비교" opens the same stored candidates: /timetable?plans=12,13
  useEffect(() => {
    const ids = new URLSearchParams(window.location.search).get('plans');
    if (!BETA || !ids) return;
    get<{ plans: TimetablePlan[] }>(`/timetables/beta/plans?ids=${encodeURIComponent(ids)}`)
      .then((body) => setLinked(body.plans))
      .catch((e: ApiClientError) => setError(e));
  }, []);
  const shown = response?.status === 'ok' ? response.plans : linked;
  const replaceShown = (result: SwapResponse) => {
    const next = (shown ?? []).map((p, i) => (i === active ? result.plan : p));
    if (response?.status === 'ok') setResponse({ ...response, plans: next });
    else setLinked(next);
    const { from, to } = result.change;
    setSwapNote(
      `${from.courseName}: ${from.professor ?? '교수 미상'} ${from.times} (${scopeChip(from)}) → ` +
        `${to.professor ?? '교수 미상'} ${to.times} (${scopeChip(to)}). 다른 과목은 그대로예요.`,
    );
  };
  const generate = async () => {
    setLoading(true);
    setError(null);
    try {
      const result = await post<TimetableResponse>(
        BETA ? '/timetables/beta/generate' : '/timetables/generate',
        {
          ...(BETA ? { commuteAware } : {}),
          semester,
          request,
          ...(askResidence && residence
            ? {
                residence,
                ...(residence === 'commute' && commuteMinutes !== '' ? { commuteMinutes } : {}),
              }
            : {}),
          conditions: {
            minCredits,
            maxCredits,
            freeDays: effectiveFreeDays(touched, freeDays),
            keepLunch,
            avoidSlots: slotsFromCells(avoidCells),
          },
        },
      );
      if (askResidence && residence) profile.reload();
      setResponse(result);
      setLinked(null);
      setSwapNote(null);
      setNeedTranscript(transcriptMissing(result.parsedConditions.notes));
      if (!touched) setFreeDays(result.parsedConditions.freeDays);
      setActive(0);
    } catch (caught) {
      const err = caught as ApiClientError;
      if (err.code === COMPLETED_REQUIRED_CODE) {
        setNeedTranscript(true);
        setResponse(null);
      } else setError(err);
    } finally {
      setLoading(false);
    }
  };
  const applySuggestion = (change: Record<string, unknown>) => {
    if (Array.isArray(change.freeDays)) {
      setFreeDays(change.freeDays as Day[]);
      setTouched(true);
    }
    if (typeof change.minCredits === 'number') setMinCredits(change.minCredits);
    if (Array.isArray(change.avoidSlots) && change.avoidSlots.length === 0) setAvoidCells([]);
    if (change.keepLunch === false) setKeepLunch(false);
  };
  return (
    <section className="space-y-6 py-6 pb-28">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <h1 className="text-2xl font-semibold text-brand">시간표 설계</h1>
          <p className="mt-1 text-muted">조건을 정하면 충돌을 검증한 계획을 보여드려요.</p>
          {semester !== '2026-2' && (
            <p className="mt-2 max-w-2xl rounded-lg border border-line bg-surface-alt p-3 text-sm text-muted">
              2027년 1학기 시간표는 예상안이에요. 어떤 데이터로 만들었는지는 만든 뒤 결과 위
              안내에서 확인하고, 실제 개설 여부는 수강신청 시스템에서 확인해 주세요.
            </p>
          )}
        </div>
        <DemoBadge />
      </div>
      {needTranscript ? (
        <TranscriptPanel
          key="required"
          required
          onSaved={() => {
            setNeedTranscript(false);
            void generate();
          }}
        />
      ) : (
        <TranscriptPanel key="optional" />
      )}
      <form
        className="rounded-2xl border border-line bg-surface p-4"
        onSubmit={(event) => {
          event.preventDefault();
          void generate();
        }}
      >
        <div className="mb-4 grid gap-4 sm:grid-cols-2">
          <label>
            학기
            <select
              className="mt-1 w-full rounded-lg border border-line bg-surface-alt p-2"
              value={semester}
              onChange={(event) => setSemester(event.target.value)}
            >
              <option value="2027-1">2027년 1학기 (예상)</option>
              <option value="2026-2">2026년 2학기</option>
            </select>
          </label>
          <label>
            과목 찾기
            <input
              className="mt-1 w-full rounded-lg border border-line bg-surface-alt p-2"
              placeholder="과목명·코드·분반"
              value={courseQuery}
              onChange={(event) => setCourseQuery(event.target.value)}
            />
          </label>
        </div>
        {BETA && profile.data?.residence === 'commute' && (
          <label className="mb-4 flex min-h-11 items-center gap-2 text-sm">
            <input
              type="checkbox"
              checked={commuteAware}
              onChange={(e) => setCommuteAware(e.target.checked)}
            />
            통학 고려 (등교일이 적은 안을 먼저 보여 줘요)
            {profile.data.commuteMinutes != null && (
              <span className="text-xs text-muted">
                입력한 통학시간 {profile.data.commuteMinutes}분
              </span>
            )}
          </label>
        )}
        {askResidence && (
          <fieldset className="mb-4 rounded-xl border border-line p-3">
            <legend className="px-1 text-sm font-semibold">
              통학 여부 (처음 한 번만 물어봐요)
            </legend>
            <div className="flex flex-wrap items-center gap-2">
              {(
                [
                  ['commute', '통학'],
                  ['dorm', '기숙사'],
                ] as const
              ).map(([value, label]) => (
                <button
                  type="button"
                  key={value}
                  aria-pressed={residence === value}
                  className={`rounded-full border px-3 py-1 ${residence === value ? 'border-accent bg-brand-soft text-accent' : 'border-line'}`}
                  onClick={() => setResidence(value)}
                >
                  {label}
                </button>
              ))}
              {residence === 'commute' && (
                <label className="flex items-center gap-2 text-sm">
                  편도 통학 시간
                  <input
                    type="number"
                    min="0"
                    max="180"
                    className="w-20 rounded-lg border border-line bg-surface-alt p-1"
                    value={commuteMinutes}
                    onChange={(event) =>
                      setCommuteMinutes(
                        event.target.value === ''
                          ? ''
                          : Math.min(180, Math.max(0, Number(event.target.value))),
                      )
                    }
                  />
                  분 (선택)
                </label>
              )}
            </div>
            <p className="mt-2 text-xs text-muted">선택한 값은 프로필에도 저장돼요.</p>
          </fieldset>
        )}
        <label>
          자연어 조건
          <input
            className="mt-1 w-full rounded-lg border border-line bg-surface-alt p-2"
            value={request}
            maxLength={REQUEST_MAX}
            aria-describedby="request-count"
            onChange={(event) => setRequest(event.target.value.slice(0, REQUEST_MAX))}
          />
          <span
            id="request-count"
            className={`mt-1 block text-right text-xs ${request.length >= REQUEST_MAX ? 'text-danger' : 'text-muted'}`}
          >
            {request.length}/{REQUEST_MAX}자
          </span>
        </label>
        <div className="mt-4 grid gap-4 sm:grid-cols-2">
          <label>
            최소 학점
            <input
              type="number"
              min="0"
              max="24"
              className="mt-1 w-full rounded-lg border border-line bg-surface-alt p-2"
              value={minCredits}
              onChange={(event) => setMinCredits(Number(event.target.value))}
            />
          </label>
          <label>
            최대 학점
            <input
              type="number"
              min="0"
              max="24"
              className="mt-1 w-full rounded-lg border border-line bg-surface-alt p-2"
              value={maxCredits}
              onChange={(event) => setMaxCredits(Number(event.target.value))}
            />
          </label>
        </div>
        <div className="mt-4 flex flex-wrap gap-2">
          {DAYS.map((day) => (
            <button
              type="button"
              key={day}
              className={`rounded-full border px-3 py-1 ${freeDays.includes(day) ? 'border-accent bg-brand-soft text-accent' : 'border-line'}`}
              onClick={() => {
                setTouched(true);
                setFreeDays((current) => toggleDay(current, day));
              }}
            >
              {DAY_LABEL[day]}요일 공강
            </button>
          ))}
          <label className="flex items-center gap-2 px-2">
            <input
              type="checkbox"
              checked={keepLunch}
              onChange={(event) => setKeepLunch(event.target.checked)}
            />{' '}
            점심시간 확보
          </label>
        </div>
        <fieldset className="mt-4">
          <legend className="text-sm font-semibold">피할 시간 (눌러서 선택)</legend>
          <div
            role="grid"
            aria-label="피할 시간"
            className="mt-2 grid max-w-md grid-cols-[3.5rem_repeat(5,minmax(0,1fr))] gap-1 text-xs"
          >
            <span />
            {DAYS.map((day) => (
              <span key={day} className="text-center font-semibold">
                {DAY_LABEL[day]}
              </span>
            ))}
            {PICKER_PERIODS.map((period) => (
              <div key={period} role="row" className="contents">
                <span className="self-center text-muted">{period}교시</span>
                {DAYS.map((day) => {
                  const key = cellKey(day, period);
                  const on = avoidCells.includes(key);
                  return (
                    <button
                      type="button"
                      role="gridcell"
                      key={key}
                      aria-pressed={on}
                      aria-label={`${DAY_LABEL[day]}요일 ${period}교시 ${on ? '피함' : '가능'}`}
                      title={periodClock(period, period)}
                      className={`h-8 rounded border ${on ? 'border-danger bg-danger/20' : 'border-line bg-surface-alt'}`}
                      onClick={() => setAvoidCells((cells) => toggleCell(cells, key))}
                    />
                  );
                })}
              </div>
            ))}
          </div>
          {avoidCells.length > 0 && (
            <button
              type="button"
              className="mt-2 text-xs text-muted underline"
              onClick={() => setAvoidCells([])}
            >
              선택 지우기
            </button>
          )}
        </fieldset>
        {residenceMissing && (
          <p className="mt-4 text-sm text-danger">통학 또는 기숙사를 선택해 주세요.</p>
        )}
        <button
          disabled={loading || residenceMissing}
          className="mt-4 rounded-lg bg-accent px-4 py-2 text-white disabled:opacity-50"
        >
          {loading ? '시간표를 만드는 중…' : '시간표 만들기'}
        </button>
      </form>
      {loading && <Loading label="조건을 검증하고 시간표를 만드는 중이에요" />}
      {error && <ErrorView error={error} onRetry={() => void generate()} />}
      {response?.status === 'infeasible' && response.failure && (
        <div className="rounded-2xl border border-danger/30 bg-surface p-4">
          <h2 className="font-semibold text-danger">조건에 맞는 시간표가 없어요</h2>
          {response.failure.conflicts.map((conflict) => (
            <p key={conflict.detail} className="mt-2 text-sm">
              {conflict.detail}
            </p>
          ))}
          {response.failure.suggestions.map((suggestion) => (
            <button
              key={suggestion.text}
              className="mt-3 mr-2 rounded-lg border border-line px-3 py-2 text-sm"
              onClick={() => applySuggestion(suggestion.change)}
            >
              {suggestion.text}
            </button>
          ))}
        </div>
      )}
      {response && response.parsedConditions.notes.length > 0 && (
        <div
          role="note"
          data-testid="source-note"
          className="rounded-xl bg-surface-alt p-3 text-sm"
        >
          <span className="mr-2 rounded-full bg-brand-soft px-2 py-0.5 text-xs text-accent">
            {
              { real: '실제 데이터', synthetic: '시연용(Synthetic)', unknown: '안내' }[
                dataSourceOf(response.parsedConditions.notes)
              ]
            }
          </span>
          {splitGraduationTodos(response.parsedConditions.notes).rest.map((note) => (
            <p key={note} className="mt-1">
              {note}
            </p>
          ))}
        </div>
      )}
      {response && <GraduationTodos notes={response.parsedConditions.notes} />}
      {shown && shown.length > 0 && (
        <div className="space-y-3">
          {linked && !response && (
            <p className="rounded-lg bg-surface-alt p-2 text-sm">
              Ask Campus 대화에서 만든 후보예요. 같은 후보를 펼쳐서 비교할 수 있어요.
            </p>
          )}
          {BETA && compareRows(shown).length > 1 && (
            <table className="w-full text-left text-sm" aria-label="후보 비교">
              <thead className="text-xs text-muted">
                <tr>
                  <th className="py-1">후보</th>
                  <th>학점</th>
                  <th>수업일</th>
                  <th>공강</th>
                  <th>후기 연결</th>
                  <th>다른 점</th>
                </tr>
              </thead>
              <tbody>
                {compareRows(shown).map((row) => (
                  <tr key={row.timetableId} className="border-t border-line">
                    <td className="py-1">
                      <button
                        type="button"
                        className={`min-h-11 rounded-lg px-2 ${active === row.index ? 'bg-accent text-white' : 'border border-line'}`}
                        onClick={() => setActive(row.index)}
                      >
                        {row.index + 1}안
                      </button>
                    </td>
                    <td>{row.credits}</td>
                    <td>{row.days}</td>
                    <td>{row.freeDays}</td>
                    <td>{row.reviewed}</td>
                    <td className="text-xs">{row.diff}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          )}
          {BETA && shown.length > 1 && (
            <button
              type="button"
              aria-pressed={onlyChanged}
              className={`min-h-11 rounded-lg border px-3 text-sm ${onlyChanged ? 'border-accent bg-brand-soft text-accent' : 'border-line'}`}
              onClick={() => setOnlyChanged((v) => !v)}
            >
              바뀐 과목만 보기
            </button>
          )}
          {swapNote && (
            <p role="status" className="rounded-lg bg-brand-soft p-2 text-sm">
              {swapNote}
            </p>
          )}
          <div className={`flex gap-2 ${BETA ? 'hidden' : ''}`}>
            {shown.map((plan, index) => (
              <button
                key={plan.timetableId}
                className={`rounded-lg px-3 py-2 ${active === index ? 'bg-accent text-white' : 'border border-line'}`}
                onClick={() => setActive(index)}
              >
                안 {index + 1}
              </button>
            ))}
          </div>
          <Plan
            key={shown[active].timetableId}
            plan={shown[active]}
            onSaved={saved.reload}
            onRegenerate={() => void generate()}
            onSwapped={replaceShown}
            openCourseId={openCourse}
            onlyIds={BETA && onlyChanged ? changedCourseIds(shown) : null}
            notes={
              BETA && profile.data?.residence === 'commute' && commuteAware
                ? commuteLines(shown, active, profile.data.commuteMinutes ?? null)
                : undefined
            }
          />
        </div>
      )}
      <SavedList state={saved} />
    </section>
  );
}

export default function Page() {
  return import.meta.env.VITE_CP_BETA === '1' ? (
    <BetaPage planner={<LegacyPage />} />
  ) : (
    <LegacyPage />
  );
}
