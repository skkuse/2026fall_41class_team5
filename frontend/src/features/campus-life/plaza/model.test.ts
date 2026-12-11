import { describe, expect, it } from 'vitest';
import {
  applicationErrorMessage,
  meetupAction,
  meetupBadges,
  timeRange,
  visibleSpaces,
  profileAvailability,
  type PlazaMeetup,
  type PlazaProfile,
} from './model';

describe('campus plaza model', () => {
  it('keeps the seven original activity spaces in a stable order', () => {
    expect(visibleSpaces.map((space) => space.id)).toEqual([
      'square',
      'cafeteria',
      'cafe',
      'library',
      'student-center',
      'global',
      'room',
    ]);
  });

  it('only exposes exchange availability from an explicit public opt-in', () => {
    const base: PlazaProfile = {
      userId: 'synthetic-1',
      nickname: '별빛',
      avatar: 'sun',
      interests: ['스터디'],
      visibility: 'public',
      exchangeOptIn: true,
    };
    expect(profileAvailability(base)).toBe('교류 열림');
    expect(profileAvailability({ ...base, visibility: 'private' })).toBe('상태 비공개');
    expect(profileAvailability({ ...base, exchangeOptIn: false })).toBe('상태 비공개');
  });

  it('maps application failures to distinct Korean messages', () => {
    expect(applicationErrorMessage('DUPLICATE_APPLICATION')).toContain('이미 신청');
    expect(applicationErrorMessage('CAPACITY_FULL')).toContain('정원');
    expect(applicationErrorMessage('PROFILE_REQUIRED')).toContain('프로필');
    expect(applicationErrorMessage('FORBIDDEN')).toContain('차단');
    expect(applicationErrorMessage('SELF_APPLICATION')).toContain('내가 만든');
    expect(applicationErrorMessage('EXPIRED')).toContain('지난');
    expect(applicationErrorMessage('CLOSED')).toContain('종료');
  });

  it('derives the meetup button from my application and the start time', () => {
    const base: PlazaMeetup = {
      meetupId: 'm1',
      ownerId: 'owner',
      title: '합성 밥약',
      date: '2026-12-12',
      time: '12:00',
      campus: '인문사회',
      capacity: 3,
      interestTags: [],
      exchange: false,
      status: 'open',
      isPast: false,
      myApplication: null,
    };
    const pending = { applicationId: 'a1', status: 'pending' as const };
    expect(meetupAction(base)).toEqual({ kind: 'apply', label: '신청' });
    expect(meetupAction({ ...base, myApplication: pending })).toMatchObject({
      kind: 'cancel',
      note: expect.stringContaining('신청함'),
    });
    expect(meetupAction({ ...base, isPast: true })).toMatchObject({ kind: 'none', label: '마감' });
    expect(meetupAction({ ...base, isPast: true, myApplication: pending })).toMatchObject({
      kind: 'none',
      label: '마감',
    });
    expect(
      meetupAction({ ...base, myApplication: { applicationId: 'a1', status: 'accepted' } }),
    ).toMatchObject({ kind: 'none', label: '참여 확정' });
    expect(
      meetupAction({ ...base, myApplication: { applicationId: 'a1', status: 'rejected' } }),
    ).toMatchObject({ kind: 'none', label: '참여 어려움' });
    // An older server without the new fields still offers the plain button.
    const legacy: PlazaMeetup = { ...base };
    delete legacy.isPast;
    delete legacy.myApplication;
    expect(meetupAction(legacy)).toEqual({ kind: 'apply', label: '신청' });
  });
});

describe('gongang meetups', () => {
  it('time range and badges from server flags only', () => {
    expect(timeRange('17:30', 60)).toBe('17:30~18:30');
    expect(timeRange('23:30', 60)).toBe('23:30~00:30');
    const m = { fitsMyFreeTime: true, sameClass: true, isMine: false } as PlazaMeetup;
    expect(meetupBadges(m)).toEqual(['내 공강', '같은 수업']);
    expect(meetupBadges({} as PlazaMeetup)).toEqual([]);
  });
});
