import { useEffect, useState } from "react";
import { sliceLine } from "../lib/geo";
import type { LonLat, Route, RouteAnalysis } from "../types";

/** What is hovered, selected and zoomed to along the route, shared by the map, the profile and the lists. */
export function useRouteSelection(route: Route | null, analysis: RouteAnalysis | null, onShowMap: () => void) {
  const [hoverDistance, setHoverDistance] = useState<number | null>(null);
  const [selectedSegment, setSelectedSegment] = useState<number | null>(null);
  const [focus, setFocus] = useState<{ coordinates: LonLat[]; nonce: number } | null>(null);

  useEffect(() => {
    setSelectedSegment(null);
    setHoverDistance(null);
  }, [route?.id]);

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
  return { hoverDistance, setHoverDistance, selectedSegment, setSelectedSegment, focus, selectFromList, focusRange };
}
