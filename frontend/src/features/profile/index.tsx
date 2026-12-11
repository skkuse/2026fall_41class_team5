// OWNER: P4  ·  GET/PUT /profile — onboarding answers (FR-COM-07) + notify offsets
import { useState, type FormEvent, type ReactNode } from 'react';
import { Link } from 'react-router-dom';
import options from '../../../../contracts/onboarding-options.json';
import catalog from '../../../../data/academic/departments.json';
import { AvatarRenderer, type AvatarConfig } from '../campus-life/avatar/AvatarRenderer';
import { ApiClientError, put } from '../../lib/api';
import type { components } from '../../lib/api-types.gen';
import { useApi } from '../../lib/useApi';
import { Empty, ErrorView, Loading } from '../../ui/StateViews';

type S = components['schemas'];
const OFFSETS = ['D-7', 'D-3', 'D-1'];
const DIV_LABEL: Record<string, string> = {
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
const toggle = (list: string[], id: string) =>
  list.includes(id) ? list.filter((x) => x !== id) : [...list, id];

function Chips({
  items,
  selected,
  onToggle,
  label,
}: {
  items: { id: string; label: string }[];
  selected: string[];
  onToggle: (id: string) => void;
  label: string;
}) {
  return (
    <div role="group" aria-label={label} className="mt-1 flex flex-wrap gap-2">
      {items.map((o) => (
        <button
          key={o.id}
          type="button"
          aria-pressed={selected.includes(o.id)}
          onClick={() => onToggle(o.id)}
          className={`rounded-full px-3 py-1 text-sm ${selected.includes(o.id) ? 'bg-brand text-surface' : 'bg-brand-soft'}`}
        >
          {o.label}
        </button>
      ))}
    </div>
  );
}

type Profile = S['Profile'];
type Update = S['ProfileUpdate'];
const YEAR = new Date().getFullYear();
const MIN_YEAR = Math.max(2000, YEAR - 30);
const UNSET = '미설정';
const GENDER = { female: '여성', male: '남성', other: '기타', undisclosed: '응답 안 함' };
const RESIDENCE = { commute: '통학', dorm: '기숙사' };
const campusNames: Record<string, string> = catalog.campuses;
const campuses = new Map(
  catalog.departments.map(({ name, campus }) => [name, campusNames[campus]]),
);
type SocialIdentity = { avatarAppearance?: AvatarConfig };
const input = 'w-full rounded-lg border border-line bg-surface px-3 py-2';
const primary =
  'min-h-11 rounded-lg bg-brand px-4 py-2 text-sm font-semibold text-surface disabled:opacity-50';
const secondary =
  'inline-flex min-h-11 items-center rounded-lg border border-line px-4 py-2 text-sm font-semibold text-brand disabled:opacity-50';

function Card({ title, children }: { title: string; children: ReactNode }) {
  return (
    <section className="min-w-0 rounded-2xl border border-line bg-surface p-5 sm:p-6">
      <h2 className="mb-4 font-semibold text-brand">{title}</h2>
      {children}
    </section>
  );
}

function Fact({ label, children }: { label: string; children: ReactNode }) {
  return (
    <div className="grid min-w-0 grid-cols-[6.25rem_minmax(0,1fr)] gap-3 py-2 text-sm">
      <dt className="text-muted">{label}</dt>
      <dd className="min-w-0 whitespace-pre-wrap break-words font-medium">{children ?? UNSET}</dd>
    </div>
  );
}

function labels(ids: string[], items: { id: string; label: string }[]) {
  return ids.length
    ? ids.map((id) => items.find((item) => item.id === id)?.label ?? id).join(' · ')
    : UNSET;
}

function ProfileFacts({ profile }: { profile: Profile }) {
  return (
    <div className="grid gap-4 md:grid-cols-2">
      <Card title="기본 정보">
        <dl className="divide-y divide-line">
          <Fact label="학과">{profile.department}</Fact>
          <Fact label="입학년도">{profile.admissionYear}년</Fact>
          <Fact label="나이">{profile.age == null ? null : `${profile.age}세`}</Fact>
          <Fact label="성별">{profile.gender && GENDER[profile.gender]}</Fact>
        </dl>
      </Card>
      <Card title="생활 정보">
        <dl className="divide-y divide-line">
          <Fact label="거주 형태">{profile.residence && RESIDENCE[profile.residence]}</Fact>
          {profile.residence === 'commute' && (
            <Fact label="통학 시간">
              {profile.commuteMinutes == null ? null : `${profile.commuteMinutes}분`}
            </Fact>
          )}
        </dl>
      </Card>
      <Card title="관심사 및 목표">
        <dl className="divide-y divide-line">
          <Fact label="관심 분야">{labels(profile.interests, options.interests)}</Fact>
          <Fact label="취미">{labels(profile.hobbies, options.hobbies)}</Fact>
          <Fact label="목표">{labels(profile.goals, options.goals)}</Fact>
          <Fact label="직접 입력한 목표">{profile.goalText || UNSET}</Fact>
          <Fact label="관심 동아리 분과">
            {profile.clubDivisions.length
              ? profile.clubDivisions.map((division) => DIV_LABEL[division] ?? division).join(' · ')
              : UNSET}
          </Fact>
        </dl>
      </Card>
      <Card title="서비스 설정">
        <dl>
          <Fact label="마감 알림">{profile.notifyOffsets.join(' · ') || UNSET}</Fact>
        </dl>
        <Link to="/login" className={secondary + ' mt-3'}>
          계정 관리
        </Link>
      </Card>
    </div>
  );
}

function Field({ label, children }: { label: string; children: ReactNode }) {
  return (
    <label className="grid gap-1.5 text-sm font-medium">
      {label}
      {children}
    </label>
  );
}

function Editor({
  profile,
  onCancel,
  onSaved,
}: {
  profile: Profile;
  onCancel: () => void;
  onSaved: () => void;
}) {
  const departments = useApi<S['Departments']>('/departments');
  const [draft, setDraft] = useState<Profile>(profile);
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState<ApiClientError | null>(null);
  const set = <K extends keyof Profile>(key: K, value: Profile[K]) =>
    setDraft((current) => ({ ...current, [key]: value }));
  const allOffsets = [...new Set([...OFFSETS, ...profile.notifyOffsets])];
  const names = departments.data?.departments ?? [];
  const save = async (event: FormEvent) => {
    event.preventDefault();
    if (!draft.interests.length) {
      setError(new ApiClientError(400, 'VALIDATION_ERROR', '관심 분야를 1개 이상 골라 주세요.'));
      return;
    }
    const changes: Update = {};
    const fields = [
      'department',
      'admissionYear',
      'age',
      'gender',
      'residence',
      'commuteMinutes',
      'interests',
      'hobbies',
      'goals',
      'goalText',
      'notifyOffsets',
    ] as const;
    const copyChanged = <K extends (typeof fields)[number]>(key: K) => {
      if (draft[key] !== profile[key]) changes[key] = draft[key];
    };
    fields.forEach(copyChanged);
    setSaving(true);
    setError(null);
    try {
      await put<S['ProfileUpdated']>('/profile', changes);
      onSaved();
    } catch (err) {
      setError(
        err instanceof ApiClientError
          ? err
          : new ApiClientError(0, 'NETWORK', '저장하지 못했어요. 다시 시도해 주세요.'),
      );
    } finally {
      setSaving(false);
    }
  };

  return (
    <form onSubmit={save} className="space-y-4" aria-label="프로필 수정">
      <fieldset disabled={saving} className="grid min-w-0 gap-4 md:grid-cols-2">
        <Card title="기본 정보">
          <div className="grid gap-3 sm:grid-cols-2">
            <Field label="학과">
              <select
                aria-label="학과"
                className={input}
                value={draft.department}
                disabled={!names.length}
                onChange={(event) => set('department', event.target.value)}
              >
                {!names.includes(profile.department) && <option>{profile.department}</option>}
                {names.map((name) => (
                  <option key={name}>{name}</option>
                ))}
              </select>
            </Field>
            <Field label="입학년도">
              <input
                className={input}
                type="number"
                required
                min={Math.min(MIN_YEAR, profile.admissionYear)}
                max={YEAR}
                value={draft.admissionYear || ''}
                onChange={(event) => set('admissionYear', Number(event.target.value))}
              />
            </Field>
            <Field label="나이">
              <input
                className={input}
                type="number"
                min={15}
                max={100}
                placeholder={UNSET}
                value={draft.age ?? ''}
                onChange={(event) =>
                  set('age', event.target.value === '' ? null : Number(event.target.value))
                }
              />
            </Field>
            <Field label="성별">
              <select
                aria-label="성별"
                className={input}
                value={draft.gender ?? ''}
                onChange={(event) =>
                  set('gender', (event.target.value || null) as Profile['gender'])
                }
              >
                <option value="">{UNSET}</option>
                {Object.entries(GENDER).map(([value, name]) => (
                  <option key={value} value={value}>
                    {name}
                  </option>
                ))}
              </select>
            </Field>
          </div>
          {departments.loading && <Loading label="학과 목록을 불러오는 중이에요" />}
          {departments.error && (
            <div role="alert" className="mt-2 text-sm text-danger">
              <p>{departments.error.message}</p>
              <button type="button" className="underline" onClick={departments.reload}>
                학과 목록 다시 불러오기
              </button>
            </div>
          )}
          {!departments.loading && !departments.error && !names.length && (
            <p className="mt-2 text-sm text-muted">선택 가능한 학과가 없어요.</p>
          )}
        </Card>
        <Card title="생활 정보">
          <div className="grid gap-3">
            <Field label="거주 형태">
              <select
                aria-label="거주 형태"
                className={input}
                value={draft.residence ?? ''}
                onChange={(event) => set('residence', event.target.value as Profile['residence'])}
              >
                {!draft.residence && <option value="">{UNSET}</option>}
                <option value="commute">통학</option>
                <option value="dorm">기숙사</option>
              </select>
            </Field>
            {draft.residence === 'commute' && (
              <Field label="통학 시간(분)">
                <input
                  className={input}
                  type="number"
                  min={0}
                  max={180}
                  placeholder={UNSET}
                  value={draft.commuteMinutes ?? ''}
                  onChange={(event) =>
                    set(
                      'commuteMinutes',
                      event.target.value === '' ? null : Number(event.target.value),
                    )
                  }
                />
              </Field>
            )}
          </div>
        </Card>
        <Card title="관심사 및 목표">
          <div className="space-y-4">
            {(
              [
                ['interests', '관심 분야 (1개 이상)'],
                ['hobbies', '취미'],
                ['goals', '목표'],
              ] as const
            ).map(([key, label]) => (
              <div key={key}>
                <p className="text-sm font-medium">{label}</p>
                <Chips
                  label={label}
                  items={options[key]}
                  selected={draft[key]}
                  onToggle={(id) => set(key, toggle(draft[key], id))}
                />
              </div>
            ))}
            <Field label="직접 입력한 목표">
              <textarea
                aria-label="직접 입력한 목표"
                className={input}
                rows={3}
                maxLength={100}
                placeholder={UNSET}
                value={draft.goalText ?? ''}
                onChange={(event) => set('goalText', event.target.value || null)}
              />
            </Field>
          </div>
        </Card>
        <Card title="서비스 설정">
          <fieldset>
            <legend className="text-sm font-medium">마감 알림</legend>
            <div className="mt-2 flex flex-wrap gap-4">
              {allOffsets.map((offset) => (
                <label key={offset} className="flex items-center gap-2 text-sm">
                  <input
                    type="checkbox"
                    checked={draft.notifyOffsets.includes(offset)}
                    onChange={() => set('notifyOffsets', toggle(draft.notifyOffsets, offset))}
                  />
                  {offset}
                </label>
              ))}
            </div>
          </fieldset>
        </Card>
      </fieldset>
      {error && (
        <div role="alert" className="rounded-xl border border-danger/30 p-4 text-sm text-danger">
          <p>{error.message}</p>
          {error.fields.map((field) => (
            <p key={field.field}>{field.message}</p>
          ))}
        </div>
      )}
      <div className="flex justify-end gap-3">
        <button type="button" className={secondary} disabled={saving} onClick={onCancel}>
          취소
        </button>
        <button className={primary} disabled={saving}>
          {saving ? '저장 중…' : '저장'}
        </button>
      </div>
    </form>
  );
}

export default function Page() {
  const profile = useApi<Profile>('/profile');
  const beta = import.meta.env.VITE_CP_BETA === '1';
  const social = useApi<SocialIdentity>(beta ? '/social/profile' : null);
  const [editing, setEditing] = useState(false);
  const [saved, setSaved] = useState(false);
  const data = profile.data;
  if (profile.loading) return <Loading />;
  if (profile.error) return <ErrorView error={profile.error} onRetry={profile.reload} />;
  if (!data) return <Empty>표시할 프로필이 없어요.</Empty>;

  return (
    <section className="mx-auto max-w-5xl space-y-4 py-5 sm:py-8">
      <h1 className="text-2xl font-semibold text-brand">MY</h1>
      <div className="rounded-2xl border border-line bg-brand-soft p-5 sm:p-6">
        <div className="flex flex-col gap-4 sm:flex-row sm:items-center">
          <div className="flex min-w-0 flex-1 items-center gap-4">
            <div className="flex size-20 shrink-0 items-center justify-center overflow-hidden rounded-full bg-surface">
              <AvatarRenderer
                config={social.data?.avatarAppearance}
                label="내 프로필 이미지"
                size={60}
              />
            </div>
            <div className="min-w-0">
              <h2 className="break-words text-xl font-semibold text-brand">{data.department}</h2>
              <p className="mt-1 text-sm text-ink">
                {data.admissionYear}년 입학 ·{' '}
                {data.studentType === 'freshman' ? '신입생' : '재학생'}
              </p>
              <p className="mt-1 text-sm text-muted">{campuses.get(data.department) ?? UNSET}</p>
            </div>
          </div>
          {!editing && (
            <button
              className={primary}
              onClick={() => {
                setSaved(false);
                setEditing(true);
              }}
            >
              프로필 수정
            </button>
          )}
        </div>
        {social.error && (
          <div className="mt-3">
            <ErrorView error={social.error} onRetry={social.reload} />
          </div>
        )}
        {beta && (
          <Link to="/plaza" className="mt-3 inline-block text-sm font-medium text-brand underline">
            광장에서 아바타 관리
          </Link>
        )}
      </div>
      {saved && (
        <p role="status" className="text-sm text-brand">
          프로필을 저장했어요.
        </p>
      )}
      {editing ? (
        <Editor
          profile={data}
          onCancel={() => setEditing(false)}
          onSaved={() => {
            setEditing(false);
            setSaved(true);
            profile.reload();
          }}
        />
      ) : (
        <ProfileFacts profile={data} />
      )}
    </section>
  );
}
