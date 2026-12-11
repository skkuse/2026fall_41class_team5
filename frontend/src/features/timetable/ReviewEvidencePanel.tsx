// Beta: the reviews behind one section of a candidate, its other sections, and "이 과목만 교체".
import { useEffect, useState } from 'react';
import { Link } from 'react-router-dom';
import { ApiClientError, get, post } from '../../lib/api';
import {
  evidenceCaveats,
  mentionText,
  scopeChip,
  scopeText,
  askLink,
  askText,
  topicSummary,
  type ReviewDetail,
  type AlternativesResponse,
  type SwapResponse,
} from './reviewEvidence';

export function ReviewEvidencePanel({
  timetableId,
  courseId,
  onSwapped,
  onAsk,
}: {
  timetableId: number;
  courseId: string;
  onSwapped: (result: SwapResponse) => void;
  /** In chat: put the question into the current conversation instead of navigating. */
  onAsk?: (text: string) => void;
}) {
  const [data, setData] = useState<AlternativesResponse | null>(null);
  const [failed, setFailed] = useState(false);
  const [busy, setBusy] = useState<string | null>(null);
  const [message, setMessage] = useState<string | null>(null);
  const [detail, setDetail] = useState<ReviewDetail | null>(null);
  useEffect(() => {
    let alive = true;
    setData(null);
    setDetail(null);
    setFailed(false);
    get<ReviewDetail>(`/timetables/beta/sections/${encodeURIComponent(courseId)}/review-detail`)
      .then((d) => alive && setDetail(d))
      .catch(() => undefined);
    get<AlternativesResponse>(
      `/timetables/beta/plans/${timetableId}/courses/${encodeURIComponent(courseId)}/alternatives`,
    )
      .then((d) => alive && setData(d))
      .catch(() => alive && setFailed(true));
    return () => {
      alive = false;
    };
  }, [timetableId, courseId]);

  const swap = async (replacementId: string) => {
    setBusy(replacementId);
    setMessage(null);
    try {
      onSwapped(
        await post<SwapResponse>(`/timetables/beta/plans/${timetableId}/swap`, {
          courseId,
          replacementId,
        }),
      );
    } catch (e) {
      setMessage(e instanceof ApiClientError ? e.message : '교체하지 못했어요.');
    } finally {
      setBusy(null);
    }
  };

  if (failed) return <p className="mt-4 text-sm text-muted">후기 근거를 불러오지 못했어요.</p>;
  if (!data) return <p className="mt-4 text-sm text-muted">후기 근거를 불러오는 중이에요…</p>;
  const own = data.current.own;
  return (
    <section className="mt-4 space-y-3 text-sm" aria-label="강의평 근거">
      {detail && (
        <p className="text-base font-semibold">
          {detail.courseName} ({detail.courseCode}-{detail.section})
        </p>
      )}
      <div className="rounded-lg bg-surface-alt p-3">
        <p className="font-medium">강의평 근거</p>
        <p className="mt-1">
          {data.current.professor ?? detail?.professor ?? '교수 미상'} · {scopeText(data.current)}
        </p>
        {own && (
          <ul className="mt-2 grid grid-cols-2 gap-1 text-xs" aria-label="후기에서 언급한 건수">
            {own.mentions.map((m) => (
              <li key={m.key}>{mentionText(m, own.reviewCount)}</li>
            ))}
          </ul>
        )}
        {own &&
          evidenceCaveats(own).map((c) => (
            <p key={c} className="mt-1 text-xs text-warn">
              {c}
            </p>
          ))}
        <p className="mt-2 text-xs text-muted">
          같은 과목·같은 교수 후기에서 과제·팀플·시험·출석 등이 언급된 건수예요. 원문은 보여 주지
          않아요.
        </p>
      </div>
      {detail && (
        <div className="rounded-lg border border-line p-3" aria-label="항목별 후기 근거">
          <p className="font-medium">
            읽을 수 있는 후기 {detail.reviewCount}건
            {detail.semesters ? ` · ${detail.semesters}` : ''}
          </p>
          {detail.scope === 'none' && (
            <p className="mt-1 text-muted">후기 미확보예요. 낮은 평가라는 뜻이 아니에요.</p>
          )}
          {detail.scope === 'other_professor' && (
            <p className="mt-1 text-muted">
              이 교수의 후기는 없고 다른 교수 후기만 있어요. 과목 참고용이라 항목별 근거는 보이지
              않아요.
            </p>
          )}
          <ul className="mt-2 space-y-1">
            {detail.topics.map((t) => (
              <li key={t.key}>
                <details>
                  <summary className="min-h-11 cursor-pointer">{topicSummary(t)}</summary>
                  {t.bySemester.length > 0 ? (
                    <ul className="ml-4 list-disc text-xs">
                      {t.bySemester.map((s) => (
                        <li key={s.semester}>
                          {s.semester}: 후기 {s.reviews}건 중 {s.mentioned}건 언급
                        </li>
                      ))}
                    </ul>
                  ) : (
                    <p className="ml-4 text-xs text-muted">학기별로 보여 줄 언급이 없어요.</p>
                  )}
                </details>
              </li>
            ))}
          </ul>
          {detail.caveats.map((c) => (
            <p key={c} className="mt-1 text-xs text-warn">
              {c}
            </p>
          ))}
          <p className="mt-2 text-xs text-muted">
            {detail.excerptNote} {detail.syllabusNote}
          </p>
          {onAsk ? (
            <button
              type="button"
              className="mt-2 inline-flex min-h-11 items-center text-accent underline"
              onClick={() => onAsk(askText(detail))}
            >
              이 과목에 질문
            </button>
          ) : (
            <Link
              to={askLink(detail)}
              className="mt-2 inline-flex min-h-11 items-center text-accent underline"
            >
              이 과목에 질문
            </Link>
          )}
        </div>
      )}
      <div>
        <p className="font-medium">같은 과목 다른 분반</p>
        {data.alternatives.length === 0 && (
          <p className="mt-1 text-muted">이번 학기 카탈로그에 다른 분반이 없어요.</p>
        )}
        <ul className="mt-1 space-y-2">
          {data.alternatives.map((a) => (
            <li key={a.courseId} className="rounded-lg border border-line p-2">
              <div className="flex flex-wrap items-center justify-between gap-2">
                <span>
                  {a.section}분반 · {a.professor ?? '교수 미상'} · {a.times}
                </span>
                <span className="rounded border px-1 text-xs text-muted">{scopeChip(a)}</span>
              </div>
              <p className="mt-1 text-xs text-muted">{scopeText(a)}</p>
              <button
                type="button"
                disabled={!a.fits || busy !== null}
                className="mt-2 min-h-11 rounded-lg bg-accent px-3 py-1 text-sm text-white disabled:opacity-50"
                onClick={() => void swap(a.courseId)}
              >
                {busy === a.courseId ? '바꾸는 중…' : '이 과목만 교체'}
              </button>
              {!a.fits && a.why && <span className="ml-2 text-xs text-danger">{a.why}</span>}
            </li>
          ))}
        </ul>
        {message && (
          <p role="alert" className="mt-2 text-danger">
            {message}
          </p>
        )}
      </div>
    </section>
  );
}
