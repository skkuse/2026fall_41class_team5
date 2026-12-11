import { useState, type FormEvent } from 'react';
import { api, post } from '../../lib/api';
import type { components } from '../../lib/api-types.gen';
import { useApi } from '../../lib/useApi';
import { Button } from '../../ui/Button';
import { Card } from '../../ui/Card';
import { Empty, Loading } from '../../ui/StateViews';
import { AdminError, fieldClass, useAct } from './shared';

type S = components['schemas'];
const TYPES: Record<S['CrawlTarget']['type'], string> = {
  notice_board: '공지 게시판',
  academic_calendar: '학사 일정',
  web_page: '일반 페이지',
};

export default function CrawlTargets() {
  const { data, error, loading, reload } = useApi<S['CrawlTargetList']>('/admin/crawl-targets');
  const act = useAct(reload);
  const [name, setName] = useState('');
  const [url, setUrl] = useState('');
  const [type, setType] = useState<S['CrawlTarget']['type']>('notice_board');

  if (loading && !data) return <Loading />;
  if (error) return <AdminError error={error} onRetry={reload} />;
  if (!data) return null;

  const add = async (e: FormEvent) => {
    e.preventDefault();
    const ok = await act(
      () => post('/admin/crawl-targets', { name, url, type, interval: '6h' }),
      '수집 대상을 추가했어요. (MOCK: 실제 수집은 하지 않아요)',
    );
    if (ok) {
      setName('');
      setUrl('');
    }
  };

  return (
    <div className="space-y-3">
      {data.targets.length === 0 ? (
        <Empty>등록된 수집 대상이 없어요.</Empty>
      ) : (
        <ul className="space-y-2">
          {data.targets.map((t) => (
            <li key={t.targetId}>
              <Card className="space-y-1">
                <p className="font-medium">
                  {t.name}{' '}
                  <span className="text-xs text-muted">
                    · {TYPES[t.type]} · {t.interval}
                  </span>
                </p>
                <p className="break-all text-xs text-muted">{t.url}</p>
                <p className="text-sm">
                  최근 실행:{' '}
                  {t.lastRunAt
                    ? `${t.lastRunAt.slice(0, 16).replace('T', ' ')} · ${t.lastStatus === 'success' ? '성공' : '실패'}`
                    : '없음'}
                  {t.lastError && <span className="text-danger"> ({t.lastError})</span>}
                </p>
                <div className="flex gap-2">
                  <Button
                    variant="secondary"
                    onClick={() =>
                      act(
                        () => post('/admin/crawl-runs', { targetId: t.targetId }),
                        '[MOCK] 실행 기록만 남겼어요. 실제 수집·재색인은 하지 않아요.',
                      )
                    }
                  >
                    즉시 실행 (MOCK)
                  </Button>
                  <Button
                    variant="ghost"
                    aria-label={`${t.name} 삭제`}
                    onClick={() =>
                      window.confirm(`"${t.name}"을(를) 삭제할까요?`) &&
                      act(() => api('DELETE', `/admin/crawl-targets/${t.targetId}`), '삭제했어요.')
                    }
                  >
                    삭제
                  </Button>
                </div>
              </Card>
            </li>
          ))}
        </ul>
      )}

      <Card>
        <form onSubmit={add} className="space-y-2">
          <h2 className="font-medium">수집 대상 추가</h2>
          <label className="block text-sm">
            이름
            <input
              required
              value={name}
              onChange={(e) => setName(e.target.value)}
              className={fieldClass}
            />
          </label>
          <label className="block text-sm">
            URL
            <input
              required
              type="url"
              value={url}
              onChange={(e) => setUrl(e.target.value)}
              placeholder="https://"
              className={fieldClass}
            />
          </label>
          <label className="block text-sm">
            종류
            <select
              value={type}
              onChange={(e) => setType(e.target.value as S['CrawlTarget']['type'])}
              className={fieldClass}
            >
              {Object.entries(TYPES).map(([v, l]) => (
                <option key={v} value={v}>
                  {l}
                </option>
              ))}
            </select>
          </label>
          <Button type="submit">추가</Button>
        </form>
      </Card>
    </div>
  );
}
