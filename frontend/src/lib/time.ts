// KST ISO strings: the server compares `changedAt` lexicographically, so always emit +09:00.
export function kstIso(date: Date = new Date()): string {
  const shifted = new Date(date.getTime() + 9 * 3600_000);
  return shifted.toISOString().replace(/\.\d{3}Z$/, '+09:00');
}

export const DAY_MS = 86_400_000;

/** True when `iso` is within the last `days` days of `now` (used for the "업데이트됨" badge). */
export function isWithinDays(iso: string, days: number, now: Date = new Date()): boolean {
  const t = Date.parse(iso);
  if (Number.isNaN(t)) return false;
  const age = now.getTime() - t;
  return age >= 0 && age <= days * DAY_MS;
}
