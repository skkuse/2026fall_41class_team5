import { useState } from 'react';
import { ApiClientError, get, post, put, upload } from '../../lib/api';
import type { components } from '../../lib/api-types.gen';
import { useApi } from '../../lib/useApi';
import { ErrorView } from '../../ui/StateViews';
import {
  GLS_STEPS,
  canSave,
  confirmAll,
  confirmRow,
  extractNotices,
  removeRow,
  toSaveRows,
  totalCredits,
  type ExtractResponse,
  type ExtractRow,
  type Source,
} from './transcript';

type S = components['schemas'];

/** Shared transcript uploader (FR-COM-08/09, SDD TranscriptUploader + GlsGuide).
 * Lives in the timetable feature; onboarding/profile can import it as is. */
export function TranscriptPanel({
  onSaved,
  required = false,
}: {
  onSaved?: () => void;
  required?: boolean;
}) {
  const saved = useApi<S['CompletedCourseList']>('/completed-courses');
  const [open, setOpen] = useState(required);
  const [tab, setTab] = useState<Source>('pdf');
  const [text, setText] = useState('');
  const [query, setQuery] = useState('');
  const [found, setFound] = useState<S['CourseSearchItem'][]>([]);
  const [rows, setRows] = useState<ExtractRow[] | null>(null);
  const [notices, setNotices] = useState<string[]>([]);
  const [source, setSource] = useState<Source>('pdf');
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<ApiClientError | null>(null);
  const [done, setDone] = useState<string | null>(null);

  const run = async (fn: () => Promise<void>) => {
    setBusy(true);
    setError(null);
    setDone(null);
    try {
      await fn();
    } catch (caught) {
      setError(caught as ApiClientError);
    } finally {
      setBusy(false);
    }
  };
  const show = (res: ExtractResponse, from: Source) => {
    setRows(res.rows);
    setNotices(extractNotices(res));
    setSource(from);
  };
  const savedCount = saved.data?.courses.length ?? 0;

  return (
    <section
      aria-label="이수 내역"
      className={`rounded-2xl border bg-surface p-4 ${required ? 'border-accent' : 'border-line'}`}
    >
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div>
          <h2 className="font-semibold">이수 내역</h2>
          <p className="text-sm text-muted">
            {required
              ? '정확한 추천을 위해 이수 내역을 등록해 주세요.'
              : savedCount > 0
                ? `등록된 과목 ${savedCount}개 · ${totalCredits(saved.data?.courses ?? [])}학점`
                : '들은 과목을 등록하면 졸업요건과 이미 들은 과목을 반영해요.'}
          </p>
        </div>
        {!required && (
          <button
            type="button"
            className="rounded-lg border border-line px-3 py-1 text-sm"
            aria-expanded={open}
            onClick={() => setOpen((v) => !v)}
          >
            {open ? '닫기' : savedCount > 0 ? '이수 내역 수정' : '이수 내역 등록'}
          </button>
        )}
      </div>
      {open && (
        <div className="mt-3 space-y-3">
          <div role="tablist" className="flex gap-2">
            {(
              [
                ['pdf', 'GLS PDF'],
                ['text', '텍스트 붙여넣기'],
                ['search', '과목 검색'],
              ] as const
            ).map(([key, label]) => (
              <button
                key={key}
                type="button"
                role="tab"
                aria-selected={tab === key}
                className={`rounded-full border px-3 py-1 text-sm ${tab === key ? 'border-accent bg-brand-soft text-accent' : 'border-line'}`}
                onClick={() => setTab(key)}
              >
                {label}
              </button>
            ))}
          </div>
          {tab === 'pdf' && (
            <div className="space-y-2 text-sm">
              <ol className="list-decimal pl-5 text-muted">
                {GLS_STEPS.map((step) => (
                  <li key={step}>{step}</li>
                ))}
              </ol>
              <input
                type="file"
                accept="application/pdf"
                aria-label="GLS 수강/취득 과목 PDF"
                disabled={busy}
                onChange={(event) => {
                  const file = event.target.files?.[0];
                  event.target.value = '';
                  if (file)
                    void run(async () =>
                      show(
                        await upload<ExtractResponse>('/completed-courses/extract/pdf', file),
                        'pdf',
                      ),
                    );
                }}
              />
              <p className="text-xs text-muted">
                PDF는 읽은 뒤 바로 버려요. 성명·학번·성적은 저장하지 않아요.
              </p>
            </div>
          )}
          {tab === 'text' && (
            <div className="space-y-2">
              <textarea
                aria-label="이수 내역 텍스트"
                className="h-28 w-full rounded-lg border border-line bg-surface-alt p-2 text-sm"
                placeholder="GLS 화면의 과목 목록을 복사해 붙여넣어 주세요."
                maxLength={20000}
                value={text}
                onChange={(event) => setText(event.target.value)}
              />
              <button
                type="button"
                disabled={busy || !text.trim()}
                className="rounded-lg border border-line px-3 py-1 text-sm disabled:opacity-50"
                onClick={() =>
                  void run(async () =>
                    show(
                      await post<ExtractResponse>('/completed-courses/extract/text', { text }),
                      'text',
                    ),
                  )
                }
              >
                과목 읽기
              </button>
            </div>
          )}
          {tab === 'search' && (
            <div className="space-y-2">
              <form
                className="flex gap-2"
                onSubmit={(event) => {
                  event.preventDefault();
                  void run(async () =>
                    setFound(
                      (
                        await get<S['CourseSearchResponse']>(
                          `/courses/search?q=${encodeURIComponent(query)}`,
                        )
                      ).courses,
                    ),
                  );
                }}
              >
                <input
                  aria-label="과목 검색어"
                  className="flex-1 rounded-lg border border-line bg-surface-alt p-2 text-sm"
                  placeholder="과목명 또는 학수번호"
                  value={query}
                  onChange={(event) => setQuery(event.target.value)}
                />
                <button className="rounded-lg border border-line px-3 py-1 text-sm">검색</button>
              </form>
              <ul className="space-y-1 text-sm">
                {found.map((c) => (
                  <li key={c.courseCode} className="flex items-center justify-between gap-2">
                    <span>
                      {c.courseCode} {c.courseName} · {c.credits}학점
                    </span>
                    <button
                      type="button"
                      className="rounded border border-line px-2 text-xs"
                      onClick={() => {
                        setSource('search');
                        setRows((current) => [
                          ...(current ?? []),
                          {
                            courseCode: c.courseCode,
                            courseName: c.courseName,
                            credits: c.credits,
                            category: c.category,
                            area: c.area,
                            semester: 'unknown',
                            needsCheck: false,
                          },
                        ]);
                      }}
                    >
                      추가
                    </button>
                  </li>
                ))}
              </ul>
            </div>
          )}
          {busy && <p className="text-sm text-muted">읽는 중이에요…</p>}
          {error && <ErrorView error={error} />}
          {notices.map((n) => (
            <p key={n} role="status" className="rounded-lg bg-surface-alt p-2 text-sm">
              {n}
            </p>
          ))}
          {rows && rows.length > 0 && (
            <div className="overflow-x-auto">
              <table className="w-full min-w-[36rem] text-left text-sm">
                <thead className="text-xs text-muted">
                  <tr>
                    <th>과목명</th>
                    <th>학수번호</th>
                    <th>학점</th>
                    <th>이수구분</th>
                    <th>영역</th>
                    <th>이수학기</th>
                    <th />
                  </tr>
                </thead>
                <tbody>
                  {rows.map((r, i) => (
                    <tr key={`${r.courseCode}-${r.semester}-${i}`} className="border-t border-line">
                      <td>
                        {r.courseName}
                        {r.needsCheck && (
                          <span className="ml-1 rounded bg-warn/15 px-1 text-xs">확인 필요</span>
                        )}
                      </td>
                      <td>{r.courseCode}</td>
                      <td>{r.credits}</td>
                      <td>{r.category}</td>
                      <td>{r.area}</td>
                      <td>{r.semester}</td>
                      <td className="whitespace-nowrap text-xs">
                        {r.needsCheck && (
                          <button
                            type="button"
                            className="mr-1 underline"
                            onClick={() => setRows(confirmRow(rows, i))}
                          >
                            맞아요
                          </button>
                        )}
                        <button
                          type="button"
                          className="text-danger underline"
                          onClick={() => setRows(removeRow(rows, i))}
                        >
                          삭제
                        </button>
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
              <p className="mt-2 flex items-center gap-2 text-xs text-muted">
                {rows.length}과목 · {totalCredits(rows)}학점
                {rows.some((r) => r.needsCheck) && (
                  <button
                    type="button"
                    className="rounded border border-line px-2 py-0.5"
                    onClick={() => setRows(confirmAll(rows))}
                  >
                    '확인 필요' 모두 맞아요
                  </button>
                )}
              </p>
            </div>
          )}
          {rows && (
            <button
              type="button"
              disabled={busy || !canSave(rows)}
              className="rounded-lg bg-accent px-3 py-1 text-sm text-white disabled:opacity-50"
              onClick={() =>
                void run(async () => {
                  await put('/completed-courses', { courses: toSaveRows(rows, source) });
                  setDone('이수 내역이 저장되었어요.');
                  setRows(null);
                  setNotices([]);
                  saved.reload();
                  if (!required) setOpen(false);
                  onSaved?.();
                })
              }
            >
              이수 내역 저장
            </button>
          )}
          {rows && !canSave(rows) && rows.length > 0 && (
            <p className="text-xs text-danger">
              '확인 필요' 과목을 확인하거나 삭제해야 저장할 수 있어요.
            </p>
          )}
        </div>
      )}
      {done && (
        <p role="status" className="mt-2 text-sm text-accent">
          {done}
        </p>
      )}
    </section>
  );
}
