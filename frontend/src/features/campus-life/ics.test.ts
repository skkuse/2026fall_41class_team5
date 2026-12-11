import { describe, expect, it } from 'vitest';
import { importMessage } from './IcsImport';

describe('ics import message', () => {
  it('mentions removals and repeating events only when there are any', () => {
    expect(importMessage({ imported: 3, removed: 0, recurring: 0 })).toBe('3개 일정을 가져왔어요.');
    expect(importMessage({ imported: 2, removed: 1, recurring: 4 })).toBe(
      '2개 일정을 가져왔어요. 취소된 1개는 지웠어요. 반복 일정 4개는 첫 번째 날짜만 가져왔어요.',
    );
  });
});
