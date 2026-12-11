// OWNER: P4  ·  SRS FR-COM-05 / Table 3.3 — 4-step onboarding. Options: contracts/onboarding-options.json
import { useEffect, useState } from 'react';
import { useNavigate } from 'react-router-dom';
import options from '../../../../contracts/onboarding-options.json';
import { ApiClientError, post, put } from '../../lib/api';
import type { components } from '../../lib/api-types.gen';
import { useApi } from '../../lib/useApi';
import { Empty, ErrorView, Loading } from '../../ui/StateViews';
import {
  TOTAL_STEPS,
  emptyForm,
  toAnswers,
  toggle,
  validateStep,
  type FieldErrors,
  type Form,
  type Gender,
} from './validation';

type S = components['schemas'];
const YEAR = new Date().getFullYear();
const inputCls = 'w-full rounded-lg border border-line bg-surface px-3 py-2';
const TITLES = [
  '학과와 입학년도를 알려 주세요',
  '어디서 학교에 다니나요?',
  '관심사를 골라 주세요',
  '이루고 싶은 목표는요?',
];
const GENDERS: [Gender, string][] = [
  ['female', '여성'],
  ['male', '남성'],
  ['other', '기타'],
  ['undisclosed', '밝히지 않음'],
];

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
    <div role="group" aria-label={label} className="flex flex-wrap gap-2">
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

function Field({
  label,
  error,
  children,
}: {
  label: string;
  error?: string;
  children: React.ReactNode;
}) {
  return (
    <div>
      <span className="text-sm font-medium">{label}</span>
      <div className="mt-1">{children}</div>
      {error && (
        <span role="alert" className="mt-1 block text-sm text-danger">
          {error}
        </span>
      )}
    </div>
  );
}

export default function Page() {
  const nav = useNavigate();
  const depts = useApi<S['Departments']>('/departments');
  const draft = useApi<S['OnboardingDraft-Output']>('/onboarding/draft');
  const [step, setStep] = useState(1);
  const [f, setF] = useState<Form>(emptyForm);
  const [errors, setErrors] = useState<FieldErrors>({});
  const [fatal, setFatal] = useState<ApiClientError | null>(null);
  const [busy, setBusy] = useState(false);
  const [done, setDone] = useState(false);
  const [draftReady, setDraftReady] = useState(false);
  const set = <K extends keyof Form>(k: K, v: Form[K]) => setF((p) => ({ ...p, [k]: v }));

  useEffect(() => {
    if (!draft.data) return;
    const a = draft.data.answers;
    setF({
      department: a.department ?? '',
      admissionYear: a.admissionYear?.toString() ?? '',
      age: a.age?.toString() ?? '',
      gender: a.gender ?? '',
      residence: a.residence ?? '',
      commuteMinutes: a.commuteMinutes?.toString() ?? '',
      hobbies: a.hobbies,
      interests: a.interests,
      goals: a.goals,
      goalText: a.goalText ?? '',
    });
    setStep(draft.data.step);
    setDraftReady(true);
  }, [draft.data]);

  const go = async (to: number) => {
    setBusy(true);
    setFatal(null);
    try {
      await put('/onboarding/draft', { step: to, answers: toAnswers(f) });
      setStep(to);
      setErrors({});
    } catch (err) {
      setFatal(err as ApiClientError);
    } finally {
      setBusy(false);
    }
  };

  const next = () => {
    const e = validateStep(step, f, YEAR);
    setErrors(e);
    if (Object.keys(e).length === 0) void go(step + 1);
  };

  const finish = async () => {
    const e = validateStep(step, f, YEAR);
    setErrors(e);
    if (Object.keys(e).length) return;
    setBusy(true);
    setFatal(null);
    try {
      await post('/onboarding/complete', toAnswers(f));
      setDone(true);
      setTimeout(() => nav('/', { replace: true }), 1500);
    } catch (err) {
      const apiErr = err as ApiClientError;
      if (apiErr.fields?.length) {
        const map = Object.fromEntries(apiErr.fields.map((x) => [x.field, x.message]));
        setErrors(map);
        const order: [number, string[]][] = [
          [1, ['department', 'admissionYear', 'age', 'gender']],
          [2, ['residence', 'commuteMinutes']],
          [3, ['interests', 'hobbies']],
          [4, ['goals', 'goalText']],
        ];
        const hit = order.find(([, keys]) => keys.some((k) => k in map));
        if (hit) setStep(hit[0]);
      } else setFatal(apiErr);
    } finally {
      setBusy(false);
    }
  };

  if (done)
    return (
      <section role="status" className="py-16 text-center">
        <h1 className="text-2xl font-semibold text-brand">맞춤 안내를 준비했어요</h1>
        <p className="mt-2 text-muted">홈으로 이동하는 중이에요…</p>
      </section>
    );
  if (depts.error) return <ErrorView error={depts.error} onRetry={depts.reload} />;
  if (draft.error) return <ErrorView error={draft.error} onRetry={draft.reload} />;
  if (depts.loading || draft.loading || !draftReady) return <Loading />;
  const departments = depts.data?.departments ?? [];
  if (departments.length === 0) return <Empty>선택할 수 있는 학과가 없어요.</Empty>;

  return (
    <section className="mx-auto max-w-lg space-y-5 py-6">
      <header>
        <p aria-label="진행 단계" className="text-sm text-muted">
          {step} / {TOTAL_STEPS} 단계
        </p>
        <h1 className="text-2xl font-semibold text-brand">{TITLES[step - 1]}</h1>
        <div className="mt-2 h-1 rounded bg-brand-soft">
          <div
            className="h-1 rounded bg-brand"
            style={{ width: `${(step / TOTAL_STEPS) * 100}%` }}
          />
        </div>
      </header>
      {fatal && <ErrorView error={fatal} />}

      {step === 1 && (
        <div className="space-y-4">
          <Field label="학과 (필수)" error={errors.department}>
            <select
              aria-label="학과"
              className={inputCls}
              value={f.department}
              onChange={(e) => set('department', e.target.value)}
            >
              <option value="">선택해 주세요</option>
              {departments.map((d) => (
                <option key={d} value={d}>
                  {d}
                </option>
              ))}
            </select>
          </Field>
          <Field label="입학년도 (필수)" error={errors.admissionYear}>
            <input
              aria-label="입학년도"
              className={inputCls}
              inputMode="numeric"
              maxLength={4}
              placeholder={`예: ${YEAR}`}
              value={f.admissionYear}
              onChange={(e) => set('admissionYear', e.target.value)}
            />
          </Field>
          <Field label="나이 (선택)" error={errors.age}>
            <input
              aria-label="나이"
              className={inputCls}
              inputMode="numeric"
              maxLength={3}
              value={f.age}
              onChange={(e) => set('age', e.target.value)}
            />
          </Field>
          <Field label="성별 (선택)">
            <Chips
              label="성별"
              items={GENDERS.map(([id, label]) => ({ id, label }))}
              selected={f.gender ? [f.gender] : []}
              onToggle={(id) => set('gender', f.gender === id ? '' : (id as Gender))}
            />
          </Field>
        </div>
      )}

      {step === 2 && (
        <div className="space-y-4">
          <Field label="거주 형태 (필수)" error={errors.residence}>
            <Chips
              label="거주 형태"
              items={[
                { id: 'commute', label: '통학' },
                { id: 'dorm', label: '기숙사' },
              ]}
              selected={f.residence ? [f.residence] : []}
              onToggle={(id) => set('residence', id as 'commute' | 'dorm')}
            />
          </Field>
          {f.residence === 'commute' && (
            <Field label="통학 시간 (분, 0~180)" error={errors.commuteMinutes}>
              <input
                aria-label="통학 시간"
                className={inputCls}
                inputMode="numeric"
                maxLength={3}
                value={f.commuteMinutes}
                onChange={(e) => set('commuteMinutes', e.target.value)}
              />
            </Field>
          )}
        </div>
      )}

      {step === 3 && (
        <div className="space-y-4">
          <Field label="관심 분야 (1개 이상)" error={errors.interests}>
            <Chips
              label="관심 분야"
              items={options.interests}
              selected={f.interests}
              onToggle={(id) => set('interests', toggle(f.interests, id))}
            />
          </Field>
          <Field label="취미 (선택)">
            <Chips
              label="취미"
              items={options.hobbies}
              selected={f.hobbies}
              onToggle={(id) => set('hobbies', toggle(f.hobbies, id))}
            />
          </Field>
        </div>
      )}

      {step === 4 && (
        <div className="space-y-4">
          <Field label="목표 (선택)" error={errors.goals}>
            <Chips
              label="목표"
              items={options.goals}
              selected={f.goals}
              onToggle={(id) => set('goals', toggle(f.goals, id))}
            />
          </Field>
          <Field label="직접 입력 (선택, 100자 이내)" error={errors.goalText}>
            <textarea
              aria-label="목표 직접 입력"
              className={inputCls}
              rows={3}
              value={f.goalText}
              onChange={(e) => set('goalText', e.target.value)}
            />
            <span className="text-xs text-muted">{f.goalText.length}/100</span>
          </Field>
        </div>
      )}

      <div className="flex justify-between">
        <button
          type="button"
          className="rounded-lg border border-line px-4 py-2 disabled:opacity-40"
          disabled={step === 1 || busy}
          onClick={() => void go(step - 1)}
        >
          이전
        </button>
        {step < TOTAL_STEPS ? (
          <button
            type="button"
            className="rounded-lg bg-brand px-4 py-2 text-surface disabled:opacity-50"
            disabled={busy}
            onClick={next}
          >
            다음
          </button>
        ) : (
          <button
            type="button"
            className="rounded-lg bg-brand px-4 py-2 text-surface disabled:opacity-50"
            disabled={busy}
            onClick={finish}
          >
            완료
          </button>
        )}
      </div>
    </section>
  );
}
