import { describe, expect, it } from 'vitest';
import {
  activityApplyLink,
  channelParts,
  meetingFields,
  councilMeetingLink,
  councilDetails,
  openNow,
  recruitmentLabel,
} from './presentation';

describe('activity presentation', () => {
  it('never labels missing dates as rolling recruitment', () => {
    expect(recruitmentLabel(null, null, true)).toBe('모집 정보 확인 필요');
    expect(recruitmentLabel(null, null)).toBe('모집 정보 확인 필요');
    expect(recruitmentLabel(null, '2026-12-20', true)).toBe(
      '모집 정보 확인 필요 · 종료일 2026-12-20',
    );
    expect(recruitmentLabel('2026-12-10', null)).toBe('시작일 2026-12-10');
  });

  it('separates official channels from scheduling and recruitment metadata', () => {
    const fields = meetingFields(
      '동아리방 · 학생회관 03312\n활동 일정 · 수 18시\n공식 채널 · instagram @club\n홈페이지 · www.example.org\n모집 상태 · 확인 필요',
    );
    expect(fields.items).toEqual([
      ['동아리방', '학생회관 03312'],
      ['활동 일정', '수 18시'],
      ['공식 채널', 'instagram @club'],
      ['홈페이지', 'www.example.org'],
    ]);
    expect(fields.recruitmentNeedsCheck).toBe(true);
    expect(meetingFields('학생회관, 목요일 18시').items).toEqual([
      ['활동 안내', '학생회관, 목요일 18시'],
    ]);
  });

  it('only uses a real HTTP(S) applyUrl supplied by the response', () => {
    expect(activityApplyLink(null)).toBeNull();
    expect(activityApplyLink('javascript:alert(1)')).toBeNull();
    expect(activityApplyLink('https://example.com/form')).toBe('https://example.com/form');
  });
});

describe('club channels and status', () => {
  it('links only an Instagram handle', () => {
    expect(channelParts('instagram @skku_ul, youtube @ch')).toEqual([
      { text: 'instagram @skku_ul', href: 'https://www.instagram.com/skku_ul/' },
      { text: 'youtube @ch', href: null },
    ]);
  });
  it('open now only with confirmed dates', () => {
    const t = '2026-12-11';
    expect(openNow({ recruitStart: null, recruitEnd: null }, t)).toBe(false);
    expect(
      openNow({ recruitStart: '2026-12-01', recruitEnd: '2026-12-20', needsCheck: true }, t),
    ).toBe(false);
    expect(openNow({ recruitStart: '2026-12-01', recruitEnd: '2026-12-20' }, t)).toBe(true);
    expect(openNow({ recruitStart: '2026-12-01', recruitEnd: '2026-12-10' }, t)).toBe(false);
  });
});

it('reads council details without exposing recruitment fields', () => {
  const text =
    '학생회 · 제59대 총학생회 S:KNOW\n캠퍼스 · 자연과학캠퍼스\n주요 담당 업무 · 문화 기획 / 행사 운영\n모집 상태 · 확인 필요';
  expect(meetingFields(text, true).items).toEqual([
    ['학생회', '제59대 총학생회 S:KNOW'],
    ['캠퍼스', '자연과학캠퍼스'],
    ['주요 담당 업무', '문화 기획 / 행사 운영'],
  ]);
});

it('links council sources while preserving the Instagram verification note', () => {
  expect(
    councilMeetingLink(
      '공식 채널',
      '인스타그램 https://www.instagram.com/example (현 기수 계정 미확인)',
    ),
  ).toEqual({
    href: 'https://www.instagram.com/example',
    text: '인스타그램',
    note: '현 기수 계정 미확인',
  });
  expect(councilMeetingLink('출처', 'https://www.skku.edu/council')).toMatchObject({
    href: 'https://www.skku.edu/council',
  });
  expect(councilMeetingLink('홈페이지', 'javascript:alert(1)')).toBeNull();
});

it('groups the real council response into unique related links and a separate source', () => {
  const homepage = 'https://student.skku.edu/student/index.do';
  const instagram = 'https://www.instagram.com/skku_speak__hssc';
  const source = 'https://www.skku.edu/skku/campus/activities/council_01.do';
  const meeting = [
    '학생회 · 제59대 총학생회 S:KNOW',
    '주요 담당 업무 · 공문과 기록 보관 / 총학생회 예산 집행',
    `홈페이지 · ${homepage}`,
    `공식 채널 · 인스타그램 ${instagram} (현 기수 계정 미확인)`,
    `출처 · ${source}`,
  ].join('\r\n');
  const detail = councilDetails(
    `총학생회 사무를 총괄합니다.\n공문과 기록 보관\n공식 홈페이지: ${homepage}\n인스타그램 · ${instagram}\n공식 정보 출처 · ${source}`,
    meeting,
  );
  expect(detail.intro).toBe('총학생회 사무를 총괄합니다.');
  expect(detail.duties).toEqual(['공문과 기록 보관', '총학생회 예산 집행']);
  expect(detail.related).toEqual([
    { href: homepage, text: '공식 홈페이지', note: null },
    { href: instagram, text: '인스타그램', note: '현 기수 계정 미확인' },
  ]);
  expect(detail.source).toMatchObject({ href: source });
});

it('handles an Instagram URL with an adjacent verification note and omits empty fields', () => {
  expect(
    councilDetails(
      '홈페이지 ·',
      '인스타그램: https://instagram.com/example(현 기수 계정 미확인)\n출처 ·',
    ).related,
  ).toEqual([
    { href: 'https://instagram.com/example', text: '인스타그램', note: '현 기수 계정 미확인' },
  ]);
  expect(councilDetails('홈페이지 ·', '출처 ·')).toEqual({
    intro: '',
    council: undefined,
    duties: [],
    related: [],
    source: undefined,
  });
});
