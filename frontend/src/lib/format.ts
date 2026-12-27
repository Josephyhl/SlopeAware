export const km = (m: number) => `${(m / 1000).toFixed(m < 10000 ? 2 : 1)} km`;

export function duration(s: number): string {
  const min = Math.round(s / 60);
  return min >= 60 ? `${Math.floor(min / 60)} h ${min % 60} min` : `${min} min`;
}

export const pct = (x: number, digits = 0) => `${(x * 100).toFixed(digits)}%`;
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
  low: "Low",
  moderate: "Moderate",
  high: "High",
};

export const label = (key: string) => LABELS[key] ?? key;
