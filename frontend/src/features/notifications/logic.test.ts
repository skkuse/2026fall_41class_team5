import { describe, expect, it } from 'vitest';
import { OFFSETS, toggleOffset } from './logic';

describe('toggleOffset', () => {
  it('adds in canonical order', () => {
    expect(toggleOffset(['D-1'], 'D-7')).toEqual(['D-7', 'D-1']);
    expect(toggleOffset(['D-7', 'D-1'], 'D-3')).toEqual(['D-7', 'D-3', 'D-1']);
  });
  it('removes an offset', () => {
    expect(toggleOffset(['D-3', 'D-1'], 'D-3')).toEqual(['D-1']);
  });
  it('never leaves the list empty (API requires at least one)', () => {
    expect(toggleOffset(['D-1'], 'D-1')).toEqual(['D-1']);
  });
  it('exposes the three SRS/SDD offsets', () => {
    expect(OFFSETS).toEqual(['D-7', 'D-3', 'D-1']);
  });
});
