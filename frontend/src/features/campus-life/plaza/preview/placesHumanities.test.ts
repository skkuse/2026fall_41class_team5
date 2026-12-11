import { describe, expect, it } from 'vitest';
import { MAP_H, MAP_W, searchPlaces } from './places';
import { HUMANITIES_PLACES } from './placesHumanities';

describe('humanities places', () => {
  it('has unique ids that cannot collide with the natural campus', () => {
    const ids = HUMANITIES_PLACES.map((p) => p.id);
    expect(new Set(ids).size).toBe(ids.length);
    expect(ids.every((id) => id.startsWith('hss-'))).toBe(true);
  });

  it('keeps every outline and standing point inside the picture', () => {
    for (const p of HUMANITIES_PLACES) {
      for (const [x, y] of [...p.polygon, p.stand]) {
        expect(x).toBeGreaterThan(0);
        expect(x).toBeLessThan(MAP_W);
        expect(y).toBeGreaterThan(0);
        expect(y).toBeLessThan(MAP_H);
      }
      expect(p.match).toBe('temp');
    }
  });

  it('is searchable by name and alias within its own list', () => {
    expect(searchPlaces('운동장', HUMANITIES_PLACES).map((p) => p.id)).toContain('hss-field');
    expect(searchPlaces('시계탑', HUMANITIES_PLACES)).toHaveLength(1);
  });
});
