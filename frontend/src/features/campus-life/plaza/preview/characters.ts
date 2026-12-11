// How a figure is drawn on the map. Real character art can replace the vector avatar by adding
// public/characters/manifest.json; no code change is needed (see docs/reports/CAMPUS-WORLD-V3.md).
import type { AvatarConfig } from '../../avatar/AvatarRenderer';

export type CharacterSpec = {
  /** Transparent PNG/WebP. Without it the built-in vector avatar is drawn. */
  src?: string;
  /** Pixel size of the art. */
  box: [number, number];
  /** Pixel in the art where the feet touch the ground. */
  foot: [number, number];
  /** Size relative to the standard figure height. */
  scale: number;
  /** Contact shadow, as fractions of the figure height. */
  shadow: { rx: number; ry: number; dx: number; dy: number };
  /** Speech bubble offset, as fractions of the figure height. */
  bubble: [number, number];
};

export type Manifest = { default?: unknown; outfits?: Record<string, unknown> };

export const VECTOR: CharacterSpec = {
  box: [100, 120],
  foot: [50, 118],
  scale: 1,
  shadow: { rx: 0.42, ry: 0.14, dx: 0, dy: 0 },
  bubble: [0, 0],
};

const pair = (v: unknown, fallback: [number, number]): [number, number] =>
  Array.isArray(v) && v.length === 2 && v.every((n) => Number.isFinite(n))
    ? [v[0] as number, v[1] as number]
    : fallback;
const num = (v: unknown, fallback: number) => (Number.isFinite(v) ? (v as number) : fallback);

/** Fills gaps from the vector defaults; anything malformed falls back instead of breaking the map. */
export function parseSpec(raw: unknown): CharacterSpec {
  if (!raw || typeof raw !== 'object') return VECTOR;
  const r = raw as Record<string, unknown>;
  // Only files served by this app.
  const src = typeof r.src === 'string' && /^\/characters\/[\w.-]+\.(png|webp)$/.test(r.src);
  const box = pair(r.box, VECTOR.box);
  const shadow = (r.shadow ?? {}) as Record<string, unknown>;
  const scale = num(r.scale, 1);
  return {
    src: src ? (r.src as string) : undefined,
    box: src && box[0] > 0 && box[1] > 0 ? box : VECTOR.box,
    foot: src ? pair(r.foot, [box[0] / 2, box[1]]) : VECTOR.foot,
    scale: scale > 0.2 && scale < 4 ? scale : 1,
    shadow: {
      rx: num(shadow.rx, VECTOR.shadow.rx),
      ry: num(shadow.ry, VECTOR.shadow.ry),
      dx: num(shadow.dx, 0),
      dy: num(shadow.dy, 0),
    },
    bubble: pair(r.bubble, [0, 0]),
  };
}

export const characterFor = (manifest: Manifest, appearance?: AvatarConfig): CharacterSpec =>
  parseSpec(manifest.outfits?.[appearance?.outfit ?? 'hoodie'] ?? manifest.default);

/** SVG transform that puts the art's foot pixel on (0, 0) at the given standing height. */
export const footTransform = (spec: CharacterSpec, height: number) =>
  `scale(${(height * spec.scale) / spec.box[1]}) translate(${-spec.foot[0]} ${-spec.foot[1]})`;
