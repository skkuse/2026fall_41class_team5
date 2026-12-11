import { describe, expect, it } from 'vitest';
import { demoBadgeText } from './DemoBadge';

describe('demo badge (PAGE-REVIEW C2)', () => {
  it('names the demo features instead of a count', () => {
    const t = demoBadgeText({
      chat: 'real',
      timetable: 'real',
      auth: 'fake',
      notification: 'fake',
    });
    expect(t?.label).toBe('시연용: 로그인·알림');
    expect(t?.detail).toContain('나머지 2개 기능은 실제 서버 데이터');
  });
  it('is hidden when nothing is fake', () => {
    expect(demoBadgeText({ chat: 'real' })).toBeNull();
  });
});
