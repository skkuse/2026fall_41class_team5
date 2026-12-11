export type Parsed<T> = { ok: true; value: T } | { ok: false; error: string };

export const formatCredits = (c: Record<string, number>): string =>
  Object.entries(c)
    .map(([k, v]) => `${k}: ${v}`)
    .join('\n');

export function parseCredits(text: string): Parsed<Record<string, number>> {
  const out: Record<string, number> = {};
  const lines = text.split('\n');
  for (const [i, raw] of lines.entries()) {
    const line = raw.trim();
    if (!line) continue;
    const m = /^(.+?)\s*:\s*(\d+)$/.exec(line);
    if (!m) return { ok: false, error: `${i + 1}번째 줄: "이름: 학점" 형식이어야 해요.` };
    out[m[1]] = Number(m[2]);
  }
  return { ok: true, value: out };
}

export const parseCourses = (text: string): string[] =>
  text
    .split(/[\s,]+/)
    .map((s) => s.trim())
    .filter(Boolean);

export const formatCourses = (codes: string[]): string => codes.join(', ');

export const formatRecommended = (r: Record<string, string[]>): string =>
  Object.entries(r)
    .map(([term, codes]) => `${term}: ${formatCourses(codes)}`)
    .join('\n');

export function parseRecommended(text: string): Parsed<Record<string, string[]>> {
  const out: Record<string, string[]> = {};
  for (const [i, raw] of text.split('\n').entries()) {
    const line = raw.trim();
    if (!line) continue;
    const m = /^(\d-\d)\s*:\s*(.*)$/.exec(line);
    if (!m) return { ok: false, error: `${i + 1}번째 줄: "1-1: 과목코드, …" 형식이어야 해요.` };
    out[m[1]] = parseCourses(m[2]);
  }
  return { ok: true, value: out };
}
