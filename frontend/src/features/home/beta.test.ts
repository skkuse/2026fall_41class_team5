import { createElement } from 'react';
import { renderToStaticMarkup } from 'react-dom/server';
import { MemoryRouter } from 'react-router-dom';
import { describe, expect, it, vi } from 'vitest';
import BetaHome, { classesEmptyText } from './BetaHome';

// The campus-life home is the default screen, so it has to keep the pin -> notification entry point.
const card = {
  briefingId: 1,
  title: '장학 신청',
  summary: '요약',
  reason: '마감 D-2 · 내 대상 | synthetic',
  sourceUrl: null,
  dday: 2,
  deadlineCertain: true,
  isPinned: false,
};
vi.mock('../../lib/useApi', () => ({
  useApi: (path: string) => ({
    data:
      path === '/briefings/today'
        ? {
            briefings: [1, 2, 3, 4, 5].map((n) => ({
              ...card,
              briefingId: n,
              title: `공지 ${n}`,
              isPinned: n === 5,
            })),
            isStale: false,
          }
        : path === '/events/today'
          ? { events: [] }
          : null,
    error: null,
    loading: false,
    reload: () => {},
  }),
}));
vi.mock('../campus-life/art', () => ({ CampusIllustration: () => null, Mascot: () => null }));

describe('campus life home', () => {
  it('shows briefing cards with a pin toggle', () => {
    const html = renderToStaticMarkup(createElement(MemoryRouter, null, createElement(BetaHome)));
    expect(html).toContain('놓치지 말 공지');
    expect(html).toMatch(/aria-label="고정" aria-pressed="false"/);
    // three cards, the pinned one first, the rest behind a button
    expect(html.match(/aria-label="고정( 해제)?"/g)).toHaveLength(3);
    expect(html.indexOf('공지 5')).toBeLessThan(html.indexOf('공지 1'));
    expect(html).not.toContain('공지 3');
    expect(html).toContain('2개 더 보기');
    expect(html).toContain('iCampus 일정 가져오기');
    // #18: the home says which timetable it shows
    expect(html).toContain('자동 설계로 저장한 시간표는 홈에 나오지 않아요');
  });

  it('explains an empty day by whether courses were added (#18)', () => {
    expect(classesEmptyText(0)).toBe('시간표에 담은 강의가 아직 없어요.');
    expect(classesEmptyText(2)).toBe('오늘은 수업이 없어요. 담은 강의 2개는 다른 요일에 있어요.');
    expect(classesEmptyText(null)).toBe('오늘 담아 둔 수업이 없어요.');
  });
});
