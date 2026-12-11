import { useState, type FormEvent } from 'react';
import { api, post } from '../../lib/api';
import type { components } from '../../lib/api-types.gen';
import { useApi } from '../../lib/useApi';
import { Button } from '../../ui/Button';
import { Card } from '../../ui/Card';
import { Empty, Loading } from '../../ui/StateViews';
import { AdminError, fieldClass, useAct } from './shared';

type S = components['schemas'];
const DIVISIONS: Record<string, string> = {
  performing_arts: '공연예술',
  instrumental: '연주',
  culture_creation: '문화창작',
  hobby: '취미',
  sports: '체육',
  religion: '종교',
  academic_social: '학술·사회',
  volunteer: '봉사',
  science_tech: '과학기술',
};

export default function Activities() {
  const { data, error, loading, reload } = useApi<S['AdminActivityList']>('/admin/activities');
  const act = useAct(reload);
  const [editing, setEditing] = useState<number | null>(null);
  const [name, setName] = useState('');
  const [category, setCategory] = useState<'club' | 'external'>('external');
  const [division, setDivision] = useState('science_tech');
  const [description, setDescription] = useState('');
  const [recruitEnd, setRecruitEnd] = useState('');

  if (loading && !data) return <Loading />;
  if (error) return <AdminError error={error} onRetry={reload} />;
  if (!data) return null;

  const reset = () => {
    setEditing(null);
    setName('');
    setDescription('');
    setRecruitEnd('');
  };

  const startEdit = (a: S['AdminActivity']) => {
    setEditing(a.activityId);
    setName(a.name);
    setCategory(a.category);
    setDivision(a.division ?? 'science_tech');
    setDescription(a.description);
    setRecruitEnd(a.recruitEnd ?? '');
  };

  const submit = async (e: FormEvent) => {
    e.preventDefault();
    const body = {
      name,
      category,
      description,
      division: category === 'club' ? division : null,
      recruitEnd: recruitEnd || null,
    };
    const ok = await act(
      () =>
        editing === null
          ? post('/admin/activities', body)
          : api('PUT', `/admin/activities/${editing}`, body),
      editing === null ? '활동을 등록했어요.' : '활동을 수정했어요.',
    );
    if (ok) reset();
  };

  return (
    <div className="space-y-3">
      {data.activities.length === 0 ? (
        <Empty>등록된 활동이 없어요.</Empty>
      ) : (
        <ul className="space-y-2">
          {data.activities.map((a) => (
            <li key={a.activityId}>
              <Card className="space-y-1">
                <p className="font-medium">
                  {a.name}{' '}
                  <span className="text-xs text-muted">
                    ·{' '}
                    {a.category === 'club'
                      ? `동아리(${DIVISIONS[a.division ?? ''] ?? '-'})`
                      : '대외활동'}
                  </span>
                </p>
                <p className="text-sm text-muted">{a.description}</p>
                <p className="text-xs text-muted">모집 마감: {a.recruitEnd ?? '미정'}</p>
                <div className="flex gap-2">
                  <Button variant="secondary" onClick={() => startEdit(a)}>
                    수정
                  </Button>
                  <Button
                    variant="ghost"
                    aria-label={`${a.name} 삭제`}
                    onClick={() =>
                      window.confirm(`"${a.name}"을(를) 삭제할까요?`) &&
                      act(() => api('DELETE', `/admin/activities/${a.activityId}`), '삭제했어요.')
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
        <form onSubmit={submit} className="space-y-2">
          <h2 className="font-medium">
            {editing === null ? '활동 등록' : `활동 #${editing} 수정`}
          </h2>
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
            구분
            <select
              value={category}
              onChange={(e) => setCategory(e.target.value as 'club' | 'external')}
              className={fieldClass}
            >
              <option value="external">대외활동</option>
              <option value="club">동아리</option>
            </select>
          </label>
          {category === 'club' && (
            <label className="block text-sm">
              분과
              <select
                value={division}
                onChange={(e) => setDivision(e.target.value)}
                className={fieldClass}
              >
                {Object.entries(DIVISIONS).map(([v, l]) => (
                  <option key={v} value={v}>
                    {l}
                  </option>
                ))}
              </select>
            </label>
          )}
          <label className="block text-sm">
            설명
            <textarea
              rows={2}
              value={description}
              onChange={(e) => setDescription(e.target.value)}
              className={fieldClass}
            />
          </label>
          <label className="block text-sm">
            모집 마감일
            <input
              type="date"
              value={recruitEnd}
              onChange={(e) => setRecruitEnd(e.target.value)}
              className={fieldClass}
            />
          </label>
          <div className="flex gap-2">
            <Button type="submit">{editing === null ? '등록' : '저장'}</Button>
            {editing !== null && (
              <Button variant="ghost" onClick={reset}>
                취소
              </Button>
            )}
          </div>
        </form>
      </Card>
    </div>
  );
}
