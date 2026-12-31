import type { SimRate, SimVehicleResult } from "../services/types";

export const km = (m: number) => `${(m / 1000).toFixed(m < 10000 ? 2 : 1)} km`;

/** A length over a limit: metres up to a kilometre; only nothing is "0 m". */
export const meters = (m: number) => (m > 0 && m < 0.5 ? "<1 m" : m < 999.5 ? `${Math.round(m)} m` : km(m));

export function duration(s: number): string {
  const min = Math.round(s / 60);
  return min >= 60 ? `${Math.floor(min / 60)} h ${min % 60} min` : `${min} min`;
}

export const pct = (x: number, digits = 0) => `${(x * 100).toFixed(digits)}%`;
/** A share of the route; only nothing is "0%" and only all of it is "100%". */
export const share = (x: number) => (x > 0 && x < 0.005 ? "<1%" : x >= 0.995 && x < 0.9999 ? ">99%" : pct(x));
/** A share of trials or cases; small ones keep a decimal. */
export const rate = (r: number | null | undefined) => (r === null || r === undefined ? "—" : r > 0 && r < 0.0005 ? "<0.1%" : pct(r, r > 0 && r < 0.01 ? 1 : 0));
/** Kilometres such as "1.2–3.4"; short stretches keep a second decimal. */
export const span = (startM: number, endM: number, digits = endM - startM < 500 ? 2 : 1) => {
  const [a, b] = [startM, endM].map((m) => (m / 1000).toFixed(digits));
  return a === b ? a : `${a}–${b}`;
};
export const grade = (g: number) => `${g.toFixed(1)}%`;

export const LABELS: Record<string, string> = {
  sedan: "Sedan",
  hatchback: "Hatchback",
  crossover: "Crossover",
  suv: "SUV",
  pickup: "Pickup",
  van: "Van",
  fwd: "FWD",
  rwd: "RWD",
  awd: "AWD / 4WD",
  four_wd: "4WD",
  summer: "Summer",
  all_season: "All-season",
  all_weather: "All-weather",
  winter: "Winter",
  studded_winter: "Studded winter",
  none: "None",
  snow_socks: "Snow socks",
  snow_chains: "Snow chains",
  automatic: "Automatic",
  manual: "Manual",
  asphalt: "Asphalt",
  concrete: "Concrete",
  paving_stones: "Paving stones",
  gravel: "Gravel",
  compacted: "Compacted gravel",
  fine_gravel: "Fine gravel",
  dirt: "Dirt",
  ground: "Ground",
  sand: "Sand",
  stop: "Stop sign",
  give_way: "Yield sign",
  traffic_signals: "Traffic signals",
  unknown: "Unknown",
  plowed: "Plowed",
  partially_plowed: "Partially plowed",
  not_plowed: "Not plowed",
  state: "State",
  municipal: "Municipal",
  private: "Private",
  low: "Low",
  moderate: "Moderate",
  high: "High",
};

export const label = (key: string) => LABELS[key] ?? key;

/** A simulated rate, or the part of it that is certain where the rest cannot be decided. */
export const known = (x: SimRate | null | undefined) => x?.rate ?? (x?.minimum && x.minimum >= 0.01 ? x.minimum : null);
export const rateText = (x: SimRate | null | undefined) => (x?.rate == null && known(x) !== null ? "≥ " : "") + rate(known(x));
/** The expected length over a limit, or the least it can be. */
export const lengthText = (r: SimVehicleResult | null | undefined) => {
  if (!r?.length || (r.length.atLeast && r.length.exceededM < 1)) return "—";
  return (r.length.atLeast ? "≥ " : "") + meters(r.length.exceededM);
};
