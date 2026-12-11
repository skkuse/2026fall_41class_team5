// Chat: the same review panel the timetable uses, opened in place (side panel on desktop, bottom sheet on a phone).
import { ReviewEvidencePanel } from '../timetable/ReviewEvidencePanel';
import type { SwapResponse } from '../timetable/reviewEvidence';

export interface SheetTarget {
  timetableId: number;
  courseId: string;
}

/** `/timetable?plans=12&course=8022092` (a link in a chat answer) -> the section to open, or null. */
export function parseCourseLink(href: string): SheetTarget | null {
  const q = href.split('?')[1];
  if (!href.startsWith('/timetable') || !q) return null;
  const params = new URLSearchParams(q);
  const plan = Number((params.get('plans') ?? '').split(',')[0]);
  const course = params.get('course');
  return Number.isInteger(plan) && plan > 0 && course
    ? { timetableId: plan, courseId: course }
    : null;
}

export function ReviewSheet({
  target,
  onClose,
  onSwapped,
  onAsk,
}: {
  target: SheetTarget;
  onClose: () => void;
  onSwapped: (result: SwapResponse) => void;
  onAsk: (text: string) => void;
}) {
  return (
    <div
      role="dialog"
      aria-modal="true"
      aria-label="강의평 근거"
      className="fixed inset-0 z-20 flex items-end bg-black/30 sm:items-stretch sm:justify-end"
      onClick={onClose}
    >
      <div
        className="max-h-[85vh] w-full overflow-y-auto rounded-t-2xl bg-surface p-5 shadow-xl sm:max-h-none sm:max-w-md sm:rounded-none sm:rounded-l-2xl"
        onClick={(e) => e.stopPropagation()}
      >
        <div className="flex items-center justify-between">
          <h3 className="text-lg font-semibold">강의평 근거</h3>
          <button type="button" className="min-h-11 px-2 text-muted" onClick={onClose}>
            닫기
          </button>
        </div>
        <ReviewEvidencePanel
          timetableId={target.timetableId}
          courseId={target.courseId}
          onSwapped={onSwapped}
          onAsk={(text) => {
            onAsk(text);
            onClose();
          }}
        />
      </div>
    </div>
  );
}
