import { createElement } from 'react';
import { renderToStaticMarkup } from 'react-dom/server';
import { afterEach, describe, expect, it, vi } from 'vitest';
import Home from './index';

// The official home (CP_BETA off) must keep its notice controls when beta code is merged around it.
const card = {
  briefingId: 1,
  title: '장학 신청',
  summary: '요약',
  reason: '마감 D-2 · 내 대상 | real:src_a | 게시 2026-12-01',
  sourceUrl: 'https://example.com/notice/1',
  dday: 2,
  deadlineCertain: true,
  isPinned: false,
};
let data: unknown;
vi.mock('../../lib/useApi', () => ({
  useApi: () => ({ data, error: null, loading: false, reload: () => {} }),
}));
vi.mock('./BetaHome', () => ({ default: () => null }));

const render = (overrides: object = {}, isStale = false) => {
  vi.stubEnv('VITE_CP_BETA', '');
  data = { briefings: [{ ...card, ...overrides }], isStale };
  return renderToStaticMarkup(createElement(Home));
};

afterEach(() => vi.unstubAllEnvs());

describe('official home', () => {
  it('offers the pin toggle with its current state', () => {
    expect(render()).toMatch(/aria-label="고정" aria-pressed="false"/);
    expect(render({ isPinned: true })).toMatch(/aria-label="고정 해제" aria-pressed="true"/);
  });

  it('badges real and synthetic notices', () => {
    expect(render()).toContain('>실제 공지</span>');
    expect(render({ reason: '내 대상 | synthetic' })).toContain('>데모</span>');
  });

  it('links the original only for real notices', () => {
    expect(render()).toMatch(/href="https:\/\/example\.com\/notice\/1"[^>]*>원문 보기/);
    expect(render({ reason: '내 대상 | synthetic' })).not.toContain('원문 보기');
  });

  it('shows and emphasises a near D-day', () => {
    expect(render()).toMatch(/aria-label="마감 D-2" class="font-semibold text-danger">D-2<\/span>/);
    expect(render({ dday: 9 })).toMatch(/aria-label="마감 D-9" class="">D-9<\/span>/);
  });

  it('warns about an uncertain deadline and stale data', () => {
    const uncertain = render({ deadline: '2026-12-09', dday: null, deadlineCertain: false });
    expect(uncertain).toMatch(
      /aria-label="마감일 확인 필요" class="">마감일은 원문을 확인하세요<\/span>/,
    );
    expect(render({}, true)).toContain('최신 공지를 불러오지 못해');
  });

  it('shows nothing about the deadline when a notice has none (issue #1)', () => {
    const none = render({ deadline: null, dday: null, deadlineCertain: false });
    expect(none).toMatch(/aria-label="마감일 없음" class=""><\/span>/);
    expect(none).not.toContain('마감일은 원문을 확인하세요');
  });
});
