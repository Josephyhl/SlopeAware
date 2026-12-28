import type { Place, Route } from "../types";
import { formatLocal } from "./time";

/** Why the trip cannot be analyzed yet, in words; null when it can. */
export function blockedReason(p: {
  live: boolean;
  origin: Place | null;
  destination: Place | null;
  routeError: string | null;
  route: Route | null;
  departureUtc: number;
  range: { minUtc: number; maxUtc: number; note: string };
  zone: string;
}): string | null {
  const pick = p.live ? "start typing an address and pick a suggestion" : "choose one from the list";
  if (!p.origin && !p.destination) return `Choose an origin and a destination: ${pick}.`;
  if (!p.origin) return `Choose an origin: ${pick}.`;
  if (!p.destination) return `Choose a destination: ${pick}.`;
  if (p.origin.id === p.destination.id) return "Origin and destination are the same place.";
  if (p.routeError) return p.routeError;
  if (p.route?.limitReason) return p.route.limitReason;
  if (p.departureUtc < p.range.minUtc || p.departureUtc > p.range.maxUtc)
    return `Departures from ${formatLocal(p.range.minUtc, p.zone)} to ${formatLocal(p.range.maxUtc, p.zone)} are available. ${p.range.note}`;
  return null;
}
