import data from "../data/stowe_weather.json";
import { formatLocal, utcToZonedInput, zonedToUtc } from "../lib/time";
import type { Conditions, Route } from "../types";
import type { DepartureWeather, LocationWeather, WeatherSnapshot } from "./types";

// Weather exported by scripts/routes/real_weather.py (the demo) or retrieved by the backend for one
// analysis. Either way it is a snapshot taken at validTimeUtc, not a live feed.

export const snapshot = data as unknown as WeatherSnapshot;
export const STOWE_TZ = "America/New_York";

const hoursOf = (w: WeatherSnapshot) => w.hours.map((h) => Date.parse(h));

/** Index of the hour containing the snapshot time; later hours are forecasts. */
export function nowIndex(w: WeatherSnapshot): number {
  const valid = Date.parse(w.validTimeUtc);
  return hoursOf(w).filter((h) => h <= valid).length - 1;
}

export const NOW_INDEX = nowIndex(snapshot);

export class WeatherUnavailableError extends Error {}

const STOWE_HOURS = hoursOf(snapshot);
export const departureRange = {
  min: utcToZonedInput(STOWE_HOURS[0], STOWE_TZ),
  max: utcToZonedInput(STOWE_HOURS[STOWE_HOURS.length - 1], STOWE_TZ),
};
/** The first full hour after the snapshot, in Stowe local time. */
export const DEFAULT_DEPARTURE = utcToZonedInput(STOWE_HOURS[NOW_INDEX + 1] ?? STOWE_HOURS[NOW_INDEX], STOWE_TZ);

/** Hour of the snapshot containing a UTC instant, or null outside it. */
export function hourAt(w: WeatherSnapshot, utcMs: number): number | null {
  const hours = hoursOf(w);
  const i = hours.filter((h) => h <= utcMs).length - 1;
  return i < 0 || utcMs >= hours[hours.length - 1] + 3600_000 ? null : i;
}

export function hourIndex(departure: string, w: WeatherSnapshot = snapshot, timeZone = STOWE_TZ): number | null {
  return hourAt(w, zonedToUtc(departure, timeZone));
}

/** Sum over the `hours` hours ending at index i; null unless every hour is present. */
export function trailingSum(values: (number | null)[], i: number, hours: number): number | null {
  if (i - hours + 1 < 0) return null;
  let total = 0;
  for (let k = i - hours + 1; k <= i; k++) {
    const v = values[k];
    if (v === null || v === undefined) return null;
    total += v;
  }
  return total;
}

const first = <T,>(...xs: (T | null | undefined)[]) => xs.find((x) => x !== null && x !== undefined) ?? null;

function describe(c: Omit<Conditions, "description">, type: string): string {
  if (c.airTemperatureC === null) return "Temperature unavailable";
  const t = c.airTemperatureC;
  const kind = { snow: "snow", rain: t <= 0 ? "rain near freezing" : "rain", freezing_rain: "freezing rain", mixed: "mixed precipitation" }[type];
  if (kind) return `${c.kind === "forecast" ? "Forecast" : "Modelled"} ${kind} at ${t.toFixed(0)} °C`;
  if ((c.snowfallLast6hCm ?? 0) > 0.5) return "Recent snowfall, now dry";
  return t < 0 ? "Below freezing, no precipitation" : "Above freezing, no precipitation";
}

/** Departure weather when no weather could be retrieved; every value is unknown. */
export function noWeather(departureUtc: number): DepartureWeather {
  const iso = new Date(departureUtc).toISOString();
  return {
    departureUtc: iso,
    hourIndex: -1,
    kind: "history",
    locations: [],
    conditions: { airTemperatureC: null, snowDepthCm: null, snowfallLast6hCm: null, kind: "history", validTimeUtc: iso, description: "Weather unavailable" },
  };
}

export function weatherAt(w: WeatherSnapshot, route: Route, departureUtc: number, timeZone: string): DepartureWeather {
  const i = hourAt(w, departureUtc);
  const hours = hoursOf(w);
  if (i === null)
    throw new WeatherUnavailableError(
      `The weather covers ${formatLocal(hours[0], timeZone)} to ${formatLocal(hours[hours.length - 1], timeZone)}. Choose a departure in that range.`,
    );
  const total = route.distanceAlongM[route.distanceAlongM.length - 1];
  const forecast = i > nowIndex(w);
  const locations: LocationWeather[] = w.locations
    .map((l) => ({
      label: l.label,
      distanceM: route.reversed ? total - l.distanceM : l.distanceM,
      roadElevationM: l.roadElevationM,
      nwsElevationM: l.nwsElevationM ?? Number.NaN,
      openMeteoElevationM: l.openMeteoElevationM,
      nwsTemperatureC: forecast ? l.nws.temperatureC[i] : null,
      openMeteoTemperatureC: l.openMeteo.temperatureC[i],
      snowfall6hCm: trailingSum(l.openMeteo.snowfallCm, i, 6),
      precipitationType: (forecast ? l.nws.type[i] : l.openMeteo.type[i]) ?? "unknown",
    }))
    .sort((a, b) => a.distanceM - b.distanceM);
  const temps = locations.map((l) => first(l.nwsTemperatureC, l.openMeteoTemperatureC)).filter((t): t is number => t !== null);
  const startLocation = w.locations[0];
  const snow = locations.map((l) => l.snowfall6hCm).filter((v): v is number => v !== null);
  const base: Omit<Conditions, "description"> = {
    airTemperatureC: temps.length ? temps.reduce((a, b) => a + b, 0) / temps.length : null,
    snowDepthCm: startLocation?.openMeteo.snowDepthCm[i] ?? null,
    snowfallLast6hCm: snow.length ? Math.max(...snow) : null,
    kind: forecast ? "forecast" : "history",
    validTimeUtc: w.hours[i],
  };
  const type = locations.map((l) => l.precipitationType).find((t) => t !== "none" && t !== "unknown") ?? "none";
  return {
    departureUtc: new Date(departureUtc).toISOString(),
    hourIndex: i,
    kind: base.kind,
    locations,
    conditions: { ...base, description: describe(base, type) },
  };
}

/** Demo helper: Stowe snapshot weather for a Stowe local departure. */
export function departureWeather(route: Route, departure: string): DepartureWeather {
  return weatherAt(snapshot, route, zonedToUtc(departure, STOWE_TZ), STOWE_TZ);
}
