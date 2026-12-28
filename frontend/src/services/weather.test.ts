import { formatLocal, utcToZonedInput, zonedToUtc } from "../lib/time";
import { demoRoute } from "./demo";
import { DEFAULT_DEPARTURE, NOW_INDEX, departureRange, departureWeather, hourIndex, snapshot } from "./stowe";
import { trailingSum, weatherAt } from "./weather";

const A = "stowe-visitor-center";
const B = "mansfield-base-parking";

describe("time zones", () => {
  it("converts Stowe wall-clock time across both DST changes", () => {
    expect(new Date(zonedToUtc("2026-12-25T15:00")).toISOString()).toBe("2026-12-25T20:00:00.000Z");
    expect(new Date(zonedToUtc("2026-07-01T15:00")).toISOString()).toBe("2026-07-01T19:00:00.000Z");
    expect(zonedToUtc("2026-03-09T00:00") - zonedToUtc("2026-03-08T00:00")).toBe(23 * 3600_000);
    expect(zonedToUtc("2026-11-02T00:00") - zonedToUtc("2026-11-01T00:00")).toBe(25 * 3600_000);
    expect(utcToZonedInput(Date.parse("2026-12-25T20:00:00Z"))).toBe("2026-12-25T15:00");
    expect(formatLocal(Date.parse("2026-12-25T20:09:45Z"))).toMatch(/3:09 PM EST/);
  });
});

describe("weather snapshot", () => {
  it("starts the default departure on the first hour after the snapshot", () => {
    expect(hourIndex(DEFAULT_DEPARTURE)).toBe(NOW_INDEX + 1);
    expect(Date.parse(snapshot.hours[NOW_INDEX])).toBeLessThanOrEqual(Date.parse(snapshot.validTimeUtc));
    expect(hourIndex(departureRange.min)).toBe(0);
    expect(hourIndex(departureRange.max)).toBe(snapshot.hours.length - 1);
  });

  it("refuses departures outside the snapshot", async () => {
    const route = demoRoute(A, B);
    expect(hourIndex("2027-01-16T07:30")).toBeNull();
    expect(() => departureWeather(route, "2026-12-01T07:00")).toThrow(/weather covers/);
    expect(() => weatherAt(snapshot, route, Date.parse("2027-02-01T00:00Z"), "America/Denver")).toThrow(/MST/);
  });

  it("sums only complete windows", () => {
    expect(trailingSum([1, 2, 3], 2, 3)).toBe(6);
    expect(trailingSum([1, null, 3], 2, 3)).toBeNull();
    expect(trailingSum([1, 2, 3], 1, 3)).toBeNull();
    expect(trailingSum([0, 0, 0], 2, 3)).toBe(0);
  });

  it("uses NWS temperatures only for forecast hours", async () => {
    const route = demoRoute(A, B);
    const past = departureWeather(route, utcToZonedInput(Date.parse(snapshot.hours[NOW_INDEX - 3])));
    expect(past.kind).toBe("history");
    expect(past.locations.every((l) => l.nwsTemperatureC === null)).toBe(true);
    const next = departureWeather(route, DEFAULT_DEPARTURE);
    expect(next.kind).toBe("forecast");
    expect(next.conditions.validTimeUtc).toBe(snapshot.hours[NOW_INDEX + 1]);
  });

  it("orders route locations by distance in the direction of travel", async () => {
    const forward = departureWeather(demoRoute(A, B), DEFAULT_DEPARTURE);
    const back = departureWeather(demoRoute(B, A), DEFAULT_DEPARTURE);
    expect(forward.locations[0].label).toBe("Stowe village");
    expect(back.locations[0].label).toBe(forward.locations.at(-1)!.label);
    expect(back.locations.map((l) => l.label)).toEqual(forward.locations.map((l) => l.label).reverse());
  });
});
