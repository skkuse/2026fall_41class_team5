import { MAP_H, MAP_W, type P } from './places';

export type Size = { w: number; h: number };
export type Camera = { cx: number; cy: number; zoom: number };
export type Rect = { x: number; y: number; w: number; h: number };

export const MIN_ZOOM = 1;
export const MAX_ZOOM = 3;
const clamp = (v: number, lo: number, hi: number) => Math.min(hi, Math.max(lo, v));

export const bounds = (points: P[]): Rect => {
  const xs = points.map((p) => p[0]);
  const ys = points.map((p) => p[1]);
  const x = Math.min(...xs);
  const y = Math.min(...ys);
  return { x, y, w: Math.max(...xs) - x, h: Math.max(...ys) - y };
};

/** Screen px per image px at zoom 1. `cover` fills the frame, `contain` shows the whole map. */
export const baseScale = (frame: Size, fit: 'contain' | 'cover' | Rect): number => {
  if (typeof fit !== 'string') {
    // Framing one target stops at twice the whole-map view (or 1:1), so the art stays readable.
    const limit = Math.max(1, 2 * Math.min(frame.w / MAP_W, frame.h / MAP_H));
    return Math.min(limit, frame.w / (fit.w + 140), frame.h / (fit.h + 120));
  }
  const pick = fit === 'cover' ? Math.max : Math.min;
  return pick(frame.w / MAP_W, frame.h / MAP_H);
};

/** The visible window in image coordinates; every layer is drawn through this one transform. */
export function view(camera: Camera, frame: Size, base: number): Rect & { k: number } {
  const k = base * clamp(camera.zoom, MIN_ZOOM, MAX_ZOOM);
  const w = frame.w / k;
  const h = frame.h / k;
  const axis = (c: number, span: number, size: number) =>
    span >= size ? (size - span) / 2 : clamp(c - span / 2, 0, size - span);
  return { x: axis(camera.cx, w, MAP_W), y: axis(camera.cy, h, MAP_H), w, h, k };
}

export function inside([x, y]: P, polygon: P[]): boolean {
  let hit = false;
  for (let i = 0, j = polygon.length - 1; i < polygon.length; j = i++) {
    const [xi, yi] = polygon[i];
    const [xj, yj] = polygon[j];
    if (yi > y !== yj > y && x < ((xj - xi) * (y - yi)) / (yj - yi) + xi) hit = !hit;
  }
  return hit;
}

export const overlaps = (a: Rect, b: Rect) =>
  a.x < b.x + b.w && b.x < a.x + a.w && a.y < b.y + b.h && b.y < a.y + a.h;

/** First candidate that stays in the frame and covers nothing already placed, else null. */
export function place(candidates: Rect[], taken: Rect[], frame: Size): Rect | null {
  const spot = candidates.find(
    (r) =>
      r.x >= 0 &&
      r.y >= 0 &&
      r.x + r.w <= frame.w &&
      r.y + r.h <= frame.h &&
      !taken.some((t) => overlaps(r, t)),
  );
  if (spot) taken.push(spot);
  return spot ?? null;
}
