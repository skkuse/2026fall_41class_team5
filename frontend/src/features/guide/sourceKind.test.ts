import { describe, expect, it } from 'vitest';
import { linkableUrls, sourceKind } from './syntheticSource';

describe('sourceKind', () => {
  it('separates web, in-app, demo and internal sources', () => {
    expect(sourceKind('https://www.skku.edu/a')).toEqual({
      t: 'web',
      href: 'https://www.skku.edu/a',
    });
    expect(sourceKind('app:/timetable')).toEqual({ t: 'app', href: '/timetable' });
    expect(sourceKind('app://evil')).toEqual({ t: 'internal', label: '내부 자료' });
    expect(sourceKind('catalog:synthetic-demo')).toEqual({ t: 'synthetic' });
    expect(sourceKind('catalog:everytime_2026-2')).toEqual({
      t: 'internal',
      label: '2026-2 강의 카탈로그',
    });
    expect(sourceKind('rules:timetable-solver')).toEqual({ t: 'internal', label: '규칙 코드' });
    expect(sourceKind('real:everytime_2026-2')).toEqual({ t: 'internal', label: '실제 데이터' });
    expect(sourceKind('javascript:alert(1)')).toEqual({ t: 'internal', label: '내부 자료' });
  });
  it('never turns a non-web source into a citation link', () => {
    expect(linkableUrls(['https://www.skku.edu/a', 'rules:x', 'app:/t'])).toEqual([
      'https://www.skku.edu/a',
      '',
      '',
    ]);
  });
});
