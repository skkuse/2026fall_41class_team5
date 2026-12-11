export type PlazaProfile = {
  userId: string;
  nickname: string;
  avatar: string;
  interests: string[];
  visibility: 'private' | 'public';
  exchangeOptIn: boolean;
};

export type PlazaMeetup = {
  meetupId: string;
  ownerId: string;
  title: string;
  date: string;
  time: string;
  campus: string;
  capacity: number;
  interestTags: string[];
  exchange: boolean;
  status: string;
  /** The meetup has started (Korean time); applying is refused. */
  isPast?: boolean;
  /** My own application, kept by the server so a reload shows the same state. */
  myApplication?: MeetupApplication | null;
  kind?: 'meal' | 'study' | 'hangout';
  place?: string;
  durationMinutes?: number;
  courseCode?: string | null;
  courseName?: string | null;
  acceptedCount?: number;
  /** Computed by the server from MY timetable only; nobody's classes are sent. */
  fitsMyFreeTime?: boolean;
  sameClass?: boolean;
  isMine?: boolean;
  inCalendar?: boolean;
};

export const KIND_LABEL = { meal: '밥약', study: '스터디', hangout: '공강 모임' } as const;

/** "17:30~18:30" from the start time and length. */
export function timeRange(time: string, minutes = 60): string {
  const [h, m] = time.split(':').map(Number);
  const end = h * 60 + m + minutes;
  const pad = (n: number) => String(n).padStart(2, '0');
  return `${time}~${pad(Math.floor(end / 60) % 24)}:${pad(end % 60)}`;
}

/** Badges for a row: only what the server said about me. */
export function meetupBadges(m: PlazaMeetup): string[] {
  return [
    ...(m.fitsMyFreeTime ? ['내 공강'] : []),
    ...(m.sameClass ? ['같은 수업'] : []),
    ...(m.isMine ? ['내가 연 모임'] : []),
  ];
}

export type MeetupApplication = {
  applicationId: string;
  status: 'pending' | 'accepted' | 'rejected';
};

export type MeetupAction =
  | { kind: 'apply'; label: string }
  | { kind: 'cancel'; label: string; note: string }
  | { kind: 'none'; label: string; note: string };

/** What the meetup row offers, from the server's state only. */
export function meetupAction(meetup: PlazaMeetup): MeetupAction {
  const mine = meetup.myApplication;
  if (meetup.isMine)
    return { kind: 'none', label: '내 모임', note: '신청 관리는 위의 내가 연 모임에서 해요.' };
  if (mine?.status === 'accepted')
    return { kind: 'none', label: '참여 확정', note: '모임장이 신청을 수락했어요.' };
  if (mine?.status === 'rejected')
    return { kind: 'none', label: '참여 어려움', note: '이번 모임에는 함께하기 어렵대요.' };
  if (meetup.isPast)
    return {
      kind: 'none',
      label: '마감',
      note: mine ? '신청했지만 시작 시간이 지났어요.' : '시작 시간이 지나 신청할 수 없어요.',
    };
  if (mine)
    return { kind: 'cancel', label: '신청 취소', note: '신청함 · 모임장 확인을 기다리는 중' };
  return { kind: 'apply', label: '신청' };
}

export const applicationFailureMessage: Record<string, string> = {
  DUPLICATE_APPLICATION: '이미 신청한 밥약이에요.',
  CAPACITY_FULL: '정원이 꽉 찬 밥약이에요.',
  PROFILE_REQUIRED: '밥약 프로필을 먼저 설정해 주세요.',
  FORBIDDEN: '차단한 사용자와는 밥약을 진행할 수 없어요.',
  SELF_APPLICATION: '내가 만든 밥약에는 신청할 수 없어요.',
  EXPIRED: '지난 밥약에는 신청할 수 없어요.',
  CLOSED: '모집이 종료된 밥약이에요.',
  CANCELLED: '모임장이 취소한 모임이에요.',
};

export function applicationErrorMessage(code: string): string {
  return applicationFailureMessage[code] ?? '신청을 처리하지 못했어요. 잠시 후 다시 시도해 주세요.';
}

export const visibleSpaces = [
  { id: 'square', label: '광장', activity: '공개 밋업 둘러보기', emoji: '✦' },
  { id: 'cafeteria', label: '학생식당', activity: '밥약 만들기', emoji: '🍚' },
  { id: 'cafe', label: '카페', activity: '조용한 주제 밋업', emoji: '☕' },
  { id: 'library', label: '도서관', activity: '스터디 찾기', emoji: '▤' },
  { id: 'student-center', label: '학생회관', activity: '학생 활동 보기', emoji: '◇' },
  { id: 'global', label: '국제교류', activity: '언어 교류 찾기', emoji: '◎' },
  { id: 'room', label: '나의 방', activity: '공개 범위 관리', emoji: '⌂' },
] as const;

export function profileAvailability(profile: PlazaProfile): string {
  return profile.visibility === 'public' && profile.exchangeOptIn ? '교류 열림' : '상태 비공개';
}
