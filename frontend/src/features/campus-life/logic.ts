export type HomeEvent = {
  eventId: string;
  eventType: string;
  title: string;
  description: string;
  startAt: string;
  dueAt: string | null;
  status: string;
  source: string;
  provenance: string;
  priority: string;
};

const STATUS_LABELS: Record<string, string> = {
  past: '지난 일정',
  overdue: '지난 일정',
  due_today: '오늘 마감',
  upcoming: '다가오는 일정',
  complete: '완료',
};

export function eventStatusLabel(status: string): string {
  return STATUS_LABELS[status] ?? '날짜 확인 필요';
}

export function orderHomeEvents(events: HomeEvent[]): HomeEvent[] {
  return [...events].sort((a, b) => {
    const aComplete = a.status === 'complete';
    const bComplete = b.status === 'complete';
    if (aComplete !== bComplete) return aComplete ? 1 : -1;
    const aDate = a.dueAt ?? a.startAt;
    const bDate = b.dueAt ?? b.startAt;
    return aDate.localeCompare(bDate) || a.source.localeCompare(b.source);
  });
}

export function canSubmitPersonalEvent(title: string, startAt: string): boolean {
  return title.trim().length > 0 && startAt.length > 0;
}

export const eventTypeLabel: Record<string, string> = {
  assignment_due: '과제',
  exam: '시험',
  academic_calendar: '학사 일정',
  timetable: '수업',
  personal: '개인 일정',
};
