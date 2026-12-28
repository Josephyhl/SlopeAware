import road from "../data/stowe_road.json";
import surface from "../data/stowe_surface.json";
import terrain from "../data/stowe_terrain.json";
import weather from "../data/stowe_weather.json";
import { STOWE_TZ, utcToZonedInput, zonedToUtc } from "../lib/time";
import type { Route } from "../types";
import { scenarios } from "./surface";
import type { DepartureWeather, RoadFixture, SurfacePlace, SurfaceSnapshot, TerrainFixture, WeatherSnapshot } from "./types";
import { hourAt, hoursOf, nowIndex, weatherAt } from "./weather";

// The saved Stowe study. Only the demo reads it, so it is kept out of the modules live analyses use:
// it is more than half of the application code and loads when the demo is chosen.

export const stoweTerrainFixture = terrain as TerrainFixture;
export const stoweRoadFixture = road as unknown as RoadFixture;
export const snapshot = weather as unknown as WeatherSnapshot;
export const surfaceSnapshot = surface as unknown as SurfaceSnapshot;

export const STOWE_PLACES: SurfacePlace[] = [
  { label: "Stowe village", short: "Village", forwardM: 100, sensitivity: "Stowe village" },
  { label: "Steep climb, km 8.33–8.80", short: "Climb", forwardM: 8565, sensitivity: "Steep climb (8.33–8.80 km)" },
  { label: "Steep descent, km 11.13–11.21", short: "Descent", forwardM: 11170, sensitivity: "Steep descent (11.13–11.21 km)" },
  { label: "Resort access road (private)", short: "Resort road", forwardM: 12100, sensitivity: "Resort access road (private)" },
];

export const SCENARIOS = scenarios(surfaceSnapshot);

export const NOW_INDEX = nowIndex(snapshot);
export const STOWE_HOURS = hoursOf(snapshot);
export const departureRange = {
  min: utcToZonedInput(STOWE_HOURS[0], STOWE_TZ),
  max: utcToZonedInput(STOWE_HOURS[STOWE_HOURS.length - 1], STOWE_TZ),
};
/** The first full hour after the snapshot, in Stowe local time. */
export const DEFAULT_DEPARTURE = utcToZonedInput(STOWE_HOURS[NOW_INDEX + 1] ?? STOWE_HOURS[NOW_INDEX], STOWE_TZ);

export function hourIndex(departure: string, w: WeatherSnapshot = snapshot, timeZone = STOWE_TZ): number | null {
  return hourAt(w, zonedToUtc(departure, timeZone));
}

/** Stowe snapshot weather for a Stowe local departure. */
export function departureWeather(route: Route, departure: string): DepartureWeather {
  return weatherAt(snapshot, route, zonedToUtc(departure, STOWE_TZ), STOWE_TZ);
}
