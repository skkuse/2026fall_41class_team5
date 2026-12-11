export const OFFSETS = ['D-7', 'D-3', 'D-1'] as const;
export type Offset = (typeof OFFSETS)[number];

/** Toggle an alert offset; keeps canonical order and never empties the list (API needs >= 1). */
export function toggleOffset(current: readonly Offset[], offset: Offset): Offset[] {
  const next = current.includes(offset)
    ? current.filter((o) => o !== offset)
    : [...current, offset];
  if (next.length === 0) return [...current];
  return OFFSETS.filter((o) => next.includes(o));
}

export function formatSentAt(iso: string): string {
  const d = new Date(iso);
  if (Number.isNaN(d.getTime())) return iso;
  return `${d.getMonth() + 1}월 ${d.getDate()}일 ${String(d.getHours()).padStart(2, '0')}:${String(d.getMinutes()).padStart(2, '0')}`;
}
