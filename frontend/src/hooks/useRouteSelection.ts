import { useEffect, useState } from "react";
import { overlaps } from "../lib/coverage";
import { sliceLine } from "../lib/geo";
import { useHoverStore } from "../lib/hover";
import type { LonLat, Route, RouteAnalysis } from "../types";

/** What is hovered, selected and zoomed to along the route, shared by the map, the profile and the lists. */
export function useRouteSelection(route: Route | null, analysis: RouteAnalysis | null, onShowMap: () => void) {
  const hover = useHoverStore();
  const [selectedSegment, setSelectedSegment] = useState<number | null>(null);
  const [range, setRange] = useState<{ startM: number; endM: number } | null>(null);
  const [focus, setFocus] = useState<{ coordinates: LonLat[]; nonce: number } | null>(null);

  useEffect(() => {
    setSelectedSegment(null);
    setRange(null);
    hover.set(null);
  }, [route?.id, hover]);

  /** Selects a segment; a chosen stretch elsewhere on the route is let go. */
  const selectSegment = (id: number | null) => {
    const seg = analysis?.segments.find((s) => s.id === id);
    setSelectedSegment(id);
    if (seg) setRange((r) => (r && overlaps(r, seg) ? r : null));
    return seg;
  };
  const selectFromList = (id: number) => {
    const seg = selectSegment(id);
    if (seg) setFocus({ coordinates: seg.coordinates, nonce: Date.now() });
    onShowMap();
  };
  /** Highlights a stretch on the map and zooms the profile to it; `showMap` uncovers the map on phones. */
  const focusRange = (startM: number, endM: number, showMap = true) => {
    if (!route) return;
    setRange({ startM, endM });
    setFocus({ coordinates: sliceLine(route.coordinates, route.distanceAlongM, startM, endM), nonce: Date.now() });
    if (showMap) onShowMap();
  };
  return { hover, selectedSegment, selectSegment, range, clearRange: () => setRange(null), focus, selectFromList, focusRange };
}
