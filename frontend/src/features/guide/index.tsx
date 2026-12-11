// OWNER: P3  ·  /guide: category chips, card list, card detail, checklist (optimistic + offline queue)
import { Link, Route, Routes, useParams, useSearchParams } from 'react-router-dom';
import { isWithinDays } from '../../lib/time';
import type {
  ChecklistItem,
  GuideCardDetail,
  GuideCardList,
  GuideCategories,
} from '../../lib/types';
import { useApi } from '../../lib/useApi';
import { Badge } from '../../ui/Badge';
import { Button } from '../../ui/Button';
import { isSyntheticSource, linkableUrls, syntheticLabel } from './syntheticSource';
import { Card } from '../../ui/Card';
import { ErrorView } from '../../ui/ErrorView';
import { Markdown } from '../../ui/Markdown';
import { Skeleton } from '../../ui/Skeleton';
import { Empty } from '../../ui/StateViews';
import { useChecklist } from './useChecklist';

function StatusBadges({
  status,
  updatedAt,
  changed,
}: {
  status: string;
  updatedAt: string;
  changed?: boolean;
}) {
  return (
    <span className="flex flex-wrap gap-1">
      {status === 'needs_check' && <Badge tone="warn">확인 필요</Badge>}
      {changed !== false && isWithinDays(updatedAt, 7) && <Badge>업데이트됨</Badge>}
    </span>
  );
}

function Checklist() {
  const { items, error, loading, reload, toggle, pending } = useChecklist();
  return (
    <section aria-labelledby="checklist-h" className="space-y-2">
      <h2 id="checklist-h" className="text-lg font-semibold text-brand">
        내 체크리스트
      </h2>
      {loading && !items && <Skeleton lines={3} />}
      {error && <ErrorView error={error} onRetry={reload} />}
      {items && items.length === 0 && <Empty>할 일이 없어요.</Empty>}
      {items && items.length > 0 && (
        <ul className="space-y-2">
          {items.map((i: ChecklistItem) => (
            <li key={i.itemId}>
              <label className="flex cursor-pointer items-center gap-3 rounded-xl border border-line bg-surface p-3">
                <input
                  type="checkbox"
                  checked={i.done}
                  onChange={() => void toggle(i)}
                  className="size-5 accent-accent"
                />
                <span className={`flex-1 ${i.done ? 'text-muted line-through' : ''}`}>
                  {i.title}
                </span>
                {i.deadline && <span className="text-xs text-muted">{i.deadline}</span>}
                {pending.has(i.itemId) && <Badge tone="warn">동기화 대기</Badge>}
              </label>
            </li>
          ))}
        </ul>
      )}
    </section>
  );
}

function CardList() {
  const [params, setParams] = useSearchParams();
  const category = params.get('category');
  const cats = useApi<GuideCategories>('/guide/categories');
  const cards = useApi<GuideCardList>(
    `/guide/cards${category ? `?category=${encodeURIComponent(category)}` : ''}`,
  );
  const pick = (c: string | null) => setParams(c ? { category: c } : {});
  return (
    <div className="space-y-6 py-4">
      <h1 className="text-2xl font-semibold text-brand">가이드</h1>
      <Checklist />
      <section className="space-y-3" aria-labelledby="cards-h">
        <h2 id="cards-h" className="text-lg font-semibold text-brand">
          안내 카드
        </h2>
        <div className="flex flex-wrap gap-2" role="group" aria-label="카테고리">
          {[null, ...(cats.data?.categories ?? [])].map((c) => (
            <Button
              key={c ?? 'all'}
              variant={c === category ? 'primary' : 'secondary'}
              aria-pressed={c === category}
              onClick={() => pick(c)}
            >
              {c ?? '전체'}
            </Button>
          ))}
        </div>
        {cats.error && <ErrorView error={cats.error} onRetry={cats.reload} />}
        {cards.loading && <Skeleton lines={4} />}
        {cards.error && <ErrorView error={cards.error} onRetry={cards.reload} />}
        {cards.data && cards.data.cards.length === 0 && (
          <Empty>이 카테고리에는 카드가 없어요.</Empty>
        )}
        <ul className="space-y-2">
          {cards.data?.cards.map((c) => (
            <li key={c.cardId}>
              <Link to={`/guide/${c.cardId}`} className="block">
                <Card className="hover:bg-brand-soft">
                  <p className="text-xs text-muted">{c.category}</p>
                  <p className="font-medium">{c.title}</p>
                  <div className="mt-1">
                    <StatusBadges status={c.status} updatedAt={c.updatedAt} />
                  </div>
                </Card>
              </Link>
            </li>
          ))}
        </ul>
      </section>
    </div>
  );
}

function CardDetail() {
  const { cardId } = useParams();
  const { data, error, loading, reload } = useApi<GuideCardDetail>(`/guide/cards/${cardId}`);
  return (
    <div className="space-y-4 py-4">
      <Link to="/guide" className="text-sm text-accent underline">
        ← 가이드 목록
      </Link>
      {loading && <Skeleton lines={6} />}
      {error && <ErrorView error={error} onRetry={reload} />}
      {data && (
        <article className="space-y-4">
          <header className="space-y-1">
            <p className="text-xs text-muted">{data.category}</p>
            <h1 className="text-2xl font-semibold text-brand">{data.title}</h1>
            <StatusBadges status={data.status} updatedAt={data.updatedAt} />
          </header>
          {data.changeSummary && isWithinDays(data.updatedAt, 7) && (
            <Card className="bg-brand-soft text-sm">
              <strong>업데이트됨</strong> · {data.changeSummary}
            </Card>
          )}
          {data.status === 'needs_check' && (
            <p className="text-sm text-warn">
              이 내용은 최신 여부를 확인 중이에요. 공식 출처를 함께 확인해 주세요.
            </p>
          )}
          <Markdown text={data.body} sourceUrls={linkableUrls(data.sourceUrls)} />
          <section aria-labelledby="src-h">
            <h2 id="src-h" className="font-semibold text-brand">
              출처
            </h2>
            <ol className="mt-1 list-decimal space-y-1 pl-5 text-sm">
              {data.sourceUrls.map((u) => (
                <li key={u}>
                  {isSyntheticSource(u) ? (
                    <span className="break-all text-muted">{syntheticLabel(u)} · 링크 없음</span>
                  ) : (
                    <a
                      href={u}
                      target="_blank"
                      rel="noopener noreferrer"
                      className="break-all text-accent underline"
                    >
                      {u}
                    </a>
                  )}
                </li>
              ))}
            </ol>
          </section>
          <p className="text-xs text-muted">
            {data.sourceUrls.some(isSyntheticSource)
              ? '시연용 합성 자료예요. 확인일은 예시이며 실제 확인이 아니에요.'
              : `마지막 확인: ${data.checkedAt.slice(0, 10)}`}
          </p>
        </article>
      )}
    </div>
  );
}

export default function Guide() {
  return (
    <Routes>
      <Route index element={<CardList />} />
      <Route path=":cardId" element={<CardDetail />} />
    </Routes>
  );
}
