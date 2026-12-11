import { clockText, courseTone, DAY_LABEL, DAYS, type ClockBlock } from './helpers';

const DAY_START = 9 * 60;
const HOUR_PX = 64;

/** Week grid on a continuous clock from 09:00 (no 교시 rows): 75- and 50-minute classes sit at their real times. */
export function ClockGrid({
  blocks,
  onPick,
}: {
  blocks: ClockBlock[];
  onPick: (courseId: string) => void;
}) {
  const first = Math.min(DAY_START, ...blocks.map((b) => Math.floor(b.start / 60) * 60));
  const last = Math.max(18 * 60, ...blocks.map((b) => b.end));
  const hours = Array.from({ length: Math.ceil((last - first) / 60) }, (_, i) => first / 60 + i);
  const height = hours.length * HOUR_PX;
  return (
    <div className="mt-2 overflow-x-auto">
      <div className="grid min-w-[22rem] grid-cols-[2.75rem_repeat(5,minmax(0,1fr))] border-l border-t border-line text-xs sm:min-w-[720px] sm:grid-cols-[4.5rem_repeat(5,minmax(8rem,1fr))]">
        <div className="border-b border-r border-line bg-surface-alt p-1 text-[10px] text-muted sm:p-2">
          시간
        </div>
        {DAYS.map((day) => (
          <div
            key={day}
            className="border-b border-r border-line bg-surface-alt p-1 text-center text-[10px] font-semibold sm:p-2 sm:text-xs"
          >
            <span className="sm:hidden">{DAY_LABEL[day]}</span>
            <span className="hidden sm:inline">{DAY_LABEL[day]}요일</span>
          </div>
        ))}
        <div className="relative border-b border-r border-line bg-surface-alt" style={{ height }}>
          {hours.map((hour, i) => (
            <span
              key={hour}
              className="absolute left-1 text-[10px] text-muted sm:text-xs"
              style={{ top: i * HOUR_PX + 2 }}
            >
              {String(hour).padStart(2, '0')}:00
            </span>
          ))}
        </div>
        {DAYS.map((day) => (
          <div
            key={day}
            className="relative border-b border-r border-line bg-surface"
            style={{ height }}
          >
            {hours.map((hour, i) => (
              <div
                key={hour}
                className="absolute inset-x-0 border-t border-line/60"
                style={{ top: i * HOUR_PX }}
              />
            ))}
            {blocks
              .filter((b) => b.day === day)
              .map((b, i) => (
                <button
                  key={`${b.courseId}-${b.start}-${b.end}-${i}`}
                  type="button"
                  onClick={() => onPick(b.courseId)}
                  className={`absolute inset-x-0.5 overflow-hidden rounded p-1 text-left leading-tight sm:p-2 ${courseTone(b.courseId)}`}
                  style={{
                    top: ((b.start - first) / 60) * HOUR_PX,
                    height: Math.max(((b.end - b.start) / 60) * HOUR_PX, 28),
                  }}
                >
                  <strong className="block break-keep">{b.courseName}</strong>
                  <span className="mt-0.5 block text-muted">
                    {clockText(b.start)}~{clockText(b.end)}
                  </span>
                </button>
              ))}
          </div>
        ))}
      </div>
    </div>
  );
}
