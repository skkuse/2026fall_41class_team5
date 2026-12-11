/** Source label + dates travel after ' | ' in BriefingCard.reason until the contract has fields (docs/worklogs/p2/contract-request.md). */
export type SourceKind = 'real' | 'synthetic' | 'none';

export interface ParsedReason {
  kind: SourceKind;
  label: string;
  reason: string;
  dates: string[];
}

export function parseReason(raw: string): ParsedReason {
  const [reason, ...rest] = raw.split(' | ');
  const tag = rest.find((p) => p === 'synthetic' || p.startsWith('real:'));
  if (!tag) return { kind: 'none', label: '', reason: raw, dates: [] };
  const dates = rest.filter((p) => /^(게시|수집|갱신) /.test(p));
  return tag === 'synthetic'
    ? { kind: 'synthetic', label: '', reason, dates }
    : { kind: 'real', label: tag.slice(5), reason, dates };
}

const EVENT_SOURCE_LABELS: Record<string, string> = {
  synthetic: '합성 데모',
  user_created: '직접 입력',
  user_imported: '가져온 파일',
  user_selected: '내 시간표',
};
// Never fall back to "official": an unknown provenance is unverified.
export const sourceLabel = (event: { provenance: string }) =>
  EVENT_SOURCE_LABELS[event.provenance] ?? '출처 확인 필요';
