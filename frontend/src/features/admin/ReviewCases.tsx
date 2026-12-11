import { useState } from 'react';
import { put } from '../../lib/api';
import type { components } from '../../lib/api-types.gen';
import { useApi } from '../../lib/useApi';
import { Button } from '../../ui/Button';
import { Card } from '../../ui/Card';
import { Empty, Loading } from '../../ui/StateViews';
import { AdminError, fieldClass, useAct } from './shared';

type S = components['schemas'];
type Result = S['ReviewResultRequest']['result'];
const RESULTS: Record<Result, string> = {
  add_knowledge: '지식 보강 필요',
  fix_prompt: '프롬프트 수정 필요',
  no_issue: '문제 없음',
};

function CaseCard({ c, act }: { c: S['ReviewCase']; act: ReturnType<typeof useAct> }) {
  const [result, setResult] = useState<Result>('no_issue');
  const [note, setNote] = useState('');
  const [sources, setSources] = useState('');
  const done = c.status === 'done';

  const save = () =>
    act(
      () =>
        put(`/admin/review-cases/${c.caseId}`, {
          result,
          note,
          addedSources: sources
            .split('\n')
            .map((s) => s.trim())
            .filter(Boolean),
        }),
      '검토 결과를 저장했어요. (MOCK: 재색인은 실행되지 않아요)',
    );

  return (
    <Card className="space-y-2">
      <p className="text-xs text-muted">
        #{c.caseId} · {c.reason === 'down_rating' ? '👎 평가' : '답변 보류'} · 검증:{' '}
        {c.verifyResult}
      </p>
      <p className="font-medium">Q. {c.question}</p>
      <p className="text-sm">A. {c.answer}</p>
      {done ? (
        <p className="text-sm text-accent">
          검토 완료: {c.result ? RESULTS[c.result] : '-'} {c.note && `· ${c.note}`}
        </p>
      ) : (
        <div className="space-y-2">
          <label className="block text-sm">
            검토 결과
            <select
              value={result}
              onChange={(e) => setResult(e.target.value as Result)}
              className={fieldClass}
            >
              {Object.entries(RESULTS).map(([v, l]) => (
                <option key={v} value={v}>
                  {l}
                </option>
              ))}
            </select>
          </label>
          <label className="block text-sm">
            메모
            <input
              value={note}
              maxLength={500}
              onChange={(e) => setNote(e.target.value)}
              className={fieldClass}
            />
          </label>
          {result === 'add_knowledge' && (
            <label className="block text-sm">
              추가할 출처 URL (한 줄에 하나)
              <textarea
                rows={2}
                value={sources}
                onChange={(e) => setSources(e.target.value)}
                className={fieldClass}
              />
            </label>
          )}
          <Button onClick={save}>저장</Button>
        </div>
      )}
    </Card>
  );
}

export default function ReviewCases() {
  const [status, setStatus] = useState<'pending' | 'done'>('pending');
  const { data, error, loading, reload } = useApi<S['ReviewCaseList']>(
    `/admin/review-cases?status=${status}`,
  );
  const act = useAct(reload);

  return (
    <div className="space-y-3">
      <div role="group" aria-label="상태" className="flex gap-2">
        {(['pending', 'done'] as const).map((s) => (
          <Button
            key={s}
            variant={status === s ? 'primary' : 'secondary'}
            aria-pressed={status === s}
            onClick={() => setStatus(s)}
          >
            {s === 'pending' ? '검토 대기' : '검토 완료'}
          </Button>
        ))}
      </div>
      {loading && !data ? (
        <Loading />
      ) : error ? (
        <AdminError error={error} onRetry={reload} />
      ) : !data || data.cases.length === 0 ? (
        <Empty>
          {status === 'pending' ? '검토 대기 사례가 없어요.' : '검토 완료된 사례가 없어요.'}
        </Empty>
      ) : (
        data.cases.map((c) => <CaseCard key={c.caseId} c={c} act={act} />)
      )}
    </div>
  );
}
