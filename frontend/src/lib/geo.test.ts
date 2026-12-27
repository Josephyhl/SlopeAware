import { bounds, cumulativeDistance, distanceM, nearestDistance, pointAt, sliceLine } from "./geo";
import type { LonLat } from "../types";

const line: LonLat[] = [
  [-72.7, 44.46],
  [-72.69, 44.46],
  [-72.69, 44.47],
];

describe("geo", () => {
  it("uses [lon, lat] order", () => {
    // 0.01° of longitude at 44.46°N is ~795 m; 0.01° of latitude is ~1112 m.
    expect(distanceM(line[0], line[1])).toBeCloseTo(795, -1);
    expect(distanceM(line[1], line[2])).toBeCloseTo(1112, -1);
  });

  it("accumulates distance and interpolates along the line", () => {
    const along = cumulativeDistance(line);
    expect(along[0]).toBe(0);
    expect(along[2]).toBeCloseTo(along[1] + distanceM(line[1], line[2]));
    expect(pointAt(line, along, 0)).toEqual(line[0]);
    expect(pointAt(line, along, 1e9)).toEqual(line[2]);
    const mid = pointAt(line, along, along[1] / 2);
    expect(mid[0]).toBeCloseTo(-72.695);
    expect(mid[1]).toBeCloseTo(44.46);
  });

  it("slices between distances and finds the nearest distance", () => {
    const along = cumulativeDistance(line);
    const part = sliceLine(line, along, 100, along[1] + 100);
    expect(part).toHaveLength(3);
    expect(part[1]).toEqual(line[1]);
    expect(nearestDistance(line, along, [-72.69, 44.465])).toBeCloseTo(along[1] + 556, -1);
    expect(bounds(line)).toEqual([
      [-72.7, 44.46],
      [-72.69, 44.47],
    ]);
  });
});
