// Beta: review evidence per section, alternative sections, and candidate comparison (pure helpers).
import type { TimetablePlan } from '../../lib/types';
import { DAY_LABEL, type Day } from './helpers';

export interface Mention {
  key: string;
  label: string;
  share: number;
  /** Reviews that mention it (null when the statistics carry only the share). */
  count?: number | null;
}
export interface Evidence {
  courseId: string;
  courseCode: string;
  section: string;
  courseName: string;
  professor: string | null;
  scope: 'same_professor' | 'other_professor' | 'none';
  own: {
    reviewCount: number;
    lowSample: boolean;
    semesters: string | null;
    meanRating: number | null;
    mentions: Mention[];
    /** Many 1-2 and many 4-5 star reviews. */
    split?: boolean;
    /** false = no review from 2025 on. */
    recent?: boolean | null;
  } | null;
  otherProfessors: { professor: string; reviewCount: number }[];
  times?: string;
}
export interface Alternative extends Evidence {
  times: string;
  fits: boolean;
  why: string | null;
}
export interface AlternativesResponse {
  current: Evidence & { times: string };
  alternatives: Alternative[];
}
export interface SwapResponse {
  plan: TimetablePlan;
  change: { from: Evidence & { times: string }; to: Evidence & { times: string } };
}

/** One line on what the reviews behind this section are. Missing reviews are never a low score. */
export function scopeText(ev: Evidence): string {
  if (ev.scope === 'same_professor' && ev.own) {
    const range = ev.own.semesters ? ` · ${ev.own.semesters}` : '';
    const low = ev.own.lowSample ? ' · 표본이 적어요' : '';
    return `같은 교수 후기 ${ev.own.reviewCount}개${range}${low}`;
  }
  if (ev.scope === 'other_professor') {
    const names = ev.otherProfessors.map((o) => `${o.professor} ${o.reviewCount}개`).join(', ');
    return `이 분반 후기는 없어요 · 다른 교수 후기(과목 참고): ${names}`;
  }
  return '후기 미확보 · 평가가 낮다는 뜻이 아니에요';
}

/** Short chip for lists: "후기 40" / "후기 3 · 표본 적음" / "다른 교수 후기" / "후기 미확보". */
export function scopeChip(ev: Pick<Evidence, 'scope' | 'own'>): string {
  if (ev.scope === 'same_professor' && ev.own)
    return `후기 ${ev.own.reviewCount}${ev.own.lowSample ? ' · 표본 적음' : ''}`;
  return ev.scope === 'other_professor' ? '다른 교수 후기' : '후기 미확보';
}

const WEEKDAYS: Day[] = ['MON', 'TUE', 'WED', 'THU', 'FRI'];

export interface CompareRow {
  index: number;
  timetableId: number;
  credits: number;
  days: string;
  freeDays: string;
  reviewed: string;
  diff: string;
}

/** Best candidate first, then at most `max - 1` that really differ from it (same course set = dropped). */
export function compareRows(plans: TimetablePlan[], max = 3): CompareRow[] {
  const key = (p: TimetablePlan) =>
    p.courses
      .map((c) => c.courseId)
      .sort()
      .join(',');
  const seen = new Set<string>();
  const kept = plans.filter((p) => !seen.has(key(p)) && (seen.add(key(p)), true)).slice(0, max);
  const first = kept[0];
  return kept.map((p, i) => {
    const used = new Set(p.courses.flatMap((c) => c.schedule.map((s) => s.day as Day)));
    const names = new Set(first.courses.map((c) => c.courseName));
    const added = p.courses.filter((c) => !names.has(c.courseName)).map((c) => c.courseName);
    return {
      index: plans.indexOf(p),
      timetableId: p.timetableId,
      credits: p.totalCredits,
      days: WEEKDAYS.filter((d) => used.has(d))
        .map((d) => DAY_LABEL[d])
        .join(''),
      freeDays:
        WEEKDAYS.filter((d) => !used.has(d))
          .map((d) => DAY_LABEL[d])
          .join('') || '없음',
      reviewed: `${p.courses.filter((c) => c.reviewSummary).length}/${p.courses.length}`,
      diff: i === 0 ? '추천' : added.length ? `+ ${added.join(', ')}` : '분반만 달라요',
    };
  });
}

/** "12건 중 7건" when the count is known, else the share; a mention is a word in reviews, not a verdict. */
export function mentionText(m: Mention, reviewCount: number): string {
  if (m.count !== undefined && m.count !== null)
    return `${m.label} ${reviewCount}건 중 ${m.count}건`;
  return `${m.label} ${Math.round(m.share * 100)}%`;
}

/** Notes that limit how far the reviews can be trusted for this section. */
export function evidenceCaveats(own: NonNullable<Evidence['own']>): string[] {
  const out: string[] = [];
  if (own.lowSample) out.push('후기가 5건 미만이라 참고만 해 주세요');
  if (own.split) out.push('별점이 1~2점과 4~5점으로 갈려요');
  if (own.recent === false) out.push('2025년 이후 학기 후기는 없어요');
  return out;
}

export type CourseKind = '본전공' | '2전공' | '타과' | '교양';

/** Which part of the timetable a course is: own major, another department (Ask Campus), or general education. */
export function courseKind(category: string, code: string): CourseKind {
  if (category.startsWith('2전공')) return '2전공';
  if (category.startsWith('타과')) return '타과';
  if (/^(GED|DAS)/.test(code) || !/^(전공|실험)/.test(category)) return '교양';
  return '본전공';
}

export interface TopicSemester {
  semester: string;
  mentioned: number;
  reviews: number;
  current: boolean;
}
export interface TopicEvidence {
  key: string;
  label: string;
  reviews: number;
  mentioned: number;
  status: 'evidence' | 'not_mentioned';
  facts: { key: string; label: string; count: number }[];
  bySemester: TopicSemester[];
}
export interface ReviewDetail {
  courseId: string;
  courseCode: string;
  section: string;
  courseName: string;
  professor: string | null;
  scope: 'same_professor' | 'other_professor' | 'none';
  otherProfessors: { professor: string; reviewCount: number }[];
  reviewCount: number;
  semesters: string | null;
  topics: TopicEvidence[];
  caveats: string[];
  excerptNote: string;
  syllabusNote: string;
}

/** One line per topic: never "없음" for a topic nobody mentioned. */
export function topicSummary(t: TopicEvidence): string {
  if (t.status === 'not_mentioned') return `${t.label}: 언급한 후기 없음 (없다는 뜻은 아니에요)`;
  const facts = t.facts.map((f) => `${f.label} ${f.count}건`).join(', ');
  return `${t.label}: 후기 ${t.reviews}건 중 ${t.mentioned}건 언급${facts ? ` (${facts})` : ''}`;
}

/** Ask Campus link that preselects the course, professor and section. */
export function askText(
  d: Pick<ReviewDetail, 'courseName' | 'courseCode' | 'section' | 'professor'>,
): string {
  return `${d.courseName}(${d.courseCode}-${d.section}${d.professor ? `, ${d.professor} 교수` : ''}) 강의평 알려줘`;
}

export function askLink(
  d: Pick<ReviewDetail, 'courseName' | 'courseCode' | 'section' | 'professor'>,
): string {
  const text = askText(d);
  // continue the conversation the plan came from when there is one (it keeps the plan and candidates for follow-ups)
  const last = typeof window === 'undefined' ? null : window.sessionStorage.getItem('cp-last-chat');
  return `/chat?course=${encodeURIComponent(text)}&raw=1${last ? `&s=${encodeURIComponent(last)}` : ''}`;
}

/** Days with at least one class (in-person attendance days) of a plan. */
export function attendanceDays(p: TimetablePlan): Day[] {
  const used = new Set(p.courses.flatMap((c) => c.schedule.map((s) => s.day as Day)));
  return WEEKDAYS.filter((d) => used.has(d));
}

/**
 * Commute lines for one candidate. The profile number is shown as entered ("입력한 통학시간 35분"): one-way or round trip
 * is unconfirmed, so no weekly total is ever built from it. The day difference is against the other candidates.
 */
export function commuteLines(
  plans: TimetablePlan[],
  index: number,
  minutes: number | null,
): string[] {
  const mine = attendanceDays(plans[index]).length;
  const lines = [];
  if (minutes != null) lines.push(`입력한 통학시간 ${minutes}분`);
  lines.push(`이 안은 등교 ${mine}일`);
  const others = plans.filter((_, i) => i !== index).map((p) => attendanceDays(p).length);
  if (others.length) {
    const most = Math.max(...others);
    const least = Math.min(...others);
    if (mine < most) lines.push(`다른 안보다 등교 ${most - mine}일 감소`);
    else if (mine > least) lines.push(`다른 안보다 등교 ${mine - least}일 증가`);
  }
  return lines;
}

/** Course ids that are not in every candidate (what actually differs between the candidates). */
export function changedCourseIds(plans: TimetablePlan[]): Set<string> {
  if (plans.length < 2) return new Set();
  const sets = plans.map((p) => new Set(p.courses.map((c) => c.courseId)));
  const all = new Set(sets.flatMap((x) => [...x]));
  return new Set([...all].filter((id) => !sets.every((x) => x.has(id))));
}

/** Per-day cards for a phone: day -> "과목 09:00~10:15" in time order. */
export function dayCards(
  blocks: { day: Day; start: number; end: number; courseName: string }[],
  clock: (m: number) => string,
): { day: Day; items: string[] }[] {
  return WEEKDAYS.map((day) => ({
    day,
    items: blocks
      .filter((b) => b.day === day)
      .sort((a, b) => a.start - b.start)
      .map((b) => `${b.courseName} ${clock(b.start)}~${clock(b.end)}`),
  })).filter((d) => d.items.length > 0);
}
