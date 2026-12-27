import type { LonLat } from "../types";

const R = 6371008.8;
const rad = (deg: number) => (deg * Math.PI) / 180;

/** Haversine distance; within ~0.3% of the WGS84 geodesic used by the Python pipeline. */
export function distanceM(a: LonLat, b: LonLat): number {
  const dLat = rad(b[1] - a[1]);
  const dLon = rad(b[0] - a[0]);
  const h =
    Math.sin(dLat / 2) ** 2 + Math.cos(rad(a[1])) * Math.cos(rad(b[1])) * Math.sin(dLon / 2) ** 2;
  return 2 * R * Math.asin(Math.min(1, Math.sqrt(h)));
}

export function cumulativeDistance(coords: LonLat[]): number[] {
  const out = [0];
  for (let i = 1; i < coords.length; i++) out.push(out[i - 1] + distanceM(coords[i - 1], coords[i]));
  return out;
}

function lerp(a: LonLat, b: LonLat, t: number): LonLat {
  return [a[0] + (b[0] - a[0]) * t, a[1] + (b[1] - a[1]) * t];
}

/** Index i such that along[i] <= d < along[i + 1]. */
function segmentIndex(along: number[], d: number): number {
  let lo = 0;
  let hi = along.length - 1;
  while (hi - lo > 1) {
    const mid = (lo + hi) >> 1;
    if (along[mid] <= d) lo = mid;
    else hi = mid;
  }
  return lo;
}

export function pointAt(coords: LonLat[], along: number[], d: number): LonLat {
  if (d <= 0) return coords[0];
  if (d >= along[along.length - 1]) return coords[coords.length - 1];
  const i = segmentIndex(along, d);
  const span = along[i + 1] - along[i];
  return lerp(coords[i], coords[i + 1], span > 0 ? (d - along[i]) / span : 0);
}

export function sliceLine(coords: LonLat[], along: number[], start: number, end: number): LonLat[] {
  const out: LonLat[] = [pointAt(coords, along, start)];
  for (let i = 0; i < coords.length; i++) {
    if (along[i] > start && along[i] < end) out.push(coords[i]);
  }
  out.push(pointAt(coords, along, end));
  return out;
}

/** Distance along the route of the vertex-projected point nearest to p. */
export function nearestDistance(coords: LonLat[], along: number[], p: LonLat): number {
  const kx = Math.cos(rad(p[1]));
  let best = Infinity;
  let bestD = 0;
  for (let i = 0; i < coords.length - 1; i++) {
    const [ax, ay] = [coords[i][0] * kx, coords[i][1]];
    const [bx, by] = [coords[i + 1][0] * kx, coords[i + 1][1]];
    const [px, py] = [p[0] * kx, p[1]];
    const dx = bx - ax;
    const dy = by - ay;
    const len = dx * dx + dy * dy;
    const t = len > 0 ? Math.max(0, Math.min(1, ((px - ax) * dx + (py - ay) * dy) / len)) : 0;
    const ex = ax + t * dx - px;
    const ey = ay + t * dy - py;
    const dist = ex * ex + ey * ey;
    if (dist < best) {
      best = dist;
      bestD = along[i] + t * (along[i + 1] - along[i]);
    }
  }
  return bestD;
}

export function bounds(coords: LonLat[]): [LonLat, LonLat] {
  let [minX, minY, maxX, maxY] = [Infinity, Infinity, -Infinity, -Infinity];
  for (const [x, y] of coords) {
    minX = Math.min(minX, x);
    minY = Math.min(minY, y);
    maxX = Math.max(maxX, x);
    maxY = Math.max(maxY, y);
  }
  return [
    [minX, minY],
    [maxX, maxY],
  ];
}
