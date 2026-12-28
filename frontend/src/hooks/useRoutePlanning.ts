import { useEffect, useState } from "react";
import type { Services } from "../services/types";
import type { Place, Route } from "../types";

/** The two ends of the trip and the driving routes between them, requested again when either end changes. */
export function useRoutePlanning(services: Services) {
  const places = services.routes.places();
  const [origin, setOrigin] = useState<Place | null>(places[0] ?? null);
  const [destination, setDestination] = useState<Place | null>(places[1] ?? null);
  const [routes, setRoutes] = useState<Route[]>([]);
  const [routeIndex, setRouteIndex] = useState(0);
  const [routeError, setRouteError] = useState<string | null>(null);
  const [routeLoading, setRouteLoading] = useState(false);

  useEffect(() => {
    setRouteError(null);
    setRoutes([]);
    setRouteIndex(0);
    if (!origin || !destination || origin.id === destination.id) return;
    let cancelled = false;
    setRouteLoading(true);
    services.routes
      .getRoutes(origin, destination)
      .then((r) => !cancelled && setRoutes(r))
      .catch((e: Error) => !cancelled && setRouteError(e.message))
      .finally(() => !cancelled && setRouteLoading(false));
    return () => {
      cancelled = true;
    };
  }, [services, origin, destination]);

  const swap = () => {
    setOrigin(destination);
    setDestination(origin);
  };
  return { places, origin, setOrigin, destination, setDestination, swap, routes, routeIndex, setRouteIndex, route: routes[routeIndex] ?? null, routeError, routeLoading };
}
