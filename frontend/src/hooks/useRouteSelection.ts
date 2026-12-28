import { useEffect, useState } from "react";
import { sliceLine } from "../lib/geo";
import { useHoverStore } from "../lib/hover";
import type { LonLat, Route, RouteAnalysis } from "../types";

/** What is hovered, selected and zoomed to along the route, shared by the map, the profile and the lists. */
export function useRouteSelection(route: Route | null, analysis: RouteAnalysis | null, onShowMap: () => void) {
  const hover = useHoverStore();
  const [selectedSegment, setSelectedSegment] = useState<number | null>(null);
  const [focus, setFocus] = useState<{ coordinates: LonLat[]; nonce: number } | null>(null);

  useEffect(() => {
    setSelectedSegment(null);
    hover.set(null);
  }, [route?.id, hover]);

  const selectFromList = (id: number) => {
    const seg = analysis?.segments.find((s) => s.id === id);
    setSelectedSegment(id);
    if (seg) setFocus({ coordinates: seg.coordinates, nonce: Date.now() });
    onShowMap();
  };
  const focusRange = (startM: number, endM: number) => {
    if (!route) return;
    setFocus({ coordinates: sliceLine(route.coordinates, route.distanceAlongM, startM, endM), nonce: Date.now() });
    onShowMap();
  };
  return { hover, selectedSegment, setSelectedSegment, focus, selectFromList, focusRange };
}
