// OWNER: P4 · F4 activity recommendations, details and participation history
import { Bookmark, ChevronRight, MapPin } from 'lucide-react';
import { useEffect, useRef, useState } from 'react';
import { Link, useSearchParams } from 'react-router-dom';
import { ApiClientError, get, post, put } from '../../lib/api';
import type { components } from '../../lib/api-types.gen';
import { useApi, type ApiState } from '../../lib/useApi';
import { Empty, ErrorView, Loading } from '../../ui/StateViews';
import {
  activityApplyLink,
  channelParts,
  councilDetails,
  meetingFields,
  openNow,
  recruitmentLabel,
} from './presentation';

type S = components['schemas'];
type Division = S['ClubDivisionsRequest']['divisions'][number];
type Card = S['ActivityCard'];
type Detail = S['ActivityDetail'];
type Feedback = S['FeedbackRequest']['type'];

const TABS = [
  ['all', '전체'],
  ['club', '동아리'],
  ['extracurricular', '비교과'],
  ['student_council', '학생회'],
  ['external', '대외활동'],
] as const;
type Category = (typeof TABS)[number][0];

const DIVISIONS: Record<Division, string> = {
  performing_arts: '연행예술',
  instrumental: '기악예술',
  culture_creation: '문화창작',
  hobby: '취미교양',
  sports: '스포츠',
  religion: '종교',
  academic_social: '학술사회',
  volunteer: '봉사',
  science_tech: '과학기술',
};
const divisionOptions = Object.entries(DIVISIONS) as [Division, string][];
const CAMPUSES: Record<Card['campus'], string> = {
  humanities: '인문사회과학캠퍼스',
  natural: '자연과학캠퍼스',
  both: '양 캠퍼스',
};
const feedbackLabels: Record<Feedback, string> = {
  save: '저장',
  participate: '참여했어요',
  not_interested: '관심 없음',
};
const feedbackStatus: Record<Feedback, string> = {
  save: '저장했어요.',
  participate: '참여를 기록했어요.',
  not_interested: '관심 없음으로 반영했어요.',
};
const primary =
  'min-h-11 rounded-lg bg-brand px-4 py-2 text-sm font-semibold text-surface disabled:opacity-50';
const secondary =
  'inline-flex min-h-11 items-center justify-center rounded-lg border border-line bg-surface px-3 py-2 text-sm font-medium text-brand disabled:opacity-50';

function requestError(error: unknown) {
  return error instanceof ApiClientError
    ? error
    : new ApiClientError(0, 'NETWORK_ERROR', '요청을 처리하지 못했어요. 다시 시도해 주세요.');
}

function DivisionPicker({
  initial,
  onDone,
  onCancel,
}: {
  initial: Division[];
  onDone: () => void;
  onCancel?: () => void;
}) {
  const [picked, setPicked] = useState(initial);
  const [error, setError] = useState<ApiClientError | null>(null);
  const [saving, setSaving] = useState(false);

  const save = async () => {
    setSaving(true);
    setError(null);
    try {
      await put<S['ClubDivisionsResponse']>('/activities/club-divisions', { divisions: picked });
      onDone();
    } catch (err) {
      setError(requestError(err));
    } finally {
      setSaving(false);
    }
  };

  return (
    <section className="rounded-2xl border border-line bg-surface p-4 sm:p-6">
      <h2 className="font-semibold text-brand">
        {onCancel ? '관심 분과 변경' : '관심 있는 동아리 분과를 골라 주세요'}
      </h2>
      <p className="mt-1 text-sm text-muted">관심 분과를 하나 이상 선택해 주세요.</p>
      <fieldset disabled={saving} className="mt-4 flex flex-wrap gap-2">
        <legend className="sr-only">관심 분과</legend>
        {divisionOptions.map(([code, label]) => (
          <button
            key={code}
            type="button"
            aria-pressed={picked.includes(code)}
            onClick={() =>
              setPicked((current) =>
                current.includes(code)
                  ? current.filter((value) => value !== code)
                  : [...current, code],
              )
            }
            className={`min-h-11 rounded-full px-4 text-sm ${picked.includes(code) ? 'bg-brand text-surface' : 'bg-brand-soft text-brand'}`}
          >
            {label}
          </button>
        ))}
      </fieldset>
      {error && (
        <div className="mt-4">
          <ErrorView error={error} />
        </div>
      )}
      <div className="mt-4 flex flex-wrap gap-2">
        {onCancel && (
          <button className={secondary} disabled={saving} onClick={onCancel}>
            취소
          </button>
        )}
        <button
          className={primary}
          disabled={saving || picked.length === 0}
          onClick={() => void save()}
        >
          {saving ? '저장 중…' : error ? '다시 저장' : '저장하고 추천 보기'}
        </button>
      </div>
    </section>
  );
}

function EditDivisions({
  profile,
  onDone,
  onCancel,
}: {
  profile: ApiState<S['Profile']>;
  onDone: () => void;
  onCancel: () => void;
}) {
  if (profile.loading) return <Loading label="관심 분과를 불러오는 중이에요" />;
  if (profile.error)
    return (
      <div className="space-y-2">
        <ErrorView error={profile.error} onRetry={profile.reload} />
        <button className={secondary} onClick={onCancel}>
          취소
        </button>
      </div>
    );
  return profile.data ? (
    <DivisionPicker initial={profile.data.clubDivisions} onDone={onDone} onCancel={onCancel} />
  ) : null;
}

function ActivityMeta({ activity }: { activity: Pick<Card, 'division' | 'campus'> }) {
  return (
    <p className="flex flex-wrap gap-x-2 gap-y-1 text-sm text-muted">
      {activity.division && <span>{DIVISIONS[activity.division]}</span>}
      <span>{CAMPUSES[activity.campus]}</span>
    </p>
  );
}

function FeedbackActions({
  saved,
  latest,
  pending,
  onFeedback,
}: {
  saved: boolean;
  latest?: Feedback | null;
  pending: boolean;
  onFeedback: (type: Feedback) => void;
}) {
  return (
    <div className="flex flex-wrap gap-2">
      {(Object.keys(feedbackLabels) as Feedback[]).map((type) => (
        <button
          key={type}
          type="button"
          className={secondary}
          disabled={pending || (type === 'save' && saved) || latest === type}
          onClick={() => onFeedback(type)}
        >
          {type === 'save' && saved ? '저장됨' : feedbackLabels[type]}
        </button>
      ))}
    </div>
  );
}

function useFeedback(onSuccess: (type: Feedback) => void) {
  const [pending, setPending] = useState(false);
  const [error, setError] = useState<ApiClientError | null>(null);
  const [status, setStatus] = useState('');
  const send = async (id: number, type: Feedback) => {
    setPending(true);
    setError(null);
    setStatus('');
    try {
      await post<S['FeedbackResponse']>(`/activities/${id}/feedback`, { type });
      setStatus(feedbackStatus[type]);
      onSuccess(type);
    } catch (err) {
      setError(requestError(err));
    } finally {
      setPending(false);
    }
  };
  return { pending, error, status, send };
}

function ActivityDetailLink({ to }: { to: string }) {
  return (
    <Link
      to={to}
      className="inline-flex min-h-11 items-center gap-1 text-sm font-semibold text-brand hover:underline"
    >
      상세 보기 <ChevronRight size={15} aria-hidden="true" />
    </Link>
  );
}

const highlightedReason = 'rounded-lg bg-brand-soft px-2.5 py-1.5 text-sm font-medium text-brand';

function ActivityCardView({
  activity,
  detailUrl,
  pending,
  onFeedback,
}: {
  activity: Card;
  detailUrl: string;
  pending: boolean;
  onFeedback: (type: Feedback) => void;
}) {
  return (
    <li>
      <article className="flex h-full min-w-0 flex-col gap-3 rounded-2xl border border-line bg-surface p-4 sm:p-5">
        <div className="min-w-0 space-y-1">
          <h3 className="break-words font-semibold text-brand">
            <Link
              to={detailUrl}
              className="underline-offset-4 hover:underline focus-visible:underline"
            >
              {activity.name}
            </Link>
          </h3>
          <ActivityMeta activity={activity} />
        </div>
        <p
          className={
            activity.category === 'student_council' ? highlightedReason : 'text-sm text-accent'
          }
        >
          {activity.reason}
        </p>
        {activity.category !== 'student_council' && (
          <p className="text-sm text-muted">
            {recruitmentLabel(activity.recruitStart, activity.recruitEnd, activity.needsCheck)}
          </p>
        )}
        <div className="mt-auto">
          {activity.category === 'student_council' && <ActivityDetailLink to={detailUrl} />}
          <FeedbackActions saved={activity.isSaved} pending={pending} onFeedback={onFeedback} />
        </div>
      </article>
    </li>
  );
}

function ClubCardView({
  activity,
  detailUrl,
  pending,
  onFeedback,
}: {
  activity: Card;
  detailUrl: string;
  pending: boolean;
  onFeedback: (type: Feedback) => void;
}) {
  return (
    <li>
      <article className="flex h-full min-w-0 flex-col gap-2 rounded-2xl border border-line bg-surface p-4">
        <div className="flex items-start gap-2">
          <div className="min-w-0 flex-1 space-y-1.5">
            <h3 className="break-words font-semibold text-brand">{activity.name}</h3>
            <div className="flex flex-wrap items-center gap-x-2 gap-y-1 text-xs">
              {activity.division && (
                <span className="rounded-full bg-brand-soft px-2 py-0.5 font-medium text-brand">
                  {DIVISIONS[activity.division]}
                </span>
              )}
              <span className="inline-flex items-center gap-1 text-muted">
                <MapPin size={13} aria-hidden="true" />
                {CAMPUSES[activity.campus]}
              </span>
            </div>
          </div>
          <button
            type="button"
            aria-label={activity.isSaved ? '저장됨' : '저장'}
            aria-pressed={activity.isSaved}
            title={activity.isSaved ? '저장됨' : '저장'}
            disabled={pending || activity.isSaved}
            onClick={() => onFeedback('save')}
            className={`inline-flex size-11 shrink-0 items-center justify-center rounded-lg border ${activity.isSaved ? 'border-brand-soft bg-brand-soft text-brand' : 'border-line text-muted hover:text-brand disabled:opacity-50'}`}
          >
            <Bookmark
              size={18}
              fill={activity.isSaved ? 'currentColor' : 'none'}
              aria-hidden="true"
            />
          </button>
        </div>
        {activity.reason && <p className={highlightedReason}>{activity.reason}</p>}
        <p className="text-xs text-muted">
          {recruitmentLabel(activity.recruitStart, activity.recruitEnd, activity.needsCheck)}
        </p>
        <div className="mt-auto flex flex-wrap items-center justify-between gap-x-2">
          <ActivityDetailLink to={detailUrl} />
          <button
            type="button"
            disabled={pending}
            onClick={() => onFeedback('not_interested')}
            className="min-h-11 text-xs text-muted underline-offset-4 hover:underline disabled:opacity-50"
          >
            관심 없음
          </button>
        </div>
      </article>
    </li>
  );
}

type CampusFilterValue = '' | 'humanities' | 'natural';

function CampusFilter({
  campus,
  setCampus,
}: {
  campus: CampusFilterValue;
  setCampus: (value: CampusFilterValue) => void;
}) {
  return (
    <>
      <label className="text-sm font-medium text-muted" htmlFor="activity-campus">
        캠퍼스
      </label>
      <select
        id="activity-campus"
        value={campus}
        onChange={(event) => setCampus(event.target.value as typeof campus)}
        className="min-h-11 rounded-lg border border-line bg-surface px-3 text-sm"
      >
        <option value="">전체</option>
        <option value="humanities">인문사회과학캠퍼스</option>
        <option value="natural">자연과학캠퍼스</option>
      </select>
    </>
  );
}

function Recommendations({
  category,
  division,
  setDivision,
  detailUrl,
}: {
  category: Category;
  division: string;
  setDivision: (division: string) => void;
  detailUrl: (id: number) => string;
}) {
  const query = new URLSearchParams({ category });
  if (division) query.set('division', division);
  const recommendations = useApi<S['ActivityRecommendations']>(
    `/activities/recommendations?${query}`,
  );
  const [editing, setEditing] = useState(false);
  const [divisionSaved, setDivisionSaved] = useState(false);
  const [campus, setCampus] = useState<CampusFilterValue>('');
  const [onlyOpen, setOnlyOpen] = useState(false);
  const feedback = useFeedback(() => recommendations.reload());
  const { data, error, loading, reload } = recommendations;
  const club = category === 'club';
  const council = category === 'student_council';
  const RecommendationCard = club ? ClubCardView : ActivityCardView;
  const needsSetup = club && !divisionSaved && data?.needsClubDivisions;
  const profile = useApi<S['Profile']>(club && data && !needsSetup ? '/profile' : null);
  const onDivisionsSaved = () => {
    setEditing(false);
    setDivisionSaved(true);
    profile.reload();
    reload();
  };

  if (error) return <ErrorView error={error} onRetry={reload} />;
  if (loading || !data)
    return (
      <Loading label={club ? '동아리 추천을 불러오는 중이에요' : '추천을 불러오는 중이에요'} />
    );
  if (needsSetup) return <DivisionPicker initial={[]} onDone={onDivisionsSaved} />;
  // KST calendar date; the server's own recruit dates are compared as plain YYYY-MM-DD strings
  const today = new Date(Date.now() + 9 * 3600_000).toISOString().slice(0, 10);
  const filterOpen = club && onlyOpen;
  const shown = data.activities.filter(
    (a) =>
      (!campus || a.campus === campus || a.campus === 'both') && (!filterOpen || openNow(a, today)),
  );

  return (
    <div className="space-y-4">
      {club && (
        <section className="space-y-3 rounded-2xl border border-line bg-surface p-4">
          <div className="flex flex-wrap items-start justify-between gap-2">
            <div>
              <h2 className="text-lg font-semibold text-brand">추천 동아리</h2>
              <p className="mt-1 text-sm text-muted">
                프로필과 관심 분과를 바탕으로 동아리를 추천해요.
              </p>
            </div>
            {!editing && (
              <button className={secondary} onClick={() => setEditing(true)}>
                관심 분과 변경
              </button>
            )}
          </div>
          {!editing && profile.error && (
            <ErrorView error={profile.error} onRetry={profile.reload} />
          )}
          {!editing && !profile.error && profile.loading && (
            <p role="status" className="text-sm text-muted">
              관심 분과를 불러오는 중이에요.
            </p>
          )}
          {!profile.error && !profile.loading && !!profile.data?.clubDivisions.length && (
            <ul aria-label="현재 관심 분과" className="flex flex-wrap gap-1.5">
              {profile.data.clubDivisions.map((code) => (
                <li
                  key={code}
                  className="rounded-full bg-brand-soft px-2.5 py-1 text-xs font-medium text-brand"
                >
                  {DIVISIONS[code]}
                </li>
              ))}
            </ul>
          )}
          <div className="flex flex-wrap items-center gap-2">
            <label className="text-sm font-medium text-muted" htmlFor="activity-division">
              추천 분과 필터
            </label>
            <select
              id="activity-division"
              value={division}
              disabled={editing}
              onChange={(event) => setDivision(event.target.value)}
              className="min-h-11 rounded-lg border border-line bg-surface px-3 text-sm"
            >
              <option value="">모든 분과</option>
              {divisionOptions.map(([code, name]) => (
                <option key={code} value={code}>
                  {name}
                </option>
              ))}
            </select>
            <CampusFilter campus={campus} setCampus={setCampus} />
            <label className="inline-flex min-h-11 items-center gap-2 text-sm text-muted">
              <input
                type="checkbox"
                checked={onlyOpen}
                onChange={(event) => setOnlyOpen(event.target.checked)}
              />
              모집 기간이 확인된 곳만
            </label>
          </div>
          <p className="text-xs text-muted">
            책자(2026 동아리 홍보책자)에 실린 단체예요. 책자에는 모집 일정이 없어서 모집 여부는 따로
            확인해야 해요.
          </p>
        </section>
      )}
      {council && (
        <section className="flex flex-wrap items-center gap-2 rounded-2xl border border-line bg-surface p-4">
          <h2 className="mr-auto font-semibold text-brand">추천 학생회 부서</h2>
          <CampusFilter campus={campus} setCampus={setCampus} />
        </section>
      )}
      {editing && (
        <EditDivisions
          profile={profile}
          onDone={onDivisionsSaved}
          onCancel={() => setEditing(false)}
        />
      )}
      {divisionSaved && (
        <p role="status" className="text-sm text-brand">
          관심 분과를 저장했어요.
        </p>
      )}
      {feedback.status && (
        <p role="status" className="text-sm text-brand">
          {feedback.status}
        </p>
      )}
      {feedback.error && <ErrorView error={feedback.error} />}
      {shown.length === 0 ? (
        <Empty>
          {filterOpen
            ? '모집 기간이 확인된 동아리가 아직 없어요. 책자에는 모집 일정이 없어요.'
            : club
              ? '이 조건에 맞는 추천 동아리가 없어요.'
              : '지금 추천할 활동이 없어요.'}
        </Empty>
      ) : (
        <ul className={`grid sm:grid-cols-2 ${club ? 'gap-2.5' : 'gap-3'}`}>
          {shown.map((activity) => (
            <RecommendationCard
              key={activity.activityId}
              activity={activity}
              detailUrl={detailUrl(activity.activityId)}
              pending={feedback.pending}
              onFeedback={(type) => void feedback.send(activity.activityId, type)}
            />
          ))}
        </ul>
      )}
    </div>
  );
}

function ActivityDetail({ id, back }: { id: number; back: string }) {
  const [detail, setDetail] = useState<Detail | null>(null);
  const [error, setError] = useState<ApiClientError | null>(null);
  const [attempt, setAttempt] = useState(0);
  // Detail GET records an open. StrictMode can re-run the effect for the same visit.
  const request = useRef<{ attempt: number; result: Promise<Detail> } | null>(null);
  const [saved, setSaved] = useState(false);

  useEffect(() => {
    let active = true;
    if (request.current?.attempt !== attempt) {
      request.current = { attempt, result: get<Detail>(`/activities/${id}`) };
    }
    request.current.result.then(
      (data) => {
        if (active) {
          setDetail(data);
          setSaved(data.myFeedback === 'save');
        }
      },
      (err: unknown) => {
        if (active) setError(requestError(err));
      },
    );
    return () => {
      active = false;
    };
  }, [id, attempt]);

  const feedback = useFeedback((type) => {
    if (type === 'save') setSaved(true);
    setDetail((current) => current && { ...current, myFeedback: type });
  });
  const retry = () => {
    setError(null);
    setAttempt((current) => current + 1);
  };

  const council = detail?.category === 'student_council';
  const councilInfo =
    council && detail ? councilDetails(detail.description, detail.meetingInfo) : null;
  const meeting = meetingFields(council ? null : (detail?.meetingInfo ?? null));
  const applyUrl = council ? null : activityApplyLink(detail?.applyUrl ?? null);

  return (
    <div className="space-y-4">
      <Link to={back} className={secondary}>
        이전 목록
      </Link>
      {error && <ErrorView error={error} onRetry={retry} />}
      {!detail && !error && <Loading label="활동 정보를 불러오는 중이에요" />}
      {detail && (
        <article className="space-y-5 rounded-2xl border border-line bg-surface p-5 sm:p-7">
          <header className="space-y-1">
            <h2 className="break-words text-xl font-semibold text-brand">{detail.name}</h2>
            <ActivityMeta activity={detail} />
          </header>
          {councilInfo ? (
            <>
              {councilInfo.council && (
                <p className="text-sm font-medium text-brand">{councilInfo.council}</p>
              )}
              {councilInfo.intro && (
                <p className="whitespace-pre-wrap break-words text-sm text-ink">
                  {councilInfo.intro}
                </p>
              )}
              {councilInfo.duties.length > 0 && (
                <section className="space-y-2 border-t border-line pt-4 text-sm">
                  <h3 className="font-medium text-brand">주요 담당 업무</h3>
                  <ul className="list-disc space-y-1 pl-5 text-muted">
                    {councilInfo.duties.map((duty) => (
                      <li key={duty}>{duty}</li>
                    ))}
                  </ul>
                </section>
              )}
              {councilInfo.related.length > 0 && (
                <section className="space-y-2 border-t border-line pt-4 text-sm">
                  <h3 className="font-medium text-brand">관련 링크</h3>
                  <ul className="space-y-2">
                    {councilInfo.related.map((link) => (
                      <li key={link.text}>
                        <a
                          href={link.href}
                          target="_blank"
                          rel="noreferrer"
                          className="text-brand underline"
                        >
                          {link.text}
                        </a>
                        {link.note && <span className="ml-2 text-xs text-muted">{link.note}</span>}
                      </li>
                    ))}
                  </ul>
                </section>
              )}
            </>
          ) : (
            <>
              <p className="whitespace-pre-wrap break-words text-sm text-ink">
                {detail.description}
              </p>
              <dl className="grid gap-3 border-y border-line py-4 text-sm sm:grid-cols-2">
                {meeting.items.map(([label, value], index) => (
                  <div key={`${label}-${index}`} className="min-w-0">
                    <dt className="font-medium text-brand">{label}</dt>
                    <dd className="mt-1 whitespace-pre-wrap break-words text-muted">
                      {label === '공식 채널'
                        ? channelParts(value).map((part, i) => (
                            <span key={part.text}>
                              {i > 0 && ', '}
                              {part.href ? (
                                <a
                                  href={part.href}
                                  target="_blank"
                                  rel="noreferrer"
                                  className="text-brand underline"
                                >
                                  {part.text}
                                </a>
                              ) : (
                                part.text
                              )}
                            </span>
                          ))
                        : value}
                    </dd>
                  </div>
                ))}
                <div>
                  <dt className="font-medium text-brand">모집 정보</dt>
                  <dd className="mt-1 text-muted">
                    {recruitmentLabel(
                      detail.recruitStart,
                      detail.recruitEnd,
                      meeting.recruitmentNeedsCheck,
                    )}
                  </dd>
                </div>
              </dl>
            </>
          )}
          {applyUrl && (
            <a href={applyUrl} target="_blank" rel="noreferrer" className={secondary}>
              지원하기
            </a>
          )}
          <FeedbackActions
            saved={saved}
            latest={detail.myFeedback}
            pending={feedback.pending}
            onFeedback={(type) => void feedback.send(id, type)}
          />
          {feedback.status && (
            <p role="status" className="text-sm text-brand">
              {feedback.status}
            </p>
          )}
          {feedback.error && <ErrorView error={feedback.error} />}
          {councilInfo?.source && (
            <footer className="border-t border-line pt-3 text-sm">
              <a
                href={councilInfo.source.href}
                target="_blank"
                rel="noreferrer"
                className="text-brand underline"
              >
                {councilInfo.source.text}
              </a>
            </footer>
          )}
        </article>
      )}
    </div>
  );
}

function History({ detailUrl }: { detailUrl: (id: number) => string }) {
  const { data, error, loading, reload } = useApi<S['ActivityHistory']>('/activities/history');
  if (loading) return <Loading label="내 기록을 불러오는 중이에요" />;
  if (error) return <ErrorView error={error} onRetry={reload} />;
  if (!data || data.saved.length + data.participated.length === 0)
    return <Empty>아직 기록이 없어요.</Empty>;

  return (
    <div className="grid gap-4 sm:grid-cols-2">
      <section className="min-w-0 rounded-2xl border border-line bg-surface p-5">
        <h2 className="font-semibold text-brand">저장한 활동</h2>
        {data.saved.length ? (
          <ul className="mt-2 divide-y divide-line text-sm">
            {data.saved.map((item) => (
              <li key={item.activityId} className="break-words py-2">
                <Link to={detailUrl(item.activityId)} className="font-medium text-brand underline">
                  {item.name}
                </Link>
                <p className="text-muted">{recruitmentLabel(null, item.recruitEnd)}</p>
              </li>
            ))}
          </ul>
        ) : (
          <p className="mt-2 text-sm text-muted">저장한 활동이 없어요.</p>
        )}
      </section>
      <section className="min-w-0 rounded-2xl border border-line bg-surface p-5">
        <h2 className="font-semibold text-brand">참여한 활동</h2>
        {data.participated.length ? (
          <ul className="mt-2 divide-y divide-line text-sm">
            {data.participated.map((item) => (
              <li key={item.activityId} className="break-words py-2">
                <Link to={detailUrl(item.activityId)} className="font-medium text-brand underline">
                  {item.name}
                </Link>
                <p className="text-muted">{item.at}</p>
              </li>
            ))}
          </ul>
        ) : (
          <p className="mt-2 text-sm text-muted">참여한 활동이 없어요.</p>
        )}
      </section>
    </div>
  );
}

export default function Page() {
  const [params, setParams] = useSearchParams();
  const category = TABS.find(([value]) => value === params.get('category'))?.[0] ?? 'all';
  const rawDivision = params.get('division');
  const division =
    category === 'club' && divisionOptions.some(([code]) => code === rawDivision)
      ? (rawDivision ?? '')
      : '';
  const history = params.get('history') === '1';
  const detail = Number(params.get('activity'));
  const activeId = detail > 0 && Number.isSafeInteger(detail) ? detail : null;
  const list = new URLSearchParams({ category });
  if (division) list.set('division', division);
  const historyList = new URLSearchParams(list);
  historyList.set('history', '1');
  const detailUrl = (id: number) => {
    const next = new URLSearchParams(history ? historyList : list);
    next.set('activity', String(id));
    return `?${next}`;
  };

  return (
    <section className="mx-auto max-w-5xl space-y-4 py-5 sm:py-8">
      <header className="flex flex-wrap items-center justify-between gap-2">
        <h1 className="text-2xl font-semibold text-brand">활동 탐색</h1>
        <Link to={`?${history ? list : historyList}`} className={secondary}>
          {history ? '추천 보기' : '내 기록'}
        </Link>
      </header>
      {activeId ? (
        <ActivityDetail key={activeId} id={activeId} back={`?${history ? historyList : list}`} />
      ) : history ? (
        <History detailUrl={detailUrl} />
      ) : (
        <>
          <nav aria-label="활동 분류" className="flex flex-wrap gap-2">
            {TABS.map(([value, label]) => (
              <Link
                key={value}
                to={`?category=${value}`}
                aria-current={category === value ? 'page' : undefined}
                className={`inline-flex min-h-11 items-center rounded-full px-4 text-sm font-medium ${category === value ? 'bg-brand text-surface' : 'bg-brand-soft text-brand'}`}
              >
                {label}
              </Link>
            ))}
          </nav>
          <Recommendations
            key={list.toString()}
            category={category}
            division={division}
            detailUrl={detailUrl}
            setDivision={(value) => setParams(value ? { category, division: value } : { category })}
          />
        </>
      )}
    </section>
  );
}
