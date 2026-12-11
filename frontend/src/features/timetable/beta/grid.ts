export type Time = { day: string; start: string; end: string };

export const WEEKDAYS = ['월', '화', '수', '목', '금'];
export const minutes = (hhmm: string) => {
  const [h, m] = hhmm.split(':').map(Number);
  return h * 60 + m;
};

/** Courses in `others` that share clock time with `times` on the same day. Server re-checks on add. */
export function conflicts<T extends { times: Time[] }>(times: Time[], others: T[]): T[] {
  return others.filter((other) =>
    other.times.some((y) =>
      times.some(
        (x) =>
          x.day === y.day && minutes(x.start) < minutes(y.end) && minutes(y.start) < minutes(x.end),
      ),
    ),
  );
}
