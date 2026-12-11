import { describe, expect, it } from 'vitest';
import { characterFor, footTransform, parseSpec, VECTOR } from './characters';
import { baseScale, inside, overlaps, place, view, type Rect } from './camera';
import { MAP_H, MAP_W, PLACES, searchPlaces } from './places';

describe('map preview geometry', () => {
  it('keeps every outline, label and ground point on the image', () => {
    for (const p of PLACES)
      for (const [x, y] of [...p.polygon, p.label, p.stand]) {
        expect(x >= 0 && x <= MAP_W && y >= 0 && y <= MAP_H).toBe(true);
      }
  });

  it('never puts feet inside a traced building outline', () => {
    const solid = PLACES.filter((p) => p.kind === '건물');
    for (const p of PLACES)
      for (const building of solid)
        expect([p.id, building.id, inside(p.stand, building.polygon)]).toEqual([
          p.id,
          building.id,
          false,
        ]);
  });

  it('has stable unique ids the server accepts, and a number only when matched', () => {
    expect(PLACES).toHaveLength(20);
    expect(new Set(PLACES.map((p) => p.id)).size).toBe(PLACES.length);
    for (const p of PLACES) {
      expect(p.id).toMatch(/^[A-Za-z0-9_-]{1,64}$/);
      expect(p.numbers.length > 0).toBe(p.match !== 'temp');
    }
    const numbers = PLACES.flatMap((p) => p.numbers);
    expect(new Set(numbers).size).toBe(numbers.length);
  });

  it('finds places by name, alias, number and temporary id', () => {
    expect(searchPlaces('학술정보관').map((p) => p.id)).toEqual(['nsc-48']);
    expect(searchPlaces('도서관').map((p) => p.id)).toEqual(['nsc-48']);
    expect(searchPlaces('4').map((p) => p.id)).toEqual(['nsc-04']);
    expect(searchPlaces('32').map((p) => p.id)).toEqual(['nsc-sci']);
    expect(searchPlaces('s-02').map((p) => p.id)).toEqual(['nsc-t-s02']);
    expect(searchPlaces('  ')).toEqual([]);
    expect(searchPlaces('없는건물')).toEqual([]);
  });

  it('shows the whole map without distortion at zoom 1', () => {
    const frame = { w: MAP_W / 2, h: MAP_H / 2 };
    const v = view({ cx: 0, cy: 0, zoom: 1 }, frame, baseScale(frame, 'contain'));
    expect(v).toMatchObject({ x: 0, y: 0, w: MAP_W, h: MAP_H, k: 0.5 });
  });

  it('stops panning at the map edge', () => {
    const frame = { w: 800, h: 450 };
    const v = view({ cx: 9999, cy: -9999, zoom: 2 }, frame, baseScale(frame, 'contain'));
    expect(v.x + v.w).toBeCloseTo(MAP_W);
    expect(v.y).toBe(0);
    expect(v.w / v.h).toBeCloseTo(frame.w / frame.h);
  });

  it('moves a label to a free spot or drops it', () => {
    const frame = { w: 200, h: 200 };
    const taken: Rect[] = [{ x: 50, y: 50, w: 60, h: 30 }];
    const clash = { x: 60, y: 60, w: 40, h: 20 };
    const free = { x: 60, y: 10, w: 40, h: 20 };
    expect(place([clash, free], taken, frame)).toEqual(free);
    expect(place([clash, free, { ...free, x: 190 }], taken, frame)).toBeNull();
    expect(overlaps(clash, free)).toBe(false);
  });
});

describe('replaceable characters', () => {
  it('keeps the vector avatar when there is no usable manifest entry', () => {
    expect(characterFor({})).toEqual(VECTOR);
    expect(parseSpec('nonsense')).toEqual(VECTOR);
    expect(parseSpec({ src: 'https://elsewhere.example/a.png' }).src).toBeUndefined();
  });

  it('takes art size, foot, shadow and bubble independently', () => {
    const manifest = {
      default: { src: '/characters/a.webp', box: [200, 300], foot: [90, 280] },
      outfits: {
        tee: { src: '/characters/tee.png', box: [50, 60], scale: 1.5, bubble: [0, -0.2] },
      },
    };
    const base = characterFor(manifest, { outfit: 'hoodie' });
    expect(base).toMatchObject({ src: '/characters/a.webp', foot: [90, 280], scale: 1 });
    expect(footTransform(base, 60)).toBe('scale(0.2) translate(-90 -280)');
    expect(characterFor(manifest, { outfit: 'tee' })).toMatchObject({
      foot: [25, 60],
      scale: 1.5,
      bubble: [0, -0.2],
    });
  });
});
