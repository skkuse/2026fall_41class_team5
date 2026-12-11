import type { Health } from '../lib/types';
import { useApi } from '../lib/useApi';

const FEATURE_LABEL: Record<string, string> = {
  profile: '프로필',
  briefing: '홈 공지',
  guide: '가이드',
  chat: 'Ask Campus',
  activity: '활동',
  timetable: '시간표',
  auth: '로그인',
  notification: '알림',
  admin: '관리자',
};

/** Badge text that names the features running on demo (fake) data instead of a bare "3/9" count (PAGE-REVIEW C2). */
export function demoBadgeText(
  modes: Record<string, string>,
): { label: string; detail: string } | null {
  const fake = Object.entries(modes)
    .filter(([, m]) => m === 'fake')
    .map(([f]) => FEATURE_LABEL[f] ?? f);
  if (fake.length === 0) return null;
  const real = Object.keys(modes).length - fake.length;
  return {
    label: `시연용: ${fake.join('·')}`,
    detail: `${fake.join('·')} 기능은 시연용 가짜 데이터로 동작해요. 나머지 ${real}개 기능은 실제 서버 데이터를 써요.`,
  };
}

/** Shows which features still run on Fakes so nobody mistakes demo data for real data. */
export function DemoBadge() {
  const { data } = useApi<Health>('/health');
  if (!data) return null;
  const text = demoBadgeText(data.modes);
  if (!text) return null;
  return (
    <span
      title={text.detail}
      aria-label={text.detail}
      className="rounded-full bg-brand-soft px-3 py-1 text-xs text-accent"
    >
      {text.label}
    </span>
  );
}
