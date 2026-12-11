// OWNER: P3  ·  Ask Campus: POST /chat/messages (SSE) via lib/sse.ts
import { List, Pencil, Plus, ThumbsDown, ThumbsUp, Trash2, X } from 'lucide-react';
import { useCallback, useEffect, useReducer, useRef, useState } from 'react';
import { Link, useLocation, useNavigate, useSearchParams } from 'react-router-dom';
import { api, ApiClientError, get, post, put } from '../../lib/api';
import {
  restoredTurn,
  sessionToOpen,
  validTitle,
  type SessionSummary,
  type StoredSession,
} from '../../lib/chatHistory';
import {
  isSyntheticSource,
  linkableUrls,
  sourceKind,
  syntheticLabel,
} from '../guide/syntheticSource';
import {
  initialTurn,
  CHAT_CONTEXT_NOTICE,
  MAX_QUESTION,
  newSessionId,
  reduceTurn,
  validQuestion,
  type TurnAction,
  type TurnState,
} from '../../lib/chatState';
import { CLIENT_TIMEOUT_MS, streamChat } from '../../lib/sse';
import type { ChatPinResponse, RatingResponse } from '../../lib/types';
import { Badge } from '../../ui/Badge';
import { Button } from '../../ui/Button';
import { Card } from '../../ui/Card';
import { ErrorView } from '../../ui/ErrorView';
import { Markdown } from '../../ui/Markdown';
import { parseCourseLink, ReviewSheet, type SheetTarget } from './ReviewSheet';
import { Skeleton } from '../../ui/Skeleton';
import { useToast } from '../../ui/Toast';

interface Turn {
  id: number;
  question: string;
  state: TurnState;
  rating?: 'up' | 'down' | null;
}
type Action =
  | { type: 'add'; turn: Turn }
  | { type: 'turn'; id: number; action: TurnAction }
  | { type: 'reset'; id: number }
  | { type: 'load'; turns: Turn[] }
  | { type: 'clear' };

function turns(state: Turn[], a: Action): Turn[] {
  switch (a.type) {
    case 'add':
      return [...state, a.turn];
    case 'clear':
      return [];
    case 'load':
      return a.turns;
    case 'reset': // retry in place: the question is shown once
      return state.map((t) => (t.id === a.id ? { ...t, state: initialTurn, rating: null } : t));
    case 'turn':
      return state.map((t) => (t.id === a.id ? { ...t, state: reduceTurn(t.state, a.action) } : t));
  }
}

const STAGE_LABEL = {
  searching: '자료를 찾고 있어요',
  verifying: '출처를 확인하고 있어요',
  retrying: '다시 작성하고 있어요',
};
const EXAMPLES = ['수강신청 일정 알려줘', '국가장학금 신청 방법은?', '졸업요건이 궁금해요'];

function Sources({ done }: { done: NonNullable<TurnState['done']> }) {
  if (done.sources.length === 0) return null;
  return (
    <ol className="mt-3 space-y-1 border-t border-line pt-2 text-sm" aria-label="출처 목록">
      {done.sources.map((s, i) => {
        const kind = sourceKind(s.url);
        return (
          <li key={`${i}-${s.url}`} className="flex flex-wrap items-baseline gap-2">
            <span className="text-muted">[{i + 1}]</span>
            {kind.t === 'web' ? (
              <a
                href={kind.href}
                target="_blank"
                rel="noopener noreferrer"
                className="text-accent underline"
              >
                {s.title}
              </a>
            ) : kind.t === 'app' ? (
              <Link to={kind.href} className="text-accent underline">
                {s.title}
              </Link>
            ) : (
              <span>
                {s.title}{' '}
                <span className="text-xs text-muted">
                  · {kind.t === 'synthetic' ? syntheticLabel(s.url) : kind.label}, 링크 없음
                </span>
              </span>
            )}
            {kind.t === 'web' && (
              <span className="text-xs text-muted">{s.postedAt ?? '게시일 정보 없음'}</span>
            )}
          </li>
        );
      })}
    </ol>
  );
}

function Answer({
  turn,
  onRetry,
  onLink,
}: {
  turn: Turn;
  onRetry: () => void;
  onLink?: (href: string) => boolean;
}) {
  const s = turn.state;
  const toast = useToast();
  const [rating, setRating] = useState<'up' | 'down' | null>(turn.rating ?? null);
  const [pinned, setPinned] = useState(false);
  const chatId = s.done?.chatId;

  const rate = async (r: 'up' | 'down') => {
    if (chatId === undefined) return;
    try {
      await put<RatingResponse>(`/chat/messages/${chatId}/rating`, { rating: r });
      setRating(r);
      toast(r === 'up' ? '도움이 됐다니 다행이에요.' : '의견을 담당자에게 전달했어요.');
    } catch (e) {
      toast((e as Error).message, 'error');
    }
  };
  const pin = async () => {
    if (chatId === undefined) return;
    try {
      await post<ChatPinResponse>(`/chat/messages/${chatId}/pin`);
      setPinned(true);
      toast("Today's Pick에 고정했어요.");
    } catch (e) {
      toast((e as Error).message, 'error');
    }
  };

  if (s.phase === 'error' && s.error) {
    return (
      <ErrorView
        error={new ApiClientError(0, s.error.code, s.error.message, [], s.error.retryable)}
        onRetry={s.error.retryable ? onRetry : undefined}
      />
    );
  }
  if (s.phase === 'loading' || (s.phase === 'streaming' && !s.done)) {
    return (
      <div className="space-y-2">
        <p role="status" className="text-sm text-muted">
          {s.stage ? STAGE_LABEL[s.stage] : '답변을 준비하고 있어요'}
          {s.detail ? ` · ${s.detail}` : ''}…
        </p>
        {s.text ? <Markdown text={s.text} /> : <Skeleton lines={2} />}
      </div>
    );
  }
  const done = s.done;
  if (!done) return null;
  const syntheticSource =
    import.meta.env.VITE_CP_BETA === '1' &&
    done.sources.some((source) => isSyntheticSource(source.url));
  return (
    <Card>
      {syntheticSource && <Badge>시연용 합성 데이터 · 사실로 사용하지 마세요</Badge>}
      <Markdown
        text={s.text}
        sourceUrls={linkableUrls(done.sources.map((x) => x.url))}
        onLink={onLink}
      />
      {done.status === 'held' && done.department && (
        <div className="mt-3 rounded-xl bg-brand-soft p-3 text-sm" aria-label="담당 부서">
          <Badge tone="warn">답변 보류</Badge>
          <p className="mt-1 font-medium">{done.department.name}</p>
          <p className="text-muted">문의: {done.department.contact}</p>
          {import.meta.env.VITE_CP_BETA === '1' && (
            <p className="mt-1 text-xs text-muted">
              시연용 가상 연락처예요. 실제 문의는 학교 홈페이지에서 확인해 주세요.
            </p>
          )}
        </div>
      )}
      {done.status === 'out_of_scope' && (
        <div className="mt-3 rounded-xl bg-brand-soft p-3 text-sm">
          <p className="font-medium">이런 질문을 해 보세요</p>
          <ul className="mt-1 list-disc pl-5 text-muted">
            {EXAMPLES.map((e) => (
              <li key={e}>{e}</li>
            ))}
          </ul>
        </div>
      )}
      <Sources done={done} />
      <div className="mt-3 flex flex-wrap items-center gap-2">
        {done.status === 'answered' && (
          <>
            <Button
              variant="ghost"
              aria-label="도움이 됐어요"
              aria-pressed={rating === 'up'}
              onClick={() => void rate('up')}
            >
              <ThumbsUp size={16} />
            </Button>
            <Button
              variant="ghost"
              aria-label="도움이 안 됐어요"
              aria-pressed={rating === 'down'}
              onClick={() => void rate('down')}
            >
              <ThumbsDown size={16} />
            </Button>
          </>
        )}
        {done.deadline && (
          <Button variant="secondary" disabled={pinned} onClick={() => void pin()}>
            {pinned ? '고정됨' : "Today's Pick에 고정"} · 마감 {done.deadline}
          </Button>
        )}
      </div>
    </Card>
  );
}

const BETA = import.meta.env.VITE_CP_BETA === '1';

function History({
  sessions,
  current,
  failed,
  onOpen,
  onRename,
  onDelete,
}: {
  sessions: SessionSummary[] | null;
  current: string;
  failed: boolean;
  onOpen: (id: string) => void;
  onRename: (id: string, title: string) => Promise<boolean>;
  onDelete: (id: string) => void;
}) {
  const [editing, setEditing] = useState<string | null>(null);
  const [draft, setDraft] = useState('');
  const [confirming, setConfirming] = useState<string | null>(null);
  if (failed) return <p className="text-sm text-muted">대화 목록을 불러오지 못했어요.</p>;
  if (sessions === null) return <Skeleton lines={3} />;
  if (sessions.length === 0)
    return <p className="text-sm text-muted">아직 저장된 대화가 없어요. 질문하면 여기에 남아요.</p>;
  return (
    <ul className="space-y-1" aria-label="최근 대화">
      {sessions.map((s) => {
        const active = s.sessionId === current;
        if (editing === s.sessionId) {
          const title = validTitle(draft);
          return (
            <li key={s.sessionId}>
              <form
                className="flex items-center gap-1"
                onSubmit={(e) => {
                  e.preventDefault();
                  if (title) void onRename(s.sessionId, title).then((ok) => ok && setEditing(null));
                }}
              >
                <input
                  value={draft}
                  onChange={(e) => setDraft(e.target.value.slice(0, 40))}
                  aria-label="대화 제목"
                  maxLength={40}
                  autoFocus
                  className="min-w-0 flex-1 rounded-lg border border-line bg-surface px-2 py-1 text-sm"
                />
                <Button type="submit" variant="secondary" disabled={!title}>
                  저장
                </Button>
                <Button
                  variant="ghost"
                  aria-label="제목 변경 취소"
                  onClick={() => setEditing(null)}
                >
                  <X size={14} />
                </Button>
              </form>
            </li>
          );
        }
        return (
          <li
            key={s.sessionId}
            className={`group flex items-center gap-1 rounded-lg ${active ? 'bg-brand-soft' : ''}`}
          >
            <button
              type="button"
              onClick={() => onOpen(s.sessionId)}
              aria-current={active ? 'true' : undefined}
              className="min-h-11 min-w-0 flex-1 truncate px-2 text-left text-sm"
              title={s.title}
            >
              {s.title}
            </button>
            {confirming === s.sessionId ? (
              <>
                <Button
                  variant="secondary"
                  aria-label={`'${s.title}' 대화 삭제 확인`}
                  onClick={() => (setConfirming(null), onDelete(s.sessionId))}
                >
                  삭제
                </Button>
                <Button variant="ghost" aria-label="삭제 취소" onClick={() => setConfirming(null)}>
                  <X size={14} />
                </Button>
              </>
            ) : (
              <>
                <Button
                  variant="ghost"
                  aria-label={`'${s.title}' 제목 변경`}
                  onClick={() => (setDraft(s.title), setEditing(s.sessionId))}
                >
                  <Pencil size={14} />
                </Button>
                <Button
                  variant="ghost"
                  aria-label={`'${s.title}' 대화 삭제`}
                  onClick={() => setConfirming(s.sessionId)}
                >
                  <Trash2 size={14} />
                </Button>
              </>
            )}
          </li>
        );
      })}
    </ul>
  );
}

export default function Chat() {
  const [list, dispatch] = useReducer(turns, []);
  const [params, setParams] = useSearchParams();
  const [session, setSession] = useState(() => params.get('s') ?? newSessionId());
  const [history, setHistory] = useState<SessionSummary[] | null>(BETA ? null : []);
  const [historyFailed, setHistoryFailed] = useState(false);
  const [restoring, setRestoring] = useState(BETA);
  const [sheet, setSheet] = useState(false);
  const [reviewTarget, setReviewTarget] = useState<SheetTarget | null>(null);
  const toast = useToast();
  // Beta: a course link pre-fills the question; the student still has to send it.
  const [input, setInput] = useState(() => {
    if (!BETA) return '';
    const course = new URLSearchParams(window.location.search).get('course');
    const raw = new URLSearchParams(window.location.search).get('raw');
    return course ? (raw ? course : `${course} 과목에 대해 알려줘`).slice(0, MAX_QUESTION) : '';
  });
  const [busy, setBusy] = useState(false);
  const nextId = useRef(1);
  const abort = useRef<AbortController | null>(null);
  const location = useLocation();
  const navigate = useNavigate();

  const loadHistory = useCallback(async () => {
    if (!BETA) return [];
    try {
      const r = await get<{ sessions: SessionSummary[] }>('/chat/sessions');
      setHistory(r.sessions);
      setHistoryFailed(false);
      return r.sessions;
    } catch {
      setHistoryFailed(true);
      return [];
    }
  }, []);

  const keepInUrl = useCallback(
    (id: string | null) => {
      const next = new URLSearchParams(window.location.search);
      if (id) next.set('s', id);
      else next.delete('s');
      next.delete('course');
      next.delete('raw');
      setParams(next, { replace: true });
    },
    [setParams],
  );

  const open = useCallback(
    async (id: string) => {
      abort.current?.abort();
      setSheet(false);
      try {
        const s = await get<StoredSession>(`/chat/sessions/${encodeURIComponent(id)}`);
        dispatch({
          type: 'load',
          turns: s.turns.map((t) => ({
            id: nextId.current++,
            question: t.question,
            state: restoredTurn(t),
            rating: t.rating,
          })),
        });
        setSession(id);
        keepInUrl(id);
      } catch (e) {
        toast((e as Error).message, 'error');
      }
    },
    [keepInUrl, toast],
  );

  // Coming back to /chat restores my last conversation (or the one in the URL). A question typed into the top bar
  // starts a new conversation instead, so it never lands in an old one.
  useEffect(() => {
    if (!BETA) return;
    let cancelled = false;
    const fromBar = Boolean((location.state as { ask?: string } | null)?.ask);
    void loadHistory().then(async (sessions) => {
      const target = fromBar ? null : sessionToOpen(params.get('s'), sessions);
      if (target && !cancelled) await open(target);
      else if (!cancelled && params.get('s')) setSession(newSessionId());
      if (!cancelled) setRestoring(false);
    });
    return () => {
      cancelled = true;
    };
    // runs once on entry
  }, []);

  const run = useCallback(
    async (id: number, question: string, sessionId: string) => {
      const ac = new AbortController();
      abort.current = ac;
      let timedOut = false;
      const timer = setTimeout(() => ((timedOut = true), ac.abort()), CLIENT_TIMEOUT_MS);
      const send = (action: TurnAction) => dispatch({ type: 'turn', id, action });
      setBusy(true);
      try {
        await streamChat(sessionId, question, (event) => send({ type: 'event', event }), ac.signal);
        send({ type: 'end' });
      } catch (e) {
        if (timedOut) {
          send({
            type: 'fail',
            code: 'TIMEOUT',
            message: '답변이 너무 오래 걸려요. 다시 시도해 주세요.',
            retryable: true,
          });
        } else if ((e as Error).name === 'AbortError') {
          send({ type: 'fail', code: 'CANCELLED', message: '질문을 취소했어요.', retryable: true });
        } else if (e instanceof ApiClientError) {
          send({ type: 'fail', code: e.code, message: e.message, retryable: e.retryable });
        } else {
          send({
            type: 'fail',
            code: 'NETWORK',
            message: '서버에 연결하지 못했어요.',
            retryable: true,
          });
        }
      } finally {
        clearTimeout(timer);
        setBusy(false);
        void loadHistory();
      }
    },
    [loadHistory],
  );

  // A `강의평 보기` link in an answer opens the review panel here, in the same conversation.
  const openCourseLink = (href: string) => {
    const target = parseCourseLink(href);
    if (!target) return false;
    setReviewTarget(target);
    return true;
  };
  const ask = (question: string) => {
    const id = nextId.current++;
    dispatch({ type: 'add', turn: { id, question, state: initialTurn } });
    if (BETA) {
      keepInUrl(session);
      window.sessionStorage.setItem('cp-last-chat', session);
    }
    void run(id, question, session);
  };
  const retry = (t: Turn) => {
    if (busy) return;
    dispatch({ type: 'reset', id: t.id });
    void run(t.id, t.question, session);
  };
  // Beta: a question typed into the top bar arrives as router state and is asked once.
  const asked = useRef('');
  useEffect(() => {
    if (restoring) return;
    const question = (location.state as { ask?: string } | null)?.ask?.trim();
    if (!question || !validQuestion(question) || asked.current === location.key) return;
    asked.current = location.key;
    navigate(`${location.pathname}${window.location.search}`, { replace: true, state: null });
    ask(question);
  });
  const submit = (e: React.FormEvent) => {
    e.preventDefault();
    if (busy || restoring || !validQuestion(input)) return;
    ask(input.trim());
    setInput('');
  };
  const newChat = () => {
    abort.current?.abort();
    dispatch({ type: 'clear' });
    setSession(newSessionId());
    keepInUrl(null);
    setInput('');
    setSheet(false);
  };
  const rename = async (id: string, title: string) => {
    try {
      await api('PATCH', `/chat/sessions/${encodeURIComponent(id)}`, { title });
      await loadHistory();
      return true;
    } catch (e) {
      toast((e as Error).message, 'error');
      return false;
    }
  };
  const remove = async (id: string) => {
    try {
      await api('DELETE', `/chat/sessions/${encodeURIComponent(id)}`);
      if (id === session) newChat();
      await loadHistory();
      toast('대화를 삭제했어요.');
    } catch (e) {
      toast((e as Error).message, 'error');
    }
  };

  const historyPanel = (
    <History
      sessions={history}
      current={session}
      failed={historyFailed}
      onOpen={(id) => void open(id)}
      onRename={rename}
      onDelete={(id) => void remove(id)}
    />
  );

  return (
    <div className={BETA ? 'lg:grid lg:grid-cols-[15rem_1fr] lg:gap-6' : ''}>
      {BETA && (
        <aside className="hidden py-4 lg:block" aria-label="대화 목록">
          <h2 className="mb-2 text-sm font-semibold text-muted">최근 대화</h2>
          {historyPanel}
        </aside>
      )}
      <section className="flex min-w-0 flex-col gap-4 py-4" aria-label="Ask Campus">
        <div className="flex items-center justify-between gap-2">
          <h1 className="text-2xl font-semibold text-brand">Ask Campus</h1>
          <div className="flex gap-2">
            {BETA && (
              <Button
                variant="secondary"
                className="lg:hidden"
                aria-expanded={sheet}
                onClick={() => setSheet(true)}
              >
                <List size={16} aria-hidden="true" /> 대화 목록
              </Button>
            )}
            <Button variant="secondary" onClick={newChat}>
              <Plus size={16} aria-hidden="true" /> 새 대화
            </Button>
          </div>
        </div>
        {restoring && <Skeleton lines={3} />}
        {!restoring && list.length === 0 && (
          <Card className="text-sm text-muted">
            <p>학사·장학·시간표 등 캠퍼스 생활을 물어보세요. 답변에는 공식 출처가 함께 표시돼요.</p>
            <div className="mt-2 flex flex-wrap gap-2">
              {EXAMPLES.map((e) => (
                <Button key={e} variant="secondary" disabled={busy} onClick={() => ask(e)}>
                  {e}
                </Button>
              ))}
            </div>
          </Card>
        )}
        <ol className="space-y-4" aria-live="polite">
          {list.map((t) => (
            <li key={t.id} className="space-y-2">
              <p className="ml-auto w-fit max-w-[85%] rounded-2xl bg-brand px-4 py-2 text-surface">
                {t.question}
              </p>
              <Answer
                turn={t}
                onRetry={() => retry(t)}
                onLink={BETA ? openCourseLink : undefined}
              />
            </li>
          ))}
        </ol>
        {reviewTarget && (
          <ReviewSheet
            target={reviewTarget}
            onClose={() => setReviewTarget(null)}
            onAsk={(text) => setInput(text.slice(0, MAX_QUESTION))}
            onSwapped={(result) => {
              setReviewTarget(null);
              navigate(`/timetable?plans=${result.plan.timetableId}`);
            }}
          />
        )}
        <form onSubmit={submit} className="sticky bottom-20 flex flex-col gap-1 bg-canvas pt-2">
          <div className="flex gap-2">
            <textarea
              value={input}
              onChange={(e) => setInput(e.target.value.slice(0, MAX_QUESTION))}
              onKeyDown={(e) => {
                if (e.key === 'Enter' && !e.shiftKey && !e.nativeEvent.isComposing) {
                  e.preventDefault();
                  e.currentTarget.form?.requestSubmit();
                }
              }}
              maxLength={MAX_QUESTION}
              rows={2}
              aria-label="질문 입력"
              placeholder="궁금한 점을 입력하세요"
              className="flex-1 resize-none rounded-xl border border-line bg-surface p-3"
            />
            <Button type="submit" disabled={busy || restoring || !validQuestion(input)}>
              {busy ? '답변 중' : '보내기'}
            </Button>
          </div>
          <p className="text-right text-xs text-muted">
            {input.length}/{MAX_QUESTION}
          </p>
          <p className="text-xs text-muted" role="note">
            {CHAT_CONTEXT_NOTICE}
          </p>
        </form>
      </section>
      {BETA && sheet && (
        <div
          className="fixed inset-0 z-40 lg:hidden"
          role="dialog"
          aria-modal="true"
          aria-label="대화 목록"
        >
          <button
            type="button"
            aria-label="대화 목록 닫기"
            className="absolute inset-0 bg-ink/40"
            onClick={() => setSheet(false)}
          />
          <div className="absolute inset-x-0 bottom-0 max-h-[75vh] overflow-y-auto rounded-t-2xl bg-surface p-4">
            <div className="mb-3 flex items-center justify-between">
              <h2 className="font-semibold">대화 목록</h2>
              <Button variant="ghost" aria-label="닫기" onClick={() => setSheet(false)}>
                <X size={16} />
              </Button>
            </div>
            {historyPanel}
          </div>
        </div>
      )}
    </div>
  );
}
