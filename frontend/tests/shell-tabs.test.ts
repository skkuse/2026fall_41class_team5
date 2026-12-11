import { describe, expect, it } from 'vitest';
import { tabs } from '../src/app/Shell';

describe('bottom tab bar (SDD 4.1.1)', () => {
  it('has the five tabs in order with Korean labels', () => {
    expect(tabs.map((t) => t.label)).toEqual(['홈', '가이드', '채팅', '활동', '시간표']);
  });

  it('keeps the official tab shape while beta is disabled', () => {
    expect(tabs).toHaveLength(5);
    expect(tabs.map((t) => t.to)).toEqual(['/', '/guide', '/chat', '/activities', '/timetable']);
    expect(tabs[0].end).toBe(true);
  });
});
