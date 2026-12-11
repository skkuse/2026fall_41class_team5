// Demo corpus and guide cards cite made-up addresses. They must read as demo material, never as links
// that look like real school pages.
// `catalog:everytime_2026-2` is the real 2026-2 catalog the agent cites; only `catalog:synthetic…` is demo data.
export const isSyntheticSource = (url: string) =>
  url === 'synthetic' ||
  url.startsWith('catalog:synthetic') ||
  /^https?:\/\/demo\.skku\.edu(\/|$)/.test(url);

/** Same list with synthetic entries blanked, so [n] citations stay aligned but render as plain text. */
export const linkableUrls = (urls: string[]) =>
  urls.map((u) => (isSyntheticSource(u) || !/^https?:\/\//i.test(u) ? '' : u));

export const syntheticLabel = (url: string) =>
  url === 'synthetic' || url.startsWith('catalog:synthetic')
    ? '시연용 합성 자료'
    : `시연용 합성 출처 (${url.replace(/^https?:\/\/demo\.skku\.edu/, '') || '/'})`;

/** How a chat source is shown: a web link, an in-app page, demo material, or internal data without a link. */
export type SourceKind =
  | { t: 'web'; href: string }
  | { t: 'app'; href: string }
  | { t: 'synthetic' }
  | { t: 'internal'; label: string };

const INTERNAL: [string, string][] = [
  ['catalog:', '2026-2 강의 카탈로그'],
  ['rules:', '규칙 코드'],
  ['real:', '실제 데이터'],
  ['book:', '원본 비공개 자료'],
  ['data:', '내부 데이터'],
];

export function sourceKind(url: string): SourceKind {
  if (isSyntheticSource(url)) return { t: 'synthetic' };
  if (/^https?:\/\//i.test(url)) return { t: 'web', href: url };
  const app = /^app:(\/(?!\/)[^\s]*)$/.exec(url);
  if (app) return { t: 'app', href: app[1] };
  const hit = INTERNAL.find(([prefix]) => url.startsWith(prefix));
  return { t: 'internal', label: hit ? hit[1] : '내부 자료' };
}
