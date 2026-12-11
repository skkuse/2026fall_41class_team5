// OWNER: P2  ·  Briefing cards (pin, source badge, original link, D-day), shared by both homes.
import { Pin } from 'lucide-react';
import { useState } from 'react';
import { put } from '../../lib/api';
import type { BriefingCard, BriefingToday } from '../../lib/types';
import { useApi } from '../../lib/useApi';
import { Empty, ErrorView, Loading } from '../../ui/StateViews';
import { parseReason } from './source';

/** `limit` shows that many cards (pinned ones first) with a button for the rest. */
export default function BriefingList({ limit }: { limit?: number }) {
  const [expanded, setExpanded] = useState(false);
  const { data, error, loading, reload } = useApi<BriefingToday>('/briefings/today');

  const toggle = async (card: BriefingCard) => {
    await put(`/briefings/${card.briefingId}/pin`, { pinned: !card.isPinned });
    reload();
  };

  const all = data?.briefings ?? [];
  const cards =
    limit === undefined || expanded
      ? all
      : [...all].sort((a, b) => Number(b.isPinned) - Number(a.isPinned)).slice(0, limit);
  const hidden = limit === undefined ? 0 : all.length - limit;

  return (
    <>
      {loading && <Loading />}
      {error && <ErrorView error={error} onRetry={reload} />}
      {data?.isStale && (
        <p
          role="status"
          className="mt-3 rounded-xl border border-line bg-brand-soft p-3 text-sm text-muted"
        >
          최신 공지를 불러오지 못해 이전 내용을 보여드려요.
        </p>
      )}
      {data && data.briefings.length === 0 && <Empty>오늘 확인할 카드가 없어요.</Empty>}
      <ul className="mt-4 space-y-3">
        {cards.map((c) => {
          const src = parseReason(c.reason);
          return (
            <li key={c.briefingId} className="rounded-2xl border border-line bg-surface p-4">
              <div className="flex items-start justify-between gap-3">
                <h2 className="font-medium">
                  {src.kind !== 'none' && (
                    <span
                      data-testid="source-badge"
                      title={src.kind === 'real' ? `출처 ${src.label}` : '시연용 데이터'}
                      className={`mr-2 rounded-full px-2 py-0.5 text-xs ${src.kind === 'real' ? 'bg-brand text-surface' : 'bg-brand-soft text-accent'}`}
                    >
                      {src.kind === 'real' ? '실제 공지' : '데모'}
                    </span>
                  )}
                  {c.title}
                </h2>
                <button
                  aria-label={c.isPinned ? '고정 해제' : '고정'}
                  aria-pressed={c.isPinned}
                  onClick={() => toggle(c)}
                  className={c.isPinned ? 'text-brand' : 'text-muted'}
                >
                  <Pin size={18} />
                </button>
              </div>
              {c.summary && <p className="mt-1 line-clamp-3 text-sm text-muted">{c.summary}</p>}
              {c.sourceUrl && src.kind === 'real' && (
                <a
                  href={c.sourceUrl}
                  target="_blank"
                  rel="noreferrer"
                  className="mt-1 block truncate text-xs text-brand underline"
                >
                  원문 보기
                </a>
              )}
              <p className="mt-2 flex flex-wrap justify-between gap-2 text-xs text-muted">
                <span>
                  {src.reason}
                  {src.dates.length > 0 && ` · ${src.dates.join(' · ')}`}
                </span>
                {/* dday is null for no deadline and for a date the notice does not confirm (issue #1). */}
                <span
                  aria-label={
                    c.dday !== null
                      ? `마감 D-${c.dday}`
                      : c.deadline
                        ? '마감일 확인 필요'
                        : '마감일 없음'
                  }
                  className={c.dday !== null && c.dday <= 3 ? 'font-semibold text-danger' : ''}
                >
                  {[
                    c.dday !== null && `D-${c.dday}`,
                    c.deadline && !c.deadlineCertain && '마감일은 원문을 확인하세요',
                  ]
                    .filter(Boolean)
                    .join(' · ')}
                </span>
              </p>
            </li>
          );
        })}
      </ul>
      {hidden > 0 && (
        <button
          type="button"
          aria-expanded={expanded}
          onClick={() => setExpanded(!expanded)}
          className="mt-2 min-h-11 w-full rounded-xl border border-line text-sm text-brand"
        >
          {expanded ? '접기' : `${hidden}개 더 보기`}
        </button>
      )}
    </>
  );
}
