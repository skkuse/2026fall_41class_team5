import { describe, expect, it } from 'vitest';
import { isSyntheticSource, linkableUrls, syntheticLabel } from './syntheticSource';

describe('synthetic sources', () => {
  it('recognises the demo markers and nothing else', () => {
    expect(isSyntheticSource('synthetic')).toBe(true);
    expect(isSyntheticSource('catalog:synthetic-demo')).toBe(true);
    expect(isSyntheticSource('catalog:everytime_2026-2')).toBe(false); // the real 2026-2 catalog
    expect(isSyntheticSource('https://demo.skku.edu/notice/5501')).toBe(true);
    expect(isSyntheticSource('https://www.skku.edu/notice/5501')).toBe(false);
    expect(isSyntheticSource('https://demo.skku.edu.evil.example/x')).toBe(false);
    expect(isSyntheticSource('https://www.kosaf.go.kr')).toBe(false);
  });

  it('keeps citation positions when blanking synthetic addresses', () => {
    expect(linkableUrls(['https://demo.skku.edu/a', 'https://www.kosaf.go.kr'])).toEqual([
      '',
      'https://www.kosaf.go.kr',
    ]);
  });

  it('labels without pretending to be a school page', () => {
    expect(syntheticLabel('https://demo.skku.edu/notice/5501')).toContain('시연용 합성 출처');
    expect(syntheticLabel('synthetic')).toBe('시연용 합성 자료');
  });
});
