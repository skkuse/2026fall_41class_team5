import type { components } from '../../lib/api-types.gen';

type S = components['schemas'];
export type ExtractRow = S['ExtractRow'];
export type ExtractResponse = S['ExtractResponse'];
export type CompletedCourseIn = S['CompletedCourseIn'];
export type Source = CompletedCourseIn['source'];

/** SDD GlsGuide: where the GLS course list PDF comes from (wording kept in one place). */
export const GLS_STEPS = [
  '킹고ID로 GLS에 로그인',
  '학적/개인영역 → 졸업자가진단 → 졸업요건충족현황조회',
  "'수강/취득 과목 출력'을 눌러 PDF로 저장",
];

/** Save is allowed only when there is something to save and no row still needs checking (SRS 예외). */
export const canSave = (rows: ExtractRow[]): boolean =>
  rows.length > 0 && rows.every((r) => !r.needsCheck);

export const toSaveRows = (rows: ExtractRow[], source: Source): CompletedCourseIn[] =>
  rows.map((r) => ({
    courseCode: r.courseCode,
    courseName: r.courseName,
    credits: r.credits,
    category: r.category,
    area: r.area,
    semester: r.semester,
    source,
  }));

/** Notices shown above the extracted table (SDD 5.2.1 TranscriptService messages). */
export function extractNotices(res: ExtractResponse): string[] {
  const out: string[] = [];
  if (res.rows.length === 0)
    out.push('과목을 찾지 못했어요. 텍스트로 붙여넣거나 검색해서 추가해 주세요.');
  if (res.inProgressCount > 0)
    out.push(`이번 학기에 수강 중인 ${res.inProgressCount}과목은 이수 내역에서 제외했어요.`);
  if (res.creditsMatch === false)
    out.push('일부 과목을 읽지 못했을 수 있어요. 학점 합계가 PDF와 달라요. 확인해 주세요.');
  if (res.needsCheckCount > 0)
    out.push(
      `과목 목록에 없는 ${res.needsCheckCount}과목은 '확인 필요'예요. 맞으면 '맞아요', 아니면 삭제해 주세요.`,
    );
  return out;
}

export const confirmRow = (rows: ExtractRow[], index: number): ExtractRow[] =>
  rows.map((r, i) => (i === index ? { ...r, needsCheck: false } : r));

export const removeRow = (rows: ExtractRow[], index: number): ExtractRow[] =>
  rows.filter((_, i) => i !== index);

export const totalCredits = (rows: Array<{ credits: number }>): number =>
  rows.reduce((sum, r) => sum + r.credits, 0);

export const confirmAll = (rows: ExtractRow[]): ExtractRow[] =>
  rows.map((r) => (r.needsCheck ? { ...r, needsCheck: false } : r));
