import { describe, expect, it } from 'vitest';
import { sourceLabel } from '../src/features/home';

describe('home source labels', () => {
  it('never calls user or unknown data official', () => {
    expect(sourceLabel({ provenance: 'user_created' })).toBe('직접 입력');
    expect(sourceLabel({ provenance: 'user_imported' })).toBe('가져온 파일');
    expect(sourceLabel({ provenance: 'synthetic' })).toBe('합성 데모');
    expect(sourceLabel({ provenance: 'something-else' })).toBe('출처 확인 필요');
  });
});
