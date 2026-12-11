import { createElement } from 'react';
import { renderToStaticMarkup } from 'react-dom/server';
import { afterEach, describe, expect, it, vi } from 'vitest';
import Page from './index';

// Before generating, the screen cannot know whether the catalog is real or synthetic.
vi.mock('../../lib/useApi', () => ({
  useApi: () => ({ data: null, error: null, loading: false, reload: () => {} }),
}));
vi.mock('./beta/BetaPage', () => ({ default: () => null }));

afterEach(() => vi.unstubAllEnvs());

describe('planner notice before generating', () => {
  const render = () => {
    vi.stubEnv('VITE_CP_BETA', '');
    return renderToStaticMarkup(createElement(Page));
  };

  it('says the 2027-1 plan is a forecast', () => {
    expect(render()).toContain('2027년 1학기 시간표는 예상안');
    expect(render()).toContain('수강신청 시스템에서 확인');
  });

  it('does not claim which catalog is loaded', () => {
    expect(render()).not.toContain('카탈로그가 2026년 2학기 자료');
    expect(render()).not.toContain('과거 학기');
  });
});
